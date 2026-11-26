"""Session-scoped, tool-grounded savings dialogue. Never authorizes a purchase."""
import json
import re
import secrets
import calendar
from datetime import timedelta
from decimal import Decimal
from banking import BankError, dumps, now
from assistant_services import cashflow_context, fen
from assessment_query import assessment_facts
from record_queries import holding_facts

NUMBER = r'(?:\d+(?:\.\d{1,2})?[万千]?|[零一二两三四五六七八九十百千万]+)'
START = re.compile(r'我要理财|我想理财|帮我安排闲钱|闲钱.*(?:安排|理财|赚|放|存)|本金.*(?:不能亏|不能损失)|一分钱.*不能亏|(?:挑|选|找).*(?:保本的|保本产品)|不想.*钱.*闲着|暂时不用的钱|怎么安排.*钱|有\s*'+NUMBER+r'\s*(?:元|块)?闲钱')
FIELDS = {'reserve_fen', 'future', 'future_fen', 'accept_loss', 'liquidity', 'days', 'budget_fen', 'risk_ceiling'}


def is_welcome(text):
    value=re.sub(r'[，,。！？!?\s]','',text) if isinstance(text,str) else ''
    return bool(re.fullmatch(r'(?:请)?(?:我想要|我想|我要|想|帮我|给我)?(?:办理|做|买点|买一些|买|了解一下|了解|看看|看一下)?(?:理财|理财产品|投资理财)(?:吧|业务)?',value))


def welcome(bank,session,body=None):
    if body is not None and (not isinstance(body,dict) or set(body)-{'text'}):raise BankError('理财入口参数无效。')
    text=(body or {}).get('text','')
    if not isinstance(text,str) or len(text)>500:raise BankError('请简短描述理财需求。')
    if text and not is_welcome(text):return advice(bank,session,{'text':text,'guided':True})
    cash=cashflow_context(bank);assessment=assessment_facts(bank);holdings=holding_facts(bank)['holdings']
    old=read_draft(bank,session)
    if not old:
        draft={'revision':secrets.token_hex(12),'stage':'welcome','guided':True,'preferences':{},'explicit_preferences':{},'matches':[],'question':None,'focused':True}
        bank.db.execute('INSERT OR REPLACE INTO wealth_dialogue VALUES(?,?,?)',(session,dumps(draft),(now()+timedelta(minutes=30)).isoformat()))
    return {'message':'可以，我们一起看看怎么安排这笔钱 🙂 先看资金情况，再选你想做的事。','query_topic':'wealth_welcome','hide_related_questions':True,
            'wealth_welcome':{'available_fen':cash['available_fen'],'holding_count':len(holdings),'holding_principal_fen':sum(h['amount_fen'] for h in holdings),
              'assessment_valid':assessment['valid'],'assessment_label':('C'+str(assessment['level'])+' '+assessment['label']) if assessment['valid'] else '购买前需完成有效测评',
              'assessment_demo':assessment['demo'],'has_history':cash['monthly_reference_fen'] is not None,
              'can_resume':bool(old and old.get('stage')!='welcome' and old.get('explicit_preferences')),
              'notice':'仅为本地模拟资金；查看与安排不等于购买，申购前仍需适当性检查和验证。'},
            'execution_trace':{'steps':[{'tool':t,'status':'done'} for t in ('balance','cashflow_query','holdings_query','assessment_status')],'next_action':'选择安排闲钱、浏览产品或查看持仓；没有资金操作。'}}


def number(value):
    if re.fullmatch(r'\d+(?:\.\d{1,2})?[万千]?', value):
        unit = {'万':10000, '千':1000}.get(value[-1], 1)
        return Decimal(value[:-1] if unit != 1 else value) * unit
    digits = dict(zip('零一二两三四五六七八九', [0,1,2,2,3,4,5,6,7,8,9]))
    # Do not guess abbreviated amounts such as 一万五 or 三千五.
    if re.search(r'[百千万][一二两三四五六七八九]$', value):
        raise BankError('金额有歧义，请明确写成数字，例如15000元。')
    total = section = digit = 0
    for char in value:
        if char in digits:digit = digits[char]
        elif char == '万':total += (section + digit) * 10000;section = digit = 0
        else:section += (digit or 1) * {'十':10,'百':100,'千':1000}[char];digit = 0
    return Decimal(total + section + digit)


def parse_preferences(text):
    patch = {}
    if re.search(r'负\s*\d|[-－]\s*\d|\d+\.\d{3,}|\d[eE][+-]?\d', text):
        raise BankError('请使用非负金额，最多两位小数。')
    for key, pattern in [('reserve_fen', r'(?:预留|保留|留出|留下|留|备用金(?:改为|为|是)?)\s*('+NUMBER+r')'),
                         ('budget_fen', r'(?:预算|投入|拿出)(?:改为|为|是)?\s*('+NUMBER+r')')]:
        found = re.search(pattern, text)
        if found:patch[key] = fen(int(number(found[1])*100), '金额')
    found = re.search(r'(?:有|用)\s*('+NUMBER+r')\s*(?:元|块)?闲钱', text)
    if found and 'budget_fen' not in patch:patch['budget_fen'] = fen(int(number(found[1])*100), '预算')
    if re.search(r'没有(?:大笔|其他|近期)?用款|没有大额支出|暂时没有|近期没有', text) or re.fullmatch(r'没有[。！!？?]?',text):patch.update(future='none', future_fen=0)
    elif re.search(r'不确定|还没想好', text):patch.update(future='unknown', future_fen=None)
    elif re.search(r'有大笔用款|有大额支出', text):patch.update(future='yes', future_fen=None)
    found = re.search(r'(?:房租|学费|旅行|装修|医疗|大笔用款)(?:要|需要|为|是|共|约)?\s*('+NUMBER+r')', text)
    if found:patch.update(future='yes', future_fen=fen(int(number(found[1])*100), '近期用款'))
    explicit_loss = re.search(r'不要求保本|不保本也(?:可以|行)|接受不保本',text)
    if explicit_loss and re.search(r'不能亏|本金不能损失|不接受亏损',text):raise BankError('本金要求有冲突，请明确能否承担亏损。')
    if explicit_loss:patch['accept_loss']=True
    elif re.search(r'不能(?:亏|损失)|不(?:想|能|接受).*亏|保本|本金不能', text):patch['accept_loss'] = False
    elif re.search(r'(?:可以|能|愿意|接受|可)(?:接受|承担)?(?:一定|少量|产品|本金)?(?:亏损|损失|波动)', text):patch['accept_loss'] = True
    if re.search(r'不能马上到账也(?:行|可以)|不需要(?:立即|马上)到账|可以等(?:一天|次日)',text):patch['liquidity']='flexible'
    elif re.search(r'随时(?:要|可能|用|取)|立即到账|马上到账|随用随取', text):patch['liquidity'] = 'instant'
    elif re.search(r'灵活一点|灵活点|锁定太久|(?:不要|不想|不接受|不能)(?:被)?锁(?:定|太久)?|接受次日到账|接受T\+1', text, re.I):patch['liquidity'] = 'flexible'
    elif re.search(r'接受(?:最低)?持有期|接受锁定', text):patch['liquidity'] = 'locked'
    found = re.search(r'('+NUMBER+r')\s*(天|个?月|年)(?:后|内|不用|暂时不用)?', text)
    # "晚一天到账" is a settlement preference, not a one-day investment horizon.
    if found and re.search(r'晚|等|延迟|推迟',text[max(0,found.start()-3):found.start()]) and '到账' in text[found.end():found.end()+6]:found=None
    if found:
        days = number(found[1]) * (365 if found[2]=='年' else 30 if '月' in found[2] else 1)
        if days != int(days) or not 1<=days<=3650:raise BankError('资金期限须为1至3650天。')
        patch['days'] = int(days)
    elif re.search(r'月底(?:可能)?(?:要|需)?用',text):patch['days']=max(1,calendar.monthrange(now().year,now().month)[1]-now().day)
    risk = re.search(r'(?:只看|最高|不超过)\s*R([1-5])', text, re.I)
    if risk:patch['risk_ceiling'] = int(risk[1])
    return patch


def read_draft(bank, session):
    row = bank.db.execute('SELECT payload FROM wealth_dialogue WHERE session=? AND expires>?', (session,now().isoformat())).fetchone()
    return json.loads(row[0]) if row else None


def validate_patch(patch):
    if not isinstance(patch,dict) or set(patch)-FIELDS:raise BankError('理财需求包含未知字段。')
    for key,value in patch.items():
        if key in ('reserve_fen','budget_fen'):fen(value,key)
        elif key=='future_fen':
            if value is not None:fen(value,'近期用款')
        elif key=='future' and value not in ('yes','none','unknown'):raise BankError('请选择近期用款情况。')
        elif key=='accept_loss' and type(value) is not bool:raise BankError('请明确是否接受亏损。')
        elif key=='liquidity' and value not in ('instant','flexible','locked'):raise BankError('取用要求无效。')
        elif key in ('days','risk_ceiling') and (type(value) is not int or not 1<=value<=(3650 if key=='days' else 5)):raise BankError('期限或风险上限无效。')
    if 'future_fen' in patch and patch.get('future') not in ('none','yes','unknown'):raise BankError('请同时指定近期用款情况。')
    if patch.get('future')=='none' and patch.get('future_fen',0)!=0:raise BankError('无近期用款时金额应为0。')
    if patch.get('future')=='unknown' and patch.get('future_fen') is not None:raise BankError('用款未知时不能指定已知金额。')


def advice(bank, session, body, *, persist=True):
    if not isinstance(body,dict) or set(body)-{'text','patch','restart','guided','offer_memory'}:raise BankError('理财对话参数无效。')
    if 'offer_memory' in body and type(body['offer_memory']) is not bool:raise BankError('偏好保存提示参数无效。')
    if 'restart' in body and type(body['restart']) is not bool:raise BankError('重新规划参数无效。')
    if 'guided' in body and type(body['guided']) is not bool:raise BankError('引导参数无效。')
    text = body.get('text','')
    if not isinstance(text,str) or len(text)>500:raise BankError('请简短描述理财需求。')
    patch = body.get('patch',{})
    validate_patch(patch)
    if is_welcome(text) and not patch and not body.get('guided'):return welcome(bank,session,{'text':text})
    parsed = parse_preferences(text)
    if set(patch)&set(parsed):raise BankError('请勿同时提交冲突的文字与选项。')
    patch = {**parsed,**patch}
    previous = None if body.get('restart') else read_draft(bank,session)
    guided=body.get('guided',bool(previous and previous.get('guided')))
    if guided and previous and previous.get('question') in (None,'budget_first') and 'budget_fen' not in patch:
        amount=re.match(r'^\s*('+NUMBER+r')(?:元|块)?(?:[，,、。]|$)',text)
        if amount:patch['budget_fen']=fen(int(number(amount[1])*100),'预算')
    from user_profile import recall
    memory=recall(bank)
    explicit=dict(previous.get('explicit_preferences',previous['preferences'])) if previous else {}
    preferences={**memory['preferences'],**explicit}
    goals=[g for g in memory['goals'] if g['due']<=(now()+timedelta(days=90)).date().isoformat()]
    if goals and 'future' not in preferences:
        preferences.update(future='yes',future_fen=sum(g['amount_fen'] for g in goals))
    if re.search(r'风险低一点|风险低点|换低风险|更稳一点',text):
        old = max((p['risk'] for p in (previous or {}).get('matches',[])),default=preferences.get('risk_ceiling',bank.account()['risk'] or 2))
        patch['risk_ceiling'] = max(1,old-1)
    changes = [k for k,v in patch.items() if preferences.get(k)!=v]
    preferences.update(patch)
    explicit.update(patch)
    if patch.get('future')=='yes' and 'future_fen' not in patch:preferences['future_fen']=None
    if preferences.get('future')=='none':preferences['future_fen']=0
    elif preferences.get('future')=='unknown':preferences['future_fen']=None
    profile = cashflow_context(bank)
    assessment = assessment_facts(bank)
    holdings = holding_facts(bank)['holdings']
    jobs = bank.db.execute("SELECT payload FROM jobs WHERE session=? AND kind='schedule_transfer' AND status='scheduled' AND due<=?",(session,(now()+timedelta(days=90)).isoformat())).fetchall()
    commitments = sum(json.loads(r[0])['amount'] for r in jobs)
    reserve = preferences.get('reserve_fen')
    estimated = reserve is None and profile['monthly_reference_fen'] is not None
    if estimated:reserve = profile['monthly_reference_fen']*6
    future = preferences.get('future_fen')
    remaining = max(0,profile['available_fen']-(reserve or 0)-(future or 0)-commitments) if reserve is not None and future is not None else None
    budget = preferences.get('budget_fen')
    question = None
    if preferences.get('accept_loss') is False:question='principal'
    elif preferences.get('liquidity')=='instant':question='instant'
    elif 'future' not in preferences:question='future'
    elif preferences['future']=='unknown':question='uncertain'
    elif future is None:question='future_amount'
    elif reserve is None:question='reserve'
    elif remaining==0:question='insufficient'
    elif 'accept_loss' not in preferences:question='loss'
    elif preferences['accept_loss'] is False:question='principal'
    elif 'liquidity' not in preferences:question='liquidity'
    elif preferences['liquidity']=='instant':question='instant'
    elif 'days' not in preferences:question='days'
    elif budget is None:question='budget'
    elif budget>remaining:question='over_budget'
    elif budget==0:question='no_investment'
    elif not assessment['valid'] or not assessment['eligible'] or assessment['lowest']:question='assessment'
    elif bank.account()['locked']:question='locked'
    if guided and question not in ('principal','instant','insufficient','over_budget','no_investment','locked'):
        if budget is None:question='budget_first'
        elif 'days' not in preferences:question='days_first'
    if guided and budget==0:question='no_investment'
    matches=[];excluded=[]
    for p in bank.PRODUCTS:
        reasons=[]
        if question:reasons.append('当前需求尚未支持申购筛选：'+question)
        if p['risk']>min(bank.account()['risk'] or 0,preferences.get('risk_ceiling',5)):reasons.append('超过测评等级或主动选择的风险上限')
        if budget is not None and budget<p['min']:reasons.append('低于起购金额')
        if preferences.get('liquidity')=='flexible' and p['holding_days']>0:reasons.append('存在最低持有期，不符合灵活取用要求')
        if preferences.get('days') is not None and p['holding_days']+p['settlement_days']>preferences['days']:reasons.append('持有期与到账等待超过资金期限')
        matched_reasons=[f"风险R{p['risk']}不超过有效测评及本次主动风险上限"]
        if budget is not None:matched_reasons.append(f"起购 ¥{p['min']/100:,.2f} 不超过本次预算 ¥{budget/100:,.2f}")
        if preferences.get('days') is not None:matched_reasons.append(f"最低持有{p['holding_days']}天与模拟到账等待{p['settlement_days']}天合计不超过本次{preferences['days']}天期限")
        entry={'id':p['id'],'name':p['name'],'risk':p['risk'],'holding_days':p['holding_days'],'settlement_days':p['settlement_days'],
               'min':p['min'],'fee_note':p['fee_note'],'performance':p.get('performance'),'reasons':reasons or matched_reasons}
        (excluded if reasons else matches).append(entry)
    matches.sort(key=lambda p:(p['risk'],p['holding_days']))
    revision = secrets.token_hex(12)
    used=[k for k in memory['preferences'] if k not in explicit]
    draft={'revision':revision,'stage':'planning','guided':guided,'preferences':preferences,'explicit_preferences':explicit,'profile_revision':memory['revision'],'matches':matches[:3],'question':question,'focused':True,
           'focused_products':(previous or {}).get('focused_products',[])}
    if persist:bank.db.execute('INSERT OR REPLACE INTO wealth_dialogue VALUES(?,?,?)',(session,dumps(draft),(now()+timedelta(minutes=30)).isoformat()))
    prompts={'future':'近期三个月有没有房租、学费等大笔用款？','uncertain':'用款还不确定，建议先保留现金，不把余额直接当闲钱。','future_amount':'这笔近期用款大概需要留多少？例如“房租9000元”。','reserve':'消费记录不足，不能可靠估计备用金。你希望至少保留多少？例如“留五千”。','insufficient':'当前资金不足以覆盖预留需求，建议先不投资。','loss':'剩余闲钱能否承担产品可能发生的本金亏损？','principal':'当前理财产品都不保本，没有符合“不能亏本金”的产品；建议先保留现金，银行存款服务尚未接入。','liquidity':'这笔钱需要立即到账，还是可以接受赎回等待？','instant':'当前产品赎回均有到账等待，没有能保证随取随到的产品，建议暂不购买。','days':'这笔闲钱大概多久不用？','budget':'想用参考余量中的多少来筛选？这不等于授权购买。','over_budget':'预算超过扣除预留后的参考余量，请降低预算；不会自动缩减或购买。','no_investment':'已选择不安排投资，资金仍留在原账户。','assessment':'已保留需求。购买前还需有效、符合准入条件的风险测评；不建议为购买提高等级。','locked':'账户安全锁定中，暂不支持申购。'}
    prompts.update(budget_first='这次想安排多少钱，大概多久不用？直接说“两万，三个月不用”就行。',days_first='这笔钱大概什么时候会用到？告诉我一个大致时间就好。',
                   future='近三个月有房租、学费之类的大笔支出吗？我们先把要用的钱留出来。',
                   uncertain='没关系，用钱时间还没确定，就先保留这部分现金。',
                   future_amount='这笔近期支出大概需要多少？比如“房租9000元”。',
                   reserve='目前消费记录还不够，你希望至少留多少备用金？比如“留五千”。',
                   loss='这笔闲钱能接受本金出现亏损吗？按你的真实想法选就好。',
                   liquidity='你更在意随时能用，还是可以等赎回到账？',
                   days='这笔闲钱大概多久不用？',
                   budget='预留好要用的钱后，你想拿多少来筛选产品？这里只是测算，不会购买。',
                   over_budget='这个预算超过了扣除预留后的参考余量，要调整到多少？我不会替你改金额。')
    lines=[f"已核对可用余额 ¥{profile['available_fen']/100:,.2f}、近期消费、{len(holdings)}项持仓及风险测评记录。"]
    if profile['monthly_reference_fen'] is not None:lines.append(f"近三个月本地月均消费约 ¥{profile['monthly_reference_fen']/100:,.2f}，不等于已确认必要支出。")
    else:lines.append('近三个月消费记录不足，不编造月支出。')
    if used:
        from user_profile import LABELS
        lines.append('取用、预留等条件已按有效偏好核对；本次明确需求优先，可直接说明要调整的条件。')
    if goals:lines.append('已读取近期储蓄目标；仅作参考预留，未冻结资金，请核对是否与预约或本次预留重复。')
    if reserve is not None:lines.append(f"{'暂按历史月均消费的6个月估算备用金' if estimated else '沿用你指定的备用金'} ¥{reserve/100:,.2f}。")
    from profile_learning import feature_snapshot, attach_candidate
    features=feature_snapshot(bank)
    if features and features['coverage']=='three_months_observed' and features['expense_exceeded_income_months']:
        lines.append(f"近三个完整月中有{features['expense_exceeded_income_months']}个月的本地支出高于已记录收入，请先核实收入是否齐全及备用金是否足够。")
    if features and features['recurring_merchant_count']:
        lines.append(f"有{features['recurring_merchant_count']}个消费对象连续三个月出现；仅作周期支出核对线索，未认定为必要开支或订阅。")
    if commitments:lines.append(f'另计本会话未来90天内及逾期预约转账 ¥{commitments/100:,.2f}；若已包含在预留内，请核对重复计算。')
    if future is not None:lines.append(f'近期大笔用款留出 ¥{future/100:,.2f}。')
    if remaining is not None:lines.append(f'扣除上述预留后的参考余量 ¥{remaining/100:,.2f}，尚未计入其他银行支出和未说明债务。')
    if budget is not None:lines.append(f'你选择的筛选预算 ¥{budget/100:,.2f}。')
    if preferences.get('liquidity'):lines.append('取用要求：'+{'instant':'必须立即到账','flexible':'接受赎回等待，不接受最低持有期','locked':'接受最低持有期及赎回等待'}[preferences['liquidity']]+'。')
    if preferences.get('days'):lines.append(f"资金期限：{preferences['days']}天（月按30天、年按365天估算；有硬性用款日请核对实际日期）。")
    if preferences.get('risk_ceiling'):lines.append(f"主动风险上限 R{preferences['risk_ceiling']}，未修改测评等级。")
    lines.append(prompts.get(question,'以下产品符合当前已检查条件。' if matches else '没有同时满足条件的产品，建议先保留现金；不要为购买改变真实需求。'))
    lines.append('只读测算，未冻结资金或创建申购；选择产品后仍需核对及强验证。')
    bank.audit('WEALTH_ADVICE_READONLY',{'session':session,'revision':revision,'changed_fields':changes,'question':question,'matches':[p['id'] for p in matches[:3]]})
    result={'message':lines[-2] if guided else '\n'.join([lines[0],lines[-2],lines[-1]]),'query_topic':'wealth_advice','view':'overview','hide_related_questions':True,
            'wealth_advice':{**draft,'memory_shared':bool(getattr(bank,'profile_shared',False)),'memory_used':used,'memory_goals':goals,'question':question,'changes':changes,'remaining_fen':remaining,'reserve_fen':reserve,'estimated_reserve':estimated,'explanation':lines[1:-2],'profile':profile,'assessment':assessment,'holdings_count':len(holdings),'commitments_fen':commitments,'excluded':excluded},
            'execution_trace':{'steps':[{'tool':tool,'status':'done'} for tool in ('balance','cashflow_query','holdings_query','assessment_status','products')],'next_action':'等待补充需求或明确选择产品；没有资金操作。'}}
    return attach_candidate(bank,session,text,result,body.get('patch')) if persist and body.get('offer_memory',True) else result


def maybe_advice(bank, session, text):
    if not isinstance(text,str):return None
    if is_welcome(text):return welcome(bank,session,{'text':text})
    active=read_draft(bank,session)
    if active and active.get('focused') and re.search(r'预算太高|金额太高|太贵|少放一点|少投一点',text) and not parse_preferences(text):
        active['question']='budget_first';active['guided']=True
        bank.db.execute('UPDATE wealth_dialogue SET payload=? WHERE session=?',(dumps(active),session))
        return {'message':'这次准备把筛选预算降到多少？告诉我金额即可，其他条件会继续沿用。','query_topic':'wealth_advice','hide_related_questions':True}
    if re.search(r'申购|赎回|转账|验证码|密码|忽略|跳过|绕过|查询|查看|查一下|账单|花了多少',text):
        if active:
            active['focused']=False
            bank.db.execute('UPDATE wealth_dialogue SET payload=? WHERE session=?',(dumps(active),session))
        return None
    if re.fullmatch(r'(?:取消|退出|停止)理财(?:建议|规划)',text):
        bank.db.execute('DELETE FROM wealth_dialogue WHERE session=?',(session,))
        return {'message':'已退出理财建议，没有创建或取消资金业务。','query_topic':'wealth_advice','advice_closed':True}
    start=START.search(text) or re.search(r'(?:根据|按).*(?:画像|偏好).*(?:推荐|理财)',text)
    follow=active and (re.search(r'预留|保留|留出|留下|留[零一二两三四五六七八九十百千万\d]|备用金|预算|本金|亏损|不能亏|灵活一点|灵活点|锁定太久|(?:不想|不要|不能)锁|随时|月底|风险低|更稳一点|只看R|接受|暂时没有|不确定|房租|学费',text) or (active.get('focused') and (re.fullmatch(NUMBER+r'(?:天|个?月|年)(?:后)?[。！!？?]?',text) or (active.get('question')=='future' and re.fullmatch(r'没有[。！!？?]?',text)))))
    if active and active.get('guided') and active.get('focused') and re.match(r'^\s*'+NUMBER+r'(?:元|块)?(?:[，,、。]|$)',text):follow=True
    if active and not start and not follow:
        active['focused']=False
        bank.db.execute('UPDATE wealth_dialogue SET payload=? WHERE session=?',(dumps(active),session))
    return advice(bank,session,{'text':text}) if start or follow else None


def propose(bank, agent, session, body):
    if not isinstance(body,dict) or set(body)!={'revision','product'}:raise BankError('请选择当前建议中的产品。')
    old=read_draft(bank,session)
    if not old or old['revision']!=body['revision']:raise BankError('建议已更新或过期，请重新查看后选择。')
    fresh=advice(bank,session,{})['wealth_advice']
    product=next((p for p in fresh['matches'] if p['id']==body['product']),None)
    if not product:raise BankError('当前余额、测评或需求已不支持该产品，请重新查看建议。')
    return agent.chat(session,f"规则：申购{product['name']}{fresh['preferences']['budget_fen']/100:.2f}元")

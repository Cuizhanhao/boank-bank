"""Deterministic, read-only portfolio and travel-budget analysis."""
import json
import re
from datetime import date,datetime,timedelta
from banking import BankError,now,dumps,money
from record_queries import holding_facts
from wealth_dialogue import NUMBER,number


def amount(value,label):
    if type(value) is not int or not 0<=value<=100000000:raise BankError(label+'须为0至100万元的整数分。')
    return value


def deadline(value):
    try:
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ValueError()
        result=date.fromisoformat(value)
        if not 0<=(result-now().date()).days<=3650:raise ValueError()
        return result
    except ValueError:raise BankError('日期须为今天至未来3650天内的明确日期。') from None


def portfolio(bank,session,body=None):
    body={} if body is None else body
    if not isinstance(body,dict) or set(body)-{'need_fen','by_date'}:raise BankError('持仓分析参数不合法。')
    need=amount(body['need_fen'],'目标金额') if 'need_fen' in body else None
    by=deadline(body['by_date']) if 'by_date' in body else None
    if (need is None)!=(by is None):raise BankError('请同时提供用款金额和日期。')
    facts=holding_facts(bank);catalog={p['id']:p for p in bank.PRODUCTS};today=now().date()
    buckets={};positions=[];total=0;ready=0;available_by=0;unknown=0
    locked=bool(bank.account()['locked'])
    for h in facts['holdings']:
        p=catalog.get(h['product']);principal=h['amount_fen'];total+=principal
        risk='R'+str(p['risk']) if p else '待核对';buckets[risk]=buckets.get(risk,0)+principal
        arrival=None
        try:
            if p and h['unlock_at']:
                unlock=datetime.fromisoformat(h['unlock_at']).date()
                from settlement_rules import arrival as settlement_arrival
                arrival=settlement_arrival(p,now(),h['unlock_at']).date()
        except (TypeError,ValueError,KeyError,BankError):pass
        can=bool(p and h['can_apply_redeem'] and not locked)
        if can:ready+=principal
        if arrival is None:unknown+=principal
        eligible=bool(by and arrival and arrival<=by and not locked)
        if eligible:available_by+=principal
        positions.append({**h,'risk':risk,'category':p.get('category','待核对') if p else '待核对',
                          'can_apply_redeem':can,'estimated_arrival_date':arrival.isoformat() if arrival else None,
                          'meets_deadline':eligible if by else None})
    top=max(positions,key=lambda h:h['amount_fen'],default=None)
    share=(top['amount_fen']*10000+total//2)//total if top and total else 0
    pending=[]
    for row in bank.db.execute("SELECT payload,due,status FROM jobs WHERE session=? AND kind='redeem' AND status IN ('scheduled','blocked') ORDER BY due",(session,)):
        p=json.loads(row['payload']);pending.append({'name':p.get('name','理财'),'amount_fen':p['amount'],'due':row['due'],'status':row['status']})
    cash=bank.available_balance();funding=None
    if by:
        # Future redemption needs a new request and authorization. It is not cash today.
        planned=sum(json.loads(r['payload'])['amount'] for r in bank.db.execute("SELECT payload FROM jobs WHERE session=? AND kind='schedule_transfer' AND status IN ('scheduled','blocked') AND substr(due,1,10)<=?",(session,by.isoformat())))
        usable=max(0,cash-planned)
        funding={'need_fen':need,'by_date':by.isoformat(),'cash_fen':cash,'scheduled_outflow_fen':planned,
                 'cash_after_commitments_fen':usable,'eligible_redemption_fen':available_by,
                 'remaining_shortfall_fen':max(0,need-usable-available_by),'redemption_needed_fen':max(0,need-usable),
                 'notice':'预约转出只覆盖本会话已记录事项，未覆盖其他会话。赎回金额尚未到账，必须另行提交并验证；预计日期按本地T+自然日规则，不保证真实到账。未计未来收入、待结算到账及其他银行资金。'}
    result={'as_of':now().isoformat(),'principal_fen':total,'redeemable_now_fen':ready,'unavailable_now_fen':total-ready,
            'unknown_unlock_fen':unknown,'largest_position':{'name':top['name'],'amount_fen':top['amount_fen'],'share_bps':share} if top else None,
            'risk_distribution':[{'label':k,'amount_fen':v} for k,v in sorted(buckets.items())],
            'positions':positions,'pending':pending,'funding':funding,'account_locked':locked,
            'notice':'仅分析本地持仓本金，不是实时市值或收益。集中度只描述结构，不代表产品优劣，也不自动申购或赎回。'}
    lines=[f'当前持仓本金 ¥{money(total)}，其中 ¥{money(ready)} 已满足持有期，可申请赎回，申请后仍有到账等待。']
    if top:lines.append(f'最大单项为{top["name"]}，占持仓本金 {share/100:.2f}%；可展开查看风险分布及解锁时间。')
    if funding:lines.append(f'{by.isoformat()}用款 ¥{money(need)}：扣除已知预约后的当前现金 ¥{money(funding["cash_after_commitments_fen"])}，按演示规则可另行申请的到期持仓 ¥{money(available_by)}；参考缺口 ¥{money(funding["remaining_shortfall_fen"])}。')
    bank.audit('PORTFOLIO_ANALYSIS_READONLY',{'session':session,'principal_fen':total,'target':body,'executed':False})
    return {'message':'\n'.join(lines),'query_topic':'portfolio_analysis','portfolio_analysis':result}


def read_trip(bank,session):
    row=bank.db.execute('SELECT payload FROM travel_context WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
    return json.loads(row[0]) if row else None


def trip_patch(text):
    patch={}
    if re.search(r'[-负－]\s*\d|\d+\.\d{3,}|\d[eE][+-]?\d',text):raise BankError('请使用非负金额，最多两位小数。')
    for key,pattern in [('budget_fen',r'(?:旅行预算|出行预算|预算)(?:改为|改成|为|是)?\s*('+NUMBER+r')'),
                        ('reserve_fen',r'(?:生活费(?:预留|留)?|备用金(?:留)?|保留|预留|留出|留)(?:改为|改成|为|是)?\s*('+NUMBER+r')')]:
        m=re.search(pattern,text)
        if m:patch[key]=amount(int(number(m[1])*100),'金额')
    m=re.search(r'(?:玩|旅行|出行|行程)\s*(\d{1,2})\s*天',text)
    if m:patch['days']=int(m[1])
    m=re.search(r'(?:去|目的地[为是：:]?)([\u4e00-\u9fff]{2,12}?)(?=玩|旅行|出差|[，,。\s]|$)',text)
    if m:patch['destination']=m[1]
    m=re.search(r'\b(\d{4}-\d{2}-\d{2})\b',text)
    if m:patch['departure']=deadline(m[1]).isoformat()
    elif re.search(r'明天|后天',text):patch['departure']=(now().date()+timedelta(days=2 if '后天' in text else 1)).isoformat()
    else:
        m=re.search(r'下个?月\s*(\d{1,2})[号日]',text)
        if m:
            month=now().year*12+now().month
            try:patch['departure']=deadline(date(month//12,month%12+1,int(m[1])).isoformat()).isoformat()
            except ValueError:raise BankError('下月没有这个日期，请给出明确出发日期。')
    return patch


def travel(bank,session,body):
    if not isinstance(body,dict) or set(body)-{'text','patch','reset'}:raise BankError('旅行预算参数不合法。')
    if 'reset' in body and type(body['reset']) is not bool:raise BankError('重新规划参数不合法。')
    text=body.get('text','');patch=body.get('patch',{})
    if not isinstance(text,str) or len(text)>500 or not isinstance(patch,dict):raise BankError('请简短描述旅行预算。')
    allowed={'budget_fen','reserve_fen','departure','days','destination','split_percent'}
    if set(patch)-allowed:raise BankError('旅行信息包含未知字段。')
    parsed=trip_patch(text)
    if set(parsed)&set(patch):raise BankError('请不要同时提交冲突的文字和选项。')
    patch={**patch,**parsed}
    for k,v in patch.items():
        if k in ('budget_fen','reserve_fen'):amount(v,k)
        elif k=='departure':deadline(v)
        elif k=='days' and (type(v) is not int or not 1<=v<=90):raise BankError('行程天数须为1至90天。')
        elif k=='destination' and (not isinstance(v,str) or not 1<=len(v)<=30 or re.search(r'[\x00-\x1f]',v)):raise BankError('目的地须为1至30字。')
        elif k=='split_percent' and (not isinstance(v,dict) or set(v)!={'交通','住宿','餐饮','游玩','机动'} or any(type(n) is not int or not 0<=n<=100 for n in v.values()) or sum(v.values())!=100):raise BankError('分项比例须为整数，且五项合计100%。')
    old=None if body.get('reset') else read_trip(bank,session)
    prefs=dict(old.get('preferences',{})) if old else {};prefs.update(patch)
    if 'departure' in prefs and date.fromisoformat(prefs['departure'])<now().date():prefs.pop('departure')
    missing=[k for k in ('budget_fen','reserve_fen','departure') if k not in prefs]
    cash=bank.available_balance();out=0;funding=None;allocation=[]
    if not missing:
        for r in bank.db.execute("SELECT payload FROM jobs WHERE session=? AND kind='schedule_transfer' AND status IN ('scheduled','blocked') AND substr(due,1,10)<=?",(session,prefs['departure'])):out+=json.loads(r[0])['amount']
        budget=prefs['budget_fen'];protected=prefs['reserve_fen']+out
        funding={'available_fen':cash,'reserve_fen':prefs['reserve_fen'],'scheduled_outflow_fen':out,'travel_budget_fen':budget,
                 'remaining_fen':max(0,cash-protected-budget),'shortfall_fen':max(0,protected+budget-cash)}
        proportions=list(prefs.get('split_percent',{'交通':30,'住宿':35,'餐饮':20,'游玩':10,'机动':5}).items())
        values=[budget*n//100 for _,n in proportions]
        # Keep the displayed amounts equal to the user's budget, down to one cent.
        for i in sorted(range(5),key=lambda i:-(budget*proportions[i][1]%100))[:budget-sum(values)]:values[i]+=1
        allocation=[{'label':n,'percent':ratio,'amount_fen':v} for (n,ratio),v in zip(proportions,values)]
    questions={'budget_fen':'本次旅行预算多少？例如“预算8000元”。','reserve_fen':'旅行之外至少保留多少生活费或备用金？例如“留5000元”。','departure':'计划哪天出发？请给出明确日期，也可说“下个月20号”。'}
    question=missing[0] if missing else None
    message=questions[question] if question else (f'出发日 {prefs["departure"]}，旅行预算 ¥{money(prefs["budget_fen"])}，生活费预留 ¥{money(prefs["reserve_fen"])}。\n已知预约转出 ¥{money(out)}；'+(f'当前参考缺口 ¥{money(funding["shortfall_fen"])}，建议调整预算或补充真实资金安排。' if funding['shortfall_fen'] else f'扣除上述安排后参考剩余 ¥{money(funding["remaining_fen"])}。'))
    message+='\n仅做预算测算，不预订、不扣款、不冻结资金。'
    result={'preferences':prefs,'question':question,'funding':funding,'allocation':allocation,'focused':True,
            'notice':'交通住宿等为可修改的示例预算比例，不是实时报价。预约转出只覆盖本会话已记录事项，未覆盖其他会话；未计未确认订阅、其他银行支出或未来工资，不把持仓当作已到账现金。'}
    bank.db.execute('INSERT OR REPLACE INTO travel_context VALUES(?,?,?)',(session,dumps(result),(now()+timedelta(minutes=30)).isoformat()))
    bank.audit('TRAVEL_BUDGET_READONLY',{'session':session,'changed_fields':list(patch),'question':question,'executed':False})
    return {'message':message,'query_topic':'travel_budget','travel_budget':result}


def entry(bank,session,text):
    if not isinstance(text,str):return None
    text=re.sub(r'^规则[:：]\s*','',text.strip())
    if re.fullmatch(r'(?:请|帮我)?(?:(?:分析|检查)(?:一下)?(?:我的)?(?:理财)?持仓(?:分布|结构|集中度)?|(?:查看|看看)(?:一下)?(?:我的)?(?:理财)?持仓(?:分布|结构|集中度)|(?:我的)?(?:持仓分析|持仓体检|持仓结构|理财持仓分析|投资组合分析|持仓集中度))[。！？?]?',text):return portfolio(bank,session)
    active=read_trip(bank,session)
    start=bool(re.search(r'旅行预算|出行预算|旅游预算|旅行规划|出行规划',text))
    follow=bool(active and active.get('focused') and re.search(r'预算|生活费|备用金|出发|留\s*'+NUMBER+r'|下个?月\d+[号日]|\d{4}-\d{2}-\d{2}',text))
    if re.search(r'转账|申购|赎回|付款|预订|下单|验证码|密码|订阅|理财|持仓',text):start=follow=False
    if re.fullmatch(r'(?:取消|退出|停止)(?:旅行|出行)(?:预算|规划)',text):
        bank.db.execute('DELETE FROM travel_context WHERE session=?',(session,));return {'message':'已退出旅行预算，没有资金或预订操作。','query_topic':'travel_budget'}
    if start or follow:
        if start and re.search(r'不要|不做|先别|取消',text):return None
        return travel(bank,session,{'text':text})
    if active and active.get('focused'):
        active['focused']=False;bank.db.execute('UPDATE travel_context SET payload=? WHERE session=?',(dumps(active),session))
    return None

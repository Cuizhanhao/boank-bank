"""Local-only decision support and evidence. Never authorizes or executes payments."""
import json
import re
from datetime import date, datetime, timedelta
from banking import BankError, now, dumps

SOURCES={'balance':'账户账本及资金预留','bills':'所选日期的消费流水','cards':'银行卡状态与限额',
 'funding_options':'本会话用款条件、实时模拟余额、已知支出、持仓及模拟到账规则；未提交赎回',
 'fund_calendar':'当前可用余额、已授权预约及用户日历计划；预计收入非现金','redemption_tracking':'赎回结算任务与对应实际入账凭证','redemption_preview':'当前持仓、解锁及统一模拟到账规则；未提交赎回',
 'banking_advice':'大模型生成的办理建议；未核实目标银行的实时业务规则',
 'portfolio_analysis':'本地持仓本金、产品规则、解锁时间及本会话预约','travel_budget':'当前可用余额、用户预算与生活费预留、本会话预约',
 'wealth_advice':'本地余额、近三个月消费、持仓、风险测评、预约及本会话理财需求；含未确认假设',
 'cashflow_query':'近三个完整月本地消费流水与可用余额','goal_context':'本会话未过期的已确认理财目标',
 'products':'虚构产品目录与测评记录','assessment_status':'风险测评记录','holdings_query':'持仓、持有期及结算记录',
 'transaction_status':'本会话转账方案及账本凭证','task_status':'本会话办理及预约记录','recipients_query':'已登记收款人',
 'goal_plan':'本地账本、测评、虚构产品及用户确认的目标','health_check':'本地账户、测评、持仓与本会话预约',
 'recovery':'本会话请求记录、方案状态及账本凭证'}


def with_evidence(result,path=None):
    if not isinstance(result,dict):return result
    topic=result.get('query_topic') or ('bills' if result.get('report') else None)
    plan=result.get('plan')
    if topic in SOURCES:
        result['evidence']={'source':SOURCES[topic],'checked_at':now().isoformat(),'scope':'本地模拟数据；非真实银行结果','topic':topic}
        if topic=='banking_advice':result['evidence']['scope']='一般办理参考，未提交申请；具体要求以目标银行官方渠道为准'
        if result.get('goal_preview'):
            result['evidence']['source']='本地余额、消费流水及用户提供的目标；含未确认假设'
        if result.get('report'):
            result['evidence']['period']={k:result['report'][k] for k in ('start','end')}
        if topic=='transaction_status' and result.get('query_filters',{}).get('plan_id'):
            result['evidence']['plan_id']=result['query_filters']['plan_id']
    elif plan:
        result['evidence']={'source':'服务端业务方案状态','checked_at':now().isoformat(),'scope':'待确认不等于已执行；模拟记账不等于真实到账','topic':'transaction_status' if plan.get('kind') in ('transfer','schedule_transfer') else 'task_status',
                            'plan_id':plan['id'],'status':plan['status']}
    elif path in ('/api/assessment','/api/assessment/demo'):
        result['evidence']={'source':'本地风险测评结果','checked_at':now().isoformat(),'scope':'演示评分，非正式机构认定','topic':'assessment_status'}
    return result


def cashflow_context(bank):
    today=now().date();end=today.replace(day=1)-timedelta(days=1)
    month=today.year*12+today.month-1-3;start=date(month//12,month%12+1,1)
    rows=bank.db.execute("SELECT substr(at,1,7) month,COUNT(*) count,SUM(-amount) amount FROM ledger WHERE kind='expense' AND amount<0 AND substr(at,1,10)>=? AND substr(at,1,10)<=? GROUP BY substr(at,1,7)",(start.isoformat(),end.isoformat())).fetchall()
    total=sum(r['amount'] for r in rows)
    return {'available_fen':bank.available_balance(),'period_start':start.isoformat(),'period_end':end.isoformat(),
            'expense_fen':total,'expense_count':sum(r['count'] for r in rows),'months_with_records':len(rows),
            'monthly_reference_fen':(total+2)//3 if len(rows)==3 else None,'assessment_valid':bank.account()['assessment']['valid'],
            'notice':'仅统计本地消费，不含转账、投资及其他银行支出；记录不足时不推断月支出。'}


def confirmed_goal(bank,session):
    row=bank.db.execute('SELECT payload FROM advisory_context WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
    if not row:return {'goal':None,'authorization':'none'}
    data=json.loads(row[0])
    keys=('name','due','required_fen','monthly_fen','reserve_months','other_fen','budget_fen','accept_loss','liquidity')
    return {'goal':{k:data[k] for k in keys if k in data},'authorization':'none'}


def fen(value,name,positive=False):
    if type(value) is not int or not (1 if positive else 0)<=value<=100000000:
        raise BankError(name+'须为合法整数分，最多100万元。')
    return value


def goal_preview(bank,body):
    """Partial, explicitly provisional advice. Never stores confirmed preferences."""
    if set(body)-{'mode','name','due','required_fen'}:raise BankError('初步方案包含未知字段。')
    profile=cashflow_context(bank);available=profile['available_fen']
    name=body.get('name','用款目标')
    if not isinstance(name,str) or not 1<=len(name)<=40 or re.search(r'[\x00-\x1f]',name):raise BankError('目标名称无效。')
    required=body.get('required_fen')
    if required is not None:fen(required,'目标金额',True)
    due=body.get('due');days=None
    if due is not None:
        try:
            if not isinstance(due,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',due):raise ValueError()
            days=(date.fromisoformat(due)-now().date()).days
            if not 1<=days<=3650:raise ValueError()
        except (ValueError,TypeError):raise BankError('用款日期应在未来1至3650天。')
    lines=[f'先给你一版「{name}」初步安排，不用先填规划单。',f'当前可用余额 ¥{available/100:,.2f}。']
    if required is not None:
        lines.append(f'目标资金 ¥{required/100:,.2f}建议优先留出'+(f'，计划在 {due} 使用。' if due else '；用款时间尚未确定，先不建议锁定。'))
        if required>available:lines.append(f'当前仍缺 ¥{(required-available)/100:,.2f}；不要依赖不确定的投资收益补足。')
    else:lines.append('目标金额还不明确，暂不计算可投资金额；先保留近期用款及应急资金。')
    monthly=profile['monthly_reference_fen']
    if monthly is not None:
        reserve=monthly*6
        lines.append(f'近3个完整月本地月均消费约 ¥{monthly/100:,.2f}；按暂定6个月估算备用金约 ¥{reserve/100:,.2f}。这不是你已确认的必要支出，其他银行消费可能未计入。')
        if required is not None:lines.append(f'扣除目标与上述暂估备用金后的参考余量为 ¥{max(0,available-required-reserve)/100:,.2f}，尚未扣除其他用款，不等于投资预算。')
    else:lines.append('消费记录不足，无法可靠估算生活备用金；不会编造月支出或把全部余额当闲钱。')
    lines.append('方向上优先保证取用方便；在明确期限、预算和亏损承受意愿前，不推荐锁定期或不保本产品。')
    if not profile['assessment_valid']:lines.append('风险测评尚未完成或已失效，购买理财前需完成测评。')
    lines.append('这只是可修改的初步建议，未冻结资金、保存确认偏好或创建申购。')
    return {'message':'\n'.join(lines),'query_topic':'goal_plan','goal_preview':{'name':name,'due':due,'required_fen':required},'profile':profile}


def goal_plan(bank,session,body):
    if body.get('mode')=='preview':return goal_preview(bank,body)
    if not body:return {'message':'请确认目标、用款日期及必要支出，再测算可安排的闲钱。','profile':cashflow_context(bank),'query_topic':'goal_plan'}
    allowed={'name','due','required_fen','monthly_fen','reserve_months','other_fen','budget_fen','accept_loss','liquidity','confirmed'}
    if set(body)!=allowed or body.get('confirmed') is not True:raise BankError('请完整填写并明确确认目标信息。')
    name=body['name']
    if not isinstance(name,str) or not 1<=len(name.strip())<=40 or re.search(r'[\x00-\x1f]',name):raise BankError('目标名称须为1至40字。')
    try:
        if not isinstance(body['due'],str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',body['due']):raise ValueError()
        due=date.fromisoformat(body['due'])
    except (ValueError,TypeError):raise BankError('请选择明确的用款日期。')
    days=(due-now().date()).days
    if not 1<=days<=3650:raise BankError('用款日期须在未来1至3650天内。')
    required=fen(body['required_fen'],'目标用款',True);monthly=fen(body['monthly_fen'],'月必要支出',True)
    other=fen(body['other_fen'],'其他支出');budget=fen(body['budget_fen'],'理财预算')
    months=body['reserve_months']
    if type(months) is not int or months not in (3,6,12):raise BankError('请选择3、6或12个月备用金。')
    if type(body['accept_loss']) is not bool or body['liquidity'] not in ('instant','flexible','locked'):raise BankError('请明确本金和取用要求。')
    available=bank.available_balance();reserve=monthly*months;protected=required+reserve+other;remaining=max(0,available-protected)
    if budget>remaining:raise BankError('预算超过扣除目标用款、备用金及其他支出后的余额，请降低预算。')
    assessment=bank.account()['assessment'];risk=bank.account()['risk'];eligible=assessment['valid'] and assessment.get('eligible') and not assessment.get('lowest')
    matches=[];excluded=[]
    for p in bank.PRODUCTS:
        reasons=[]
        if not eligible:reasons.append('需有效且符合准入条件的风险测评')
        elif p['risk']>risk:reasons.append(f"产品R{p['risk']}高于测评C{risk}")
        if not budget:reasons.append('本次只保留资金，不安排投资')
        elif budget<p['min']:reasons.append('预算低于起购额')
        if not body['accept_loss']:reasons.append('产品不保本，不符合本金不可损失要求')
        if body['liquidity']=='instant':reasons.append('不能保证立即到账')
        elif body['liquidity']=='flexible' and p['holding_days']>0:reasons.append('最低持有期不符合灵活取用要求')
        if p['holding_days']+p['settlement_days']>days:reasons.append('持有期加结算等待超过资金期限')
        entry={'id':p['id'],'name':p['name'],'risk':p['risk'],'holding_days':p['holding_days'],'settlement_days':p['settlement_days'],
               'reasons':reasons or ['风险、预算、持有期及结算时间符合已确认条件；不代表保证收益或最优产品']}
        (excluded if reasons else matches).append(entry)
    matches.sort(key=lambda p:(p['risk'],p['holding_days']))
    result={'name':name.strip(),'due':due.isoformat(),'required_fen':required,'monthly_fen':monthly,'reserve_months':months,
            'reserve_fen':reserve,'other_fen':other,'protected_fen':protected,'available_fen':available,'remaining_fen':remaining,
            'shortfall_fen':max(0,protected-available),'budget_fen':budget,'matches':matches[:3],'excluded':excluded,
            'days':days,'accept_loss':body['accept_loss'],'liquidity':body['liquidity']}
    bank.db.execute('INSERT OR REPLACE INTO advisory_context VALUES(?,?,?)',(session,dumps(result),(now()+timedelta(minutes=10)).isoformat()))
    bank.audit('GOAL_PLAN_READONLY',{'session':session,'protected_fen':protected,'budget_fen':budget,'matches':[p['id'] for p in matches[:3]]})
    lines=[f"目标「{name.strip()}」：{due.isoformat()}需用 ¥{required/100:,.2f}，这部分资金不纳入理财预算。",
           f"另外保留备用金 ¥{reserve/100:,.2f}及其他用款 ¥{other/100:,.2f}；参考剩余 ¥{remaining/100:,.2f}。",
           f"本次筛选预算 ¥{budget/100:,.2f}；{'有产品符合已确认条件，可进一步查看。' if matches else '暂无匹配产品，建议先保留资金。'}"]
    if result['shortfall_fen']:lines.append(f"当前余额距离全部预留需求仍差 ¥{result['shortfall_fen']/100:,.2f}，未将未来收入或理财收益当作可用资金。")
    lines.append('仅为本地模拟测算，没有冻结、划转或申购。备用月数为用户选择的假设；实际申购仍需重新核验和授权。')
    return {'message':'\n'.join(lines),'goal_plan':result,'query_topic':'goal_plan','view':'overview'}


def health_check(bank,session,body):
    if body!={'enabled':True}:raise BankError('请主动开启本次资金健康检查。')
    items=[];a=bank.account()['assessment'];today=now()
    if not a['valid']:items.append({'level':'warning','text':'风险测评未完成或已失效，购买理财前需要测评。'})
    elif (datetime.fromisoformat(a['expires_at'])-today).days<=30:items.append({'level':'warning','text':'风险测评将在30天内到期，请及时更新。'})
    else:items.append({'level':'success','text':'风险测评当前有效。'})
    jobs=bank.db.execute("SELECT due,payload FROM jobs WHERE session=? AND kind='schedule_transfer' AND status='scheduled' AND due<=? ORDER BY due",(session,(today+timedelta(days=7)).isoformat())).fetchall()
    total=sum(json.loads(r['payload'])['amount'] for r in jobs);available=bank.available_balance()
    if jobs:items.append({'level':'warning' if total>available else 'info','text':f'本会话未来7天内（含逾期未处理）有{len(jobs)}笔预约转账，共 ¥{total/100:,.2f}；'+('当前可用余额不足以覆盖。' if total>available else '按当前余额可覆盖，但未来支出可能改变结果。')})
    from record_queries import holding_facts
    holdings=holding_facts(bank)['holdings'];count=sum(h['can_apply_redeem'] for h in holdings)
    items.append({'level':'info','text':f'当前{len(holdings)}项持仓中，{count}项已满足持有期，可申请赎回；不等于已到账。'})
    row=bank.db.execute('SELECT payload FROM advisory_context WHERE session=? AND expires>?',(session,today.isoformat())).fetchone()
    if row:
        g=json.loads(row[0]);remaining=available-total-g['protected_fen']-g['budget_fen']
        items.append({'level':'warning' if remaining<0 else 'info','text':f'结合刚确认的目标「{g["name"]}」、本次预算及近期预约，'+(f'参考资金缺口 ¥{-remaining/100:,.2f}。' if remaining<0 else '当前可覆盖。')+'这是未计未来收入的静态测算；若预约已包含在目标支出内，请避免重复预留。'})
    else:items.append({'level':'info','text':'尚无本会话已确认的目标用款，无法核对近期目标资金冲突；可先做目标理财规划。'})
    items.append({'level':'info','text':'未读取订阅扣费；查询续费信息需要另行确认。'})
    bank.audit('HEALTH_CHECK_READONLY',{'session':session,'items':len(items),'subscriptions_read':False})
    return {'message':'本次资金健康检查已完成。仅检查本地模拟数据，不持续监控、不自动交易。',
            'health_items':items,'query_topic':'health_check','view':'overview','suggested_actions':['查询订阅','目标理财规划']}


def recovery_check(bank,session,body):
    if set(body)-{'request_id','plan_id'}:raise BankError('状态核验参数不合法。')
    for value in body.values():
        if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',value):raise BankError('状态核验标识不合法。')
    request=None;pid=body.get('plan_id');lines=[]
    if body.get('request_id'):
        request=bank.db.execute('SELECT path,response FROM requests WHERE session=? AND key=?',(session,body['request_id'])).fetchone()
        if request:
            cached=json.loads(request['response']);pid=pid or (cached.get('plan') or {}).get('id')
            lines.append('找到对应请求的已保存响应，未重新发送原操作。')
        else:lines.append('未找到对应请求的已保存响应；不能据此判断交易失败或成功，请勿重复提交资金操作。')
    if pid:
        row=bank.db.execute('SELECT id,status,payload,expires FROM plans WHERE id=? AND session=?',(pid,session)).fetchone()
        if row:
            status=row['status'];status='expired' if status=='pending' and row['expires']<=now().isoformat() else status
            from record_queries import STATUS
            lines.append('对应业务当前状态：'+STATUS.get(status,status)+'。')
            ledger=bank.db.execute('SELECT id FROM ledger WHERE plan_id=?',(pid,)).fetchone()
            job=bank.db.execute('SELECT id,status FROM jobs WHERE session=? AND source_plan=?',(session,pid)).fetchone()
            if job and not ledger:ledger=bank.db.execute('SELECT id FROM ledger WHERE plan_id=?',(job['id'],)).fetchone()
            lines.append('已找到模拟记账凭证：'+ledger['id']+'。' if ledger else '没有对应记账凭证；预约创建或赎回受理不等于到账。')
            if job:lines.append('后续处理状态：'+STATUS.get(job['status'],job['status'])+'。')
        else:lines.append('未找到属于当前会话的对应业务；状态仍待核实。')
    if not lines:
        from record_queries import query_records
        lines.append(query_records(bank,session,'task_status')['message'])
    lines.append('本次仅核验，不自动重试、恢复或撤销交易。若仍不确定，可申请本机人工接管。')
    bank.audit('RECOVERY_CHECK',{'session':session,'request_found':bool(request),'plan_id':pid})
    return {'message':'\n'.join(lines),'query_topic':'recovery','view':'overview','suggested_actions':['查看办理进度','人工接管']}

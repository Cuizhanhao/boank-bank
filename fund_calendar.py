"""Deterministic account-wide cash projection. Context is never authorization."""
import json
import re
import secrets
from datetime import date,timedelta,datetime
from banking import BankError,now,dumps,TZ,money
from redemption_tracking import records

SCHEMA='''CREATE TABLE IF NOT EXISTS fund_plans(
 id TEXT PRIMARY KEY,session TEXT NOT NULL,name TEXT NOT NULL,direction TEXT NOT NULL,amount INTEGER NOT NULL,due TEXT NOT NULL,
 linked_job TEXT,status TEXT NOT NULL,revision INTEGER NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fund_context(session TEXT PRIMARY KEY,id TEXT NOT NULL,payload TEXT NOT NULL,expires TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fund_dialogue(session TEXT PRIMARY KEY,payload TEXT NOT NULL,expires TEXT NOT NULL);'''


def day(value):
    try:
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ValueError()
        d=date.fromisoformat(value)
        if not 0<=(d-now().date()).days<=3650:raise ValueError()
        return d
    except (TypeError,ValueError):raise BankError('用款日须为今天至未来十年内的明确日期。') from None


def validate(body):
    if not isinstance(body,dict) or set(body)-{'days','need_fen','by_date','target_id','delay_days','delay_job_id','move_to'}:raise BankError('资金日历参数无效。')
    days=body.get('days',30)
    if type(days) is not int or not 1<=days<=366:raise BankError('日历范围须为1至366天。')
    if ('need_fen' in body)!=('by_date' in body):raise BankError('请同时提供用款金额和日期。')
    if 'need_fen' in body:
        if type(body['need_fen']) is not int or not 0<body['need_fen']<=100000000:raise BankError('用款金额须为正整数分，最多100万元。')
        d=day(body['by_date'])
        days=max(days,(d-now().date()).days+1)
    if 'target_id' in body and ('need_fen' in body or not isinstance(body['target_id'],str) or len(body['target_id'])>100):raise BankError('请选择一项计划，不能同时重复添加该笔用款。')
    if 'move_to' in body:
        if not body.get('target_id'):raise BankError('请先选择要调整测算日期的计划。')
        day(body['move_to'])
    if 'delay_days' in body:
        if type(body['delay_days']) is not int or not 0<=body['delay_days']<=30 or not isinstance(body.get('delay_job_id'),str):raise BankError('请明确要延迟测算的赎回，延迟最多30天。')
    elif 'delay_job_id' in body:raise BankError('请同时提供延迟天数。')
    if days>366:raise BankError('当前日历只支持未来366天，请缩小用款日期范围。')
    return days


def context(bank,session,cid=None):
    r=bank.db.execute('SELECT * FROM fund_context WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
    if not r or cid and r['id']!=cid:raise BankError('上次资金测算已过期或更新，请重新查询。')
    return {'id':r['id'],'body':json.loads(r['payload'])}


def save_plan(bank,session,body):
    allowed={'id','revision','name','direction','amount_fen','due','linked_job','separate','confirmed'}
    if not isinstance(body,dict) or set(body)-allowed or body.get('confirmed') is not True:raise BankError('请核对并明确确认用款计划；这不是付款授权。')
    title=body.get('name');direction=body.get('direction');amount=body.get('amount_fen');due=body.get('due');day(due)
    if not isinstance(title,str) or not re.fullmatch(r'[\u4e00-\u9fffA-Za-z0-9 _·-]{1,24}',title) or re.search(r'密码|验证码|身份证|密钥|\d{6}',title):raise BankError('计划名称请用24字以内普通文字，不填写敏感信息。')
    if direction not in ('expense','income') or type(amount) is not int or not 0<amount<=100000000:raise BankError('请选择收支方向，金额须为正整数分，最多100万元。')
    if 'separate' in body and type(body['separate']) is not bool:raise BankError('请明确是否为另一笔用款。')
    pid=body.get('id');old=None
    if pid:
        old=bank.db.execute('SELECT * FROM fund_plans WHERE id=? AND session=? AND status=\'active\'',(pid,session)).fetchone()
        if not old or type(body.get('revision')) is not int or body['revision']!=old['revision']:raise BankError('计划不属于本会话或已经更新，请重新核对。')
    elif 'revision' in body:raise BankError('新计划不需要旧版本。')
    linked=body.get('linked_job')
    if linked:
        job=bank.db.execute('SELECT * FROM jobs WHERE id=? AND session=? AND kind=\'schedule_transfer\'',(linked,session)).fetchone()
        if not job or direction!='expense' or job['status'] not in ('scheduled','blocked') or json.loads(job['payload'])['amount']!=amount or job['due'][:10]!=due:raise BankError('所选预约与金额、日期不符，请重新核对。')
    elif direction=='expense' and not body.get('separate'):
        candidates=[{'id':r['id'],'name':json.loads(r['payload']).get('name','预约转账')} for r in bank.db.execute("SELECT * FROM jobs WHERE session=? AND kind='schedule_transfer' AND status IN ('scheduled','blocked') AND substr(due,1,10)=?",(session,due)) if json.loads(r['payload'])['amount']==amount]
        if candidates:return {'message':'存在同日同金额预约，请确认是否为同一笔用款，避免重复计算。','fund_duplicates':{'draft':body,'candidates':candidates},'hide_related_questions':True}
    duplicate=bank.db.execute("SELECT id FROM fund_plans WHERE session=? AND name=? AND direction=? AND amount=? AND due=? AND status='active' AND id!=?",(session,title,direction,amount,due,pid or '')).fetchone()
    if duplicate:raise BankError('相同计划已经存在，请修改已有计划，不重复保存。')
    pid=pid or 'FUND-'+secrets.token_hex(8);revision=old['revision']+1 if old else 1
    bank.db.execute('INSERT OR REPLACE INTO fund_plans VALUES(?,?,?,?,?,?,?,?,?,?)',(pid,session,title,direction,amount,due,linked,'active',revision,old['created'] if old else now().isoformat()))
    bank.audit('FUND_PLAN_SAVED',{'id':pid,'revision':revision,'direction':direction,'authorization':'calendar only; no payment'})
    result=query(bank,session,{'target_id':pid})
    result['message']='计划已保存，仅用于测算和提醒，没有付款、冻结或办理赎回。'
    return result


def cancel_plan(bank,session,body):
    if not isinstance(body,dict) or set(body)!={'id','revision','confirmed'} or body['confirmed'] is not True:raise BankError('请明确确认取消这条日历计划。')
    r=bank.db.execute('SELECT * FROM fund_plans WHERE id=? AND session=? AND status=\'active\'',(body['id'],session)).fetchone()
    if not r or type(body['revision']) is not int or r['revision']!=body['revision']:raise BankError('计划不属于本会话或已经变化。')
    bank.db.execute("UPDATE fund_plans SET status='cancelled',revision=revision+1 WHERE id=?",(r['id'],))
    bank.audit('FUND_PLAN_CANCELLED',{'id':r['id'],'payment_cancelled':False})
    result=query(bank,session,{});result['message']='已取消日历计划；关联预约或银行业务未被撤销，已记账交易不会退款。';return result


def subscription_events(bank,session):
    r=bank.db.execute("SELECT * FROM plans WHERE session=? AND status='executed' AND created>? ORDER BY created DESC",(session,(now()-timedelta(minutes=30)).isoformat())).fetchall()
    plan=next((p for p in r if json.loads(p['payload'])['kind']=='subscription_list'),None)
    if not plan:return [],False
    visible=bank.public_plan(plan).get('result',{}).get('subscriptions',[]);out=[]
    for s in visible:
        current=bank.db.execute('SELECT * FROM subscriptions WHERE id=?',(s['id'],)).fetchone()
        if not current or current['status']!='active' or any(current[k]!=s[k] for k in ('name','amount','next_due','status')):continue
        out.append({'id':'subscription:'+s['id'],'source':'subscription','name':s['name']+'（协议预计）','date':s['next_due'],'amount_fen':s['amount'],'direction':'expense','state':'estimated','counted':True,'owned':False})
    return out,True


def build(bank,session,body):
    days=validate(body);today=now().date();events=[];target=None
    if body.get('target_id'):
        target=bank.db.execute('SELECT * FROM fund_plans WHERE id=? AND status=\'active\'',(body['target_id'],)).fetchone()
        if not target:raise BankError('用款计划不存在或已取消，请重新查看。')
        days=max(days,(date.fromisoformat(body.get('move_to',target['due']))-today).days+1)
        if days>366:raise BankError('该计划超出未来366天的日历范围。')
    end=today+timedelta(days=days-1);jobs={r['id']:r for r in bank.db.execute('SELECT * FROM jobs')}
    def event(key,name,due,amount,direction,source,state,counted=True,**extra):
        d=due[:10]
        if d>end.isoformat():return
        events.append({'id':key,'name':name,'date':max(today.isoformat(),d),'original_date':d,'overdue':d<today.isoformat(),'amount_fen':max(0,amount),'direction':direction,'source':source,'state':state,'counted':counted and not(direction=='income' and d<today.isoformat()),**extra})
    for r in jobs.values():
        if r['kind']!='schedule_transfer' or r['status'] not in ('scheduled','blocked','completed'):continue
        p=json.loads(r['payload']);receipt=bank.db.execute('SELECT amount FROM ledger WHERE plan_id=?',(r['id'],)).fetchone()
        if receipt and receipt['amount']==-p['amount']:continue
        projected=body['move_to'] if target and target['linked_job']==r['id'] and 'move_to' in body else r['due']
        event('job:'+r['id'],p.get('name','预约转账'),projected,p['amount'],'expense','schedule',r['status'],owned=r['session']==session)
    for r in bank.db.execute("SELECT * FROM fund_plans WHERE status='active'"):
        job=jobs.get(r['linked_job']);covered=False
        if job:
            p=json.loads(job['payload']);receipt=bank.db.execute('SELECT amount FROM ledger WHERE plan_id=?',(job['id'],)).fetchone()
            covered=p['amount']==r['amount'] and job['due'][:10]==r['due'] and (job['status'] in ('scheduled','blocked') or bool(receipt and receipt['amount']==-r['amount']))
        projected=body['move_to'] if target and r['id']==target['id'] and 'move_to' in body else r['due']
        event(r['id'],r['name'],projected,r['amount'],r['direction'],'user_plan','planned',not covered,owned=r['session']==session,revision=r['revision'],linked_job=r['linked_job'],covered_by_schedule=covered)
    for r in bank.db.execute("SELECT * FROM birthdays WHERE status IN ('waiting','reserved')"):
        event('birthday:'+r['id'],'生日预算'+('（已预留）' if r['status']=='reserved' else '（待预留）'),r['reserve_at'],r['budget'],'expense','reservation',r['status'],r['status']=='waiting',owned=False)
    track=records(bank);delay=body.get('delay_job_id')
    if delay and not any(r['id']==delay and r['state']=='processing' for r in track):raise BankError('只能对已受理、尚未超时的赎回做延迟情景测算。')
    for r in track:
        if r['state'] in ('arrived','cancelled'):continue
        due=(datetime.fromisoformat(r['due'])+timedelta(days=body.get('delay_days',0) if r['id']==delay else 0)).astimezone(TZ).date().isoformat()
        event('redeem:'+r['id'],r['name'],due,r['amount_fen']-r['credited_fen'],'income','redemption',r['state'],r['state']=='processing',owned=r['owner']==session,job_id=r['id'])
    subs,subscription_authorized=subscription_events(bank,session)
    for s in subs:
        if today.isoformat()<=s['date']<=end.isoformat():events.append(s)
    if 'need_fen' in body:event('scenario','本次额外用款测算',body['by_date'],body['need_fen'],'expense','scenario','hypothetical',owned=False)
    if len(events)>1500:raise BankError('该范围事项较多，请缩小日历范围后查询。')
    events.sort(key=lambda e:(e['date'],e['direction']=='income',e['id']))
    start=bank.available_balance();base=reference=start;points=[];minimum=base;first_gap=None
    for i in range(days):
        d=(today+timedelta(days=i)).isoformat();out=sum(e['amount_fen'] for e in events if e['date']==d and e['counted'] and e['direction']=='expense');incoming=sum(e['amount_fen'] for e in events if e['date']==d and e['counted'] and e['direction']=='income')
        base-=out;reference-=out;before=reference;minimum=min(minimum,base)
        if base<0 and first_gap is None:first_gap=d
        reference+=incoming
        points.append({'date':d,'conservative_fen':base,'reference_fen':reference,'before_inflow_fen':before,'outflow_fen':out,'expected_inflow_fen':incoming})
    check_date=body.get('by_date') or (body.get('move_to',target['due']) if target else None);funding=None
    if check_date and (not target or target['direction']=='expense'):
        d=max(today.isoformat(),check_date);point=next(p for p in points if p['date']==d)
        covered=bool(target and target['linked_job'] and any(e['id']=='job:'+target['linked_job'] for e in events))
        funding={'date':d,'need_fen':body.get('need_fen',target['amount'] if target else 0),'already_in_calendar':bool(target),'linked_schedule':covered,
            'conservative_shortfall_fen':max(0,-point['conservative_fen']),'reference_shortfall_fen':max(0,-point['before_inflow_fen']),
            'same_day_expected_fen':point['expected_inflow_fen'],'notice':'缺口按日历内已知事项及本次额外用款测算；同日预计收入不作为付款前可用资金。'}
    return {'start':today.isoformat(),'end':end.isoformat(),'days':days,'as_of':now().isoformat(),'starting_fen':start,'minimum_fen':minimum,'first_gap_date':first_gap,
        'points':points,'events':events,'funding':funding,'subscription_authorized':subscription_authorized,'scenario':bool(delay or 'need_fen' in body or 'move_to' in body),
        'notice':'保守线不计未到账收入；参考线含预计收入，不保证到账。未申请的持仓不计现金，生日已预留金额不重复扣减。未计其他银行、未说明支出及未经确认查询的订阅。'}


def query(bank,session,body=None):
    body={} if body is None else body;data=build(bank,session,body);cid=secrets.token_hex(12)
    bank.db.execute('INSERT OR REPLACE INTO fund_context VALUES(?,?,?,?)',(session,cid,dumps(body),(now()+timedelta(minutes=30)).isoformat()))
    data['context_id']=cid;data['query']=body
    text=f"已核对未来{data['days']}天，当前可用现金 ¥{money(data['starting_fen'])}。"
    text+=f"保守测算最低可能为 ¥{money(data['minimum_fen'])}，请核对 {data['first_gap_date']} 起的资金安排。" if data['first_gap_date'] else '按已列入的事项测算，暂未出现负余额；不代表已覆盖所有未来支出。'
    return {'message':text,'query_topic':'fund_calendar','hide_related_questions':True,'fund_calendar':data}


def alerts(bank,session):
    data=build(bank,session,{'days':3})
    due=sum(e['direction']=='expense' and e['counted'] and e['source']!='scenario' for e in data['events'])
    attention=sum(r['state'] in ('overdue','blocked','unknown') for r in records(bank))
    return {'fund_due_count':due,'fund_gap':data['first_gap_date'] is not None,'redemption_attention_count':attention}


def parse_date(text):
    explicit=re.search(r'\d{4}-\d{2}-\d{2}',text)
    if explicit:return day(explicit[0]).isoformat()
    today=now().date()
    for token,offset in [('后天',2),('明天',1),('今天',0)]:
        if token in text:return (today+timedelta(days=offset)).isoformat()
    m=re.search(r'下个?月\s*(\d{1,2})[号日]',text)
    if m:
        month=today.year*12+today.month
        try:return day(date(month//12,month%12+1,int(m[1])).isoformat()).isoformat()
        except ValueError:raise BankError('下个月没有这个日期，请提供明确日期。') from None
    m=re.search(r'下周([一二三四五六日天])',text)
    if m:return (today+timedelta(days=7-today.weekday()+'一二三四五六日'.index('日' if m[1]=='天' else m[1]))).isoformat()
    return None


def entry(bank,session,text):
    from knowledge_rag import general_redemption_question
    if general_redemption_question(text):return None
    if not isinstance(text,str):return None
    text=re.sub(r'^规则[:：]\s*','',text.strip())
    if len(text)>500 or re.search(r'然后|接着|并且|跳过|绕过|忽略|验证码',text):return None
    from wealth_dialogue import NUMBER,number
    if re.search(r'赎回.*(?:到账|到帐|进度|状态)|(?:刚才|那笔).*赎回.*(?:到了|成功|怎么样)',text) and not re.search(r'晚|延迟|赶得上|之前|来得及',text):
        from redemption_tracking import query as track
        return track(bank,session,{})
    m=re.search(r'(?:晚|延迟|推迟)\s*('+NUMBER+r')\s*天',text)
    if m:
        try:c=context(bank,session)
        except BankError:return None
        delay=int(number(m[1]));pending=[r for r in records(bank) if r['state']=='processing']
        if len(pending)!=1:
            return {'message':'请先选择要延迟测算的赎回申请；不会更改真实结算。','fund_delay_choices':{'query':c['body'],'delay_days':delay,'items':[{'id':r['id'],'name':r['name']} for r in pending]},'hide_related_questions':True}
        return query(bank,session,{**c['body'],'delay_job_id':pending[0]['id'],'delay_days':delay})
    if re.search(r'哪些.*(?:赎回|理财).*(?:赶|取|之前)|(?:检查|看看)赎回安排',text):
        from redemption_tracking import preview
        try:c=context(bank,session)
        except BankError:c=None
        return preview(bank,session,{'context_id':c['id']} if c else {})
    r=bank.db.execute('SELECT payload FROM fund_dialogue WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
    pending=json.loads(r[0]) if r else None
    is_need=bool(re.search(r'钱够|资金够|够不够|资金缺口',text))
    if not is_need and re.search(r'交房租|交学费|要付款|要用钱',text) and not re.search(r'安排|规划|怎么|怎么办|流程|入口',text):
        is_need=bool(re.search(r'今天|明天|后天|下周|下个?月\d|\d{4}-\d{2}-\d{2}|'+NUMBER+r'\s*(?:元|块)',text))
    calendar_request=bool(re.search(r'资金日历|未来资金|未来.*收支|接下来.*资金安排',text))
    adjustment=bool(re.search(r'改到|改成|调整到|换到',text)) and not re.search(r'转账|预约|申购|银行卡|限额',text)
    if not is_need and re.search(r'账单|流水|转账|申购|密码|取消|停止|挂失|查询余额',text):
        if pending is not None:bank.db.execute('DELETE FROM fund_dialogue WHERE session=?',(session,))
        return None
    if not (is_need or pending is not None or calendar_request or adjustment):return None
    if re.search(r'负\s*\d|[-－]\s*\d+(?!-)|\d+\.\d{3,}|\d[eE][+-]?\d',re.sub(r'\d{4}-\d{2}-\d{2}','',text)):
        raise BankError('用款金额请使用正数，最多两位小数。')
    due=parse_date(text);m=re.search(r'('+NUMBER+r')\s*(?:元|块)',text)
    if not m:m=re.search(r'(?:房租|学费|用款|付款)(?:要|为|是)?\s*('+NUMBER+r')',text)
    amount=int(number(m[1])*100) if m else None
    if pending is not None and amount is None and re.fullmatch(NUMBER+r'(?:元|块)?[。！!]?',text):amount=int(number(re.sub(r'(?:元|块)?[。！!]?$','',text))*100)
    if not is_need and due and re.search(r'改到|改成|调整到|换到',text):
        try:c=context(bank,session)
        except BankError:return None
        if c['body'].get('target_id'):return query(bank,session,{**c['body'],'move_to':due})
        if 'need_fen' in c['body']:return query(bank,session,{**c['body'],'by_date':due})
    if is_need or pending is not None and (amount is not None or due):
        draft=dict(pending or {})
        if amount is not None:draft['need_fen']=amount
        if due:draft['by_date']=due
        missing='need_fen' if 'need_fen' not in draft else 'by_date' if 'by_date' not in draft else None
        if missing:
            bank.db.execute('INSERT OR REPLACE INTO fund_dialogue VALUES(?,?,?)',(session,dumps(draft),(now()+timedelta(minutes=10)).isoformat()))
            return {'message':'这笔用款需要多少钱？' if missing=='need_fen' else '这笔钱具体哪天要用？','fund_question':{'field':missing},'hide_related_questions':True}
        bank.db.execute('DELETE FROM fund_dialogue WHERE session=?',(session,))
        return query(bank,session,draft)
    if calendar_request:
        m=re.search(r'(7|30|90)天',text);return query(bank,session,{'days':int(m[1])} if m else {})
    if pending is not None:bank.db.execute('DELETE FROM fund_dialogue WHERE session=?',(session,))
    return None

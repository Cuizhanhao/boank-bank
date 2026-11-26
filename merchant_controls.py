"""Merchant-scoped controls and protocol-bound charge evidence for the local bank."""
import json
import re
import secrets
from datetime import datetime, timedelta
from banking import BankError, dumps, money, now

KINDS={'merchant_block','merchant_unblock','subscription_charge'}


def initialize(bank):
    bank.db.executescript('''
      CREATE TABLE IF NOT EXISTS merchants(id TEXT PRIMARY KEY,name TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS subscription_merchants(subscription_id TEXT PRIMARY KEY,merchant_id TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS merchant_controls(merchant_id TEXT PRIMARY KEY,blocked INTEGER NOT NULL,revision INTEGER NOT NULL,updated TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS subscription_charge_links(ledger_id TEXT PRIMARY KEY,subscription_id TEXT NOT NULL,merchant_id TEXT NOT NULL);
    ''')
    with bank.db:ensure_mappings(bank)


def ensure_mappings(bank):
    for s in bank.db.execute('SELECT id,name FROM subscriptions').fetchall():
        if not bank.db.execute('SELECT 1 FROM subscription_merchants WHERE subscription_id=?',(s['id'],)).fetchone():
            # Never merge two protocols merely because their display names match.
            mid='merchant-'+s['id']
            bank.db.execute('INSERT OR IGNORE INTO merchants VALUES(?,?)',(mid,s['name']))
            bank.db.execute('INSERT INTO subscription_merchants VALUES(?,?)',(s['id'],mid))
            bank.db.execute('INSERT OR IGNORE INTO merchant_controls VALUES(?,0,0,?)',(mid,now().isoformat()))


def merchant(bank,sid):
    row=bank.db.execute('''SELECT m.id,m.name,c.blocked,c.revision FROM subscription_merchants sm
        JOIN merchants m ON m.id=sm.merchant_id JOIN merchant_controls c ON c.merchant_id=m.id
        WHERE sm.subscription_id=?''',(sid,)).fetchone()
    if not row:raise BankError('商户绑定资料不足，请重新查询并核对。')
    return dict(row)


def snapshot(bank,sid):
    m=merchant(bank,sid)
    links=[dict(r) for r in bank.db.execute('''SELECT s.* FROM subscriptions s JOIN subscription_merchants sm
        ON sm.subscription_id=s.id WHERE sm.merchant_id=? ORDER BY s.id''',(m['id'],))]
    return {'merchant':m,'protocols':links}


def charge_check(bank,sid):
    sub=bank.db.execute('SELECT * FROM subscriptions WHERE id=?',(sid,)).fetchone()
    if not sub:raise BankError('订阅不存在。')
    m=merchant(bank,sid)
    reason=('商户后续模拟扣款已阻止' if m['blocked'] else '订阅协议已取消' if sub['status']!='active'
            else '账户已安全锁定' if bank.account()['locked'] else '模拟储蓄卡不可用' if not bank.db.execute("SELECT 1 FROM cards WHERE id='card1' AND status='active'").fetchone()
            else '可用余额不足' if bank.available_balance()<sub['amount'] else None)
    return {'merchant_id':m['id'],'subscription_id':sid,'blocked':bool(m['blocked']),
            'would_allow':reason is None,'reason':reason or '当前未命中扣款限制，实际扣款仍需另行确认及验证码',
            'amount_fen':sub['amount'],'simulation':True,'debited':False}


def insights(bank,sid):
    sub=bank.db.execute('SELECT * FROM subscriptions WHERE id=?',(sid,)).fetchone()
    m=merchant(bank,sid)
    rows=[dict(r) for r in bank.db.execute('''SELECT l.id,l.at,-l.amount amount_fen FROM ledger l
        JOIN subscription_charge_links b ON b.ledger_id=l.id
        WHERE b.subscription_id=? AND b.merchant_id=? AND l.kind='expense' AND l.amount<0 AND l.at<=?
        ORDER BY l.at DESC,l.id DESC''',(sid,m['id'],now().isoformat()))]
    this=now().strftime('%Y-%m');previous=(now().replace(day=1)-timedelta(days=1)).strftime('%Y-%m')
    recent=rows[:4];change=None;warnings=[]
    if len(rows)>=2:
        latest,old=rows[:2];delta=latest['amount_fen']-old['amount_fen']
        change={'previous_fen':old['amount_fen'],'latest_fen':latest['amount_fen'],'delta_fen':delta,
                'percent':round(delta*100/old['amount_fen'],2),'previous_date':old['at'][:10],'latest_date':latest['at'][:10]}
        if delta>0:warnings.append(f"最近实扣由 ¥{money(old['amount_fen'])} 变为 ¥{money(latest['amount_fen'])}，增加 ¥{money(delta)}（{change['percent']:g}%），请核对。")
        elif delta<0:warnings.append(f"最近实扣减少 ¥{money(-delta)}，以协议和实际账单为准。")
    counts={month:sum(r['at'][:7]==month for r in rows) for month in (this,previous)}
    if counts[this]>1:warnings.append(f'本月已记录{counts[this]}笔协议扣费，请核对是否正常续费、补扣或重复扣费；暂不判定异常。')
    if rows and rows[0]['amount_fen']!=sub['amount']:warnings.append('当前协议金额与最近实扣不同，请核对下次扣费标准。')
    return {'merchant':m,'history':recent,'history_count':len(rows),'change':change,'warnings':warnings,
            'frequency':{'current_month':this,'current_count':counts[this],'previous_month':previous,'previous_count':counts[previous]},
            'notice':'仅统计已明确绑定本协议的本地流水；本月尚未结束，不能据此推测整月频次。' if rows else '缺少已绑定本协议的历史扣费，无法判断费用变化；不会用同名商户猜测。',
            'control_check':charge_check(bank,sid)}


def owned_query(bank,session,qid,sid,fresh=False):
    q=bank.get_pending(session,qid)
    if q['status']!='executed' or json.loads(q['payload'])['kind']!='subscription_list':raise BankError('请先明确确认订阅查询。')
    if datetime.fromisoformat(q['created'])+timedelta(minutes=30)<=now():raise BankError('订阅查询已过期，请重新查询。')
    visible=bank.public_plan(q)['result'].get('subscriptions',[])
    old=next((s for s in visible if s['id']==sid),None)
    if not old:raise BankError('该协议不属于本次已确认查询范围。')
    if fresh:
        live=bank.db.execute('SELECT * FROM subscriptions WHERE id=?',(sid,)).fetchone()
        if not live or any(live[k]!=old[k] for k in ('name','amount','next_due','status')):raise BankError('协议资料已变化，请重新查询。')
        old_m=(old.get('charge_insights') or {}).get('merchant')
        if old_m!=merchant(bank,sid):raise BankError('商户控制状态或绑定已变化，请重新查询。')
    return old


def payload(bank,session,kind,args):
    sid=args['target'];qid=args['query_plan_id']
    old=owned_query(bank,session,qid,sid,True)
    current=snapshot(bank,sid)
    visible={s['id'] for s in bank.public_plan(bank.get_pending(session,qid))['result'].get('subscriptions',[])}
    if any(s['id'] not in visible for s in current['protocols']):raise BankError('该商户关联本次范围之外的协议，请完整查询订阅后核对影响范围。')
    return {'kind':kind,'amount':args.get('amount',0),'target':sid,'name':old['name'],
            'query_plan_id':qid,'authorization_session':session,'merchant_snapshot':current}


def validate(bank,p):
    if p['kind'] not in KINDS:return None
    try:
        if any(not isinstance(p.get(k),str) or not 0<len(p[k])<=256 for k in ('target','query_plan_id','authorization_session')) or type(p.get('amount')) is not int:raise BankError('操作参数不合法。')
        owned_query(bank,p.get('authorization_session'),p.get('query_plan_id'),p['target'])
        if snapshot(bank,p['target'])!=p.get('merchant_snapshot'):raise BankError('商户或协议状态已变化，请重新查询并确认。')
        m=merchant(bank,p['target']);s=bank.db.execute('SELECT * FROM subscriptions WHERE id=?',(p['target'],)).fetchone()
        if p.get('name')!=s['name']:raise BankError('协议名称与对象不匹配。')
        if p['kind']=='subscription_charge':
            if not 0<p['amount']<=100000000 or p['amount']!=s['amount']:raise BankError('模拟扣款金额须与当前协议一致。')
            check=charge_check(bank,p['target'])
            if not check['would_allow']:raise BankError(check['reason'])
        else:
            if p['amount']!=0:raise BankError('商户控制不接受资金金额。')
            if bool(m['blocked'])==(p['kind']=='merchant_block'):raise BankError('商户已经处于该控制状态，请重新查询。')
    except (BankError,KeyError,TypeError) as e:return str(e) or '商户授权资料无效。'
    return None


def execute(bank,p,pid):
    problem=validate(bank,p)
    if problem:raise BankError(problem)
    m=merchant(bank,p['target']);kind=p['kind']
    result={'receipt':'SIM-'+secrets.token_hex(6).upper(),'at':now().isoformat(),'amount':p['amount'],'name':p['name']}
    if kind=='subscription_charge':
        bank.db.execute('UPDATE account SET balance=balance-? WHERE id=1',(p['amount'],))
        bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',(result['receipt'],result['at'],'expense',p['name'],'订阅',-p['amount'],pid))
        bank.db.execute('INSERT INTO subscription_charge_links VALUES(?,?,?)',(result['receipt'],p['target'],m['id']))
        result['summary']=f'已完成一笔 ¥{money(p["amount"])} 的本地模拟订阅扣款，未向真实商户付款。'
    else:
        blocked=kind=='merchant_block'
        bank.db.execute('UPDATE merchant_controls SET blocked=?,revision=revision+1,updated=? WHERE merchant_id=?',(int(blocked),now().isoformat(),m['id']))
        result['summary']=('已阻止' if blocked else '已解除阻止')+f'「{m["name"]}」的后续本地模拟扣款。订阅协议及历史扣费不变；解除阻止不会恢复已取消协议。未接入真实银行拦截服务。'
    result['merchant_control']={'merchant_id':m['id'],'blocked':kind=='merchant_block' if kind!='subscription_charge' else bool(m['blocked'])}
    result['balance']=bank.account()['balance']
    bank.audit('MERCHANT_CONTROL_EXECUTED' if kind!='subscription_charge' else 'SUBSCRIPTION_CHARGE_EXECUTED',{'plan_id':pid,'merchant_id':m['id'],'kind':kind,'amount_fen':p['amount']})
    return result


def propose(bank,agent,session,body):
    if not isinstance(body,dict) or set(body)!={'query_plan_id','subscription_id','action'} or body.get('action') not in ('block','unblock','charge') or any(not isinstance(v,str) or not 0<len(v)<=100 for v in body.values()):raise BankError('请从已确认的订阅列表选择商户操作。')
    with bank.lock,bank.db:
        old=owned_query(bank,session,body['query_plan_id'],body['subscription_id'],True)
        if bank.db.execute("SELECT 1 FROM plans WHERE session=? AND status='pending'",(session,)).fetchone() or bank.db.execute("SELECT 1 FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed')",(session,)).fetchone():raise BankError('请先处理当前办理事项，原方案已保留。')
        kind={'block':'merchant_block','unblock':'merchant_unblock','charge':'subscription_charge'}[body['action']]
        args={'target':old['id'],'query_plan_id':body['query_plan_id']}
        if kind=='subscription_charge':args['amount']=old['amount']
        if bank.account()['locked']:raise BankError('账户安全锁定，不能创建商户操作。')
        problem=validate(bank,payload(bank,session,kind,args))
        if problem:raise BankError(problem)
        wid='WF-'+secrets.token_hex(5)
        nodes=[{'id':'n1','tool':kind,'args':args,'depends_on':[],'status':'pending','plan_id':None,'result':None}]
        bank.db.execute('INSERT INTO workflows VALUES(?,?,?,?,?,?)',(wid,session,'running',dumps(nodes),now().isoformat(),'confirmed-merchant-selection'))
        return agent._advance(session,wid)


def check(bank,session,body):
    if not isinstance(body,dict) or set(body)!={'query_plan_id','subscription_id'} or any(not isinstance(v,str) or not 0<len(v)<=100 for v in body.values()):raise BankError('请选择已查询的协议。')
    with bank.lock,bank.db:
        owned_query(bank,session,body['query_plan_id'],body['subscription_id'])
        result=charge_check(bank,body['subscription_id'])
        bank.audit('MERCHANT_CONTROL_CHECK',{'session':session,**result})
        return {'message':result['reason']+'。本次仅核对，不扣款。','merchant_check':result}


def entry(agent,session,text):
    if not isinstance(text,str):return None
    clean=re.sub(r'^规则[:：]\s*','',text.strip())
    # Exact read/selection requests only. Never swallow compound writes or negations.
    if re.fullmatch(r'(?:请|帮我)?(?:看看|查看|检查|查询)?(?:订阅涨价|订阅费用变化|商户扣款控制|订阅扣费变化)[。！？?]?',clean) or re.fullmatch(r'(?:请|帮我)?(?:阻止|解除阻止)(?:云盘会员|视频会员|这个商户|商户)(?:的)?(?:后续|继续)?(?:扣款|扣费)[。！？?]?',clean):
        with agent.bank.lock,agent.bank.db:
            existing=agent.bank.db.execute("SELECT * FROM plans WHERE session=? AND status='pending'",(session,)).fetchone()
            if existing:return {'message':'请先处理当前待确认业务，原方案已保留。','plan':agent.bank.public_plan(existing)}
            if agent.bank.db.execute("SELECT 1 FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed')",(session,)).fetchone():raise BankError('请先处理当前办理事项，原进度已保留。')
            result=agent.tool(session,'subscription_list',{})
        result['message']='请先确认查询订阅与已绑定的扣费记录。查询后可选择取消协议或商户扣款控制；任何控制变更仍需单独确认及验证码。'
        return result
    return None

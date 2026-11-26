"""Create a cancellable subscription proposal from an owned, confirmed query."""
import json
import secrets
from datetime import datetime,timedelta
from banking import BankError,dumps,now


def propose_cancel(bank,agent,session,body):
    if not isinstance(body,dict) or set(body)!={'query_plan_id','subscription_id'} or not all(isinstance(v,str) and 0<len(v)<=100 for v in body.values()):
        raise BankError('请从已确认查询的订阅列表中选择一项。')
    with bank.lock,bank.db:
        query=bank.get_pending(session,body['query_plan_id'])
        if query['status']!='executed' or json.loads(query['payload'])['kind']!='subscription_list':
            raise BankError('请先确认查询订阅，再选择要取消的协议。')
        if datetime.fromisoformat(query['created'])+timedelta(minutes=30)<=now():
            raise BankError('订阅查询已过期，请重新查询后选择。')
        # public_plan applies any original savings-analysis scope as well.
        visible=bank.public_plan(query).get('result',{}).get('subscriptions',[])
        selected=next((s for s in visible if s['id']==body['subscription_id']),None)
        if not selected:raise BankError('该订阅不在本次已确认查询的范围内。')
        row=bank.db.execute('SELECT * FROM subscriptions WHERE id=?',(selected['id'],)).fetchone()
        if not row or row['status']!='active':raise BankError('该订阅已取消或不存在，请重新查询最新状态。')
        if any(row[k]!=selected[k] for k in ('name','amount','next_due','status')):
            raise BankError('订阅信息已变化，请重新查询后核对。')
        if bank.account()['locked']:raise BankError('写操作已安全锁定，请申请人工接管。')
        pending=bank.db.execute("SELECT * FROM plans WHERE session=? AND status='pending'",(session,)).fetchone()
        if pending:
            payload=json.loads(pending['payload'])
            if payload['kind']=='subscription_cancel' and payload['target']==selected['id'] and pending['expires']>now().isoformat():
                return {'message':'已打开这项订阅的待确认取消方案，尚未取消。','plan':bank.public_plan(pending)}
            raise BankError('请先处理当前待确认业务，再取消订阅；原方案已保留。')
        if bank.db.execute("SELECT 1 FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed')",(session,)).fetchone():
            raise BankError('请先处理当前办理事项，再取消订阅；原办理进度已保留。')
        nodes=[{'id':'n1','tool':'subscription_cancel','args':{'target':selected['id']},'depends_on':[]}]
        stored=[{**n,'status':'pending','plan_id':None,'result':None} for n in nodes]
        wid='WF-'+secrets.token_hex(5)
        bank.db.execute('INSERT INTO workflows VALUES(?,?,?,?,?,?)',(wid,session,'running',dumps(stored),now().isoformat(),'confirmed-subscription-selection'))
        bank.audit('WORKFLOW_CREATED',{'workflow_id':wid,'source':'confirmed-subscription-selection','query_plan_id':query['id'],'nodes':nodes})
        result=agent._advance(session,wid)
        result['message']='请核对要取消的订阅，点击「确认取消订阅」后才会生效。历史扣费不会退回。'
        return result


def query_result(bank,session,pid,result):
    plan=bank.public_plan(bank.get_pending(session,pid))
    if plan['kind']=='subscription_list' and plan['status']=='executed':
        result['subscription_query']={'plan_id':pid,'subscriptions':plan['result'].get('subscriptions',[]),'scope_note':plan.get('details','')}
    elif plan['kind']=='subscription_cancel' and plan['status']=='executed':
        result['subscription_update']={'id':plan['target'],'status':'cancelled'}
    return result

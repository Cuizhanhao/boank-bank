"""Persistent, session-bound navigation between validated business steps.

Continuing opens exactly one ready step. It never confirms a bank operation.
HTTP chat uses this policy; legacy non-HTTP callers can opt in with guided().
"""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import secrets
from banking import BankError,dumps
from bank_v2 import LABELS

GUIDED=ContextVar('guided_workflow',default=False)
READ_LABELS={'balance':'查询余额','bills':'查询消费账单','products':'查询理财产品','cards':'查询银行卡限额',
             'account_details_entry':'核对卡号与开户行','statement_entry':'选择打印流水信息',
             'assessment_status':'查询风险测评','holdings_query':'查询持仓','transaction_status':'查询转账记录',
             'task_status':'查询办理进度','recipients_query':'查询收款人','cashflow_query':'分析近期收支',
             'goal_context':'查询用款目标','calculate':'计算','portfolio_analysis':'分析持仓','funding_options':'核对用款安排','fund_calendar':'查询资金日历','redemption_tracking':'核对赎回到账'}


@contextmanager
def guided():
    token=GUIDED.set(True)
    try:yield
    finally:GUIDED.reset(token)


def register(bank,session,wid,nodes):
    if GUIDED.get() and len(nodes)>1:
        bank.db.execute('INSERT OR IGNORE INTO workflow_navigation VALUES(?,?,NULL,NULL,NULL)',(wid,session))


def enabled(bank,session,wid):
    return bank.db.execute('SELECT * FROM workflow_navigation WHERE workflow=? AND session=?',(wid,session)).fetchone()


def fingerprint(row):return hashlib.sha256((row['status']+'\n'+row['nodes']).encode()).hexdigest()


def ready_node(nodes):
    done={n['id'] for n in nodes if n['status']=='done'}
    return next((n for n in nodes if n['status']=='pending' and all(d in done for d in n['depends_on'])),None)


def title(bank,node):
    label=READ_LABELS.get(node['tool'],LABELS.get(node['tool'],'办理业务'))
    target=node['args'].get('target')
    if target:
        choices=bank.CONTACTS if node['tool'] in ('transfer','schedule_transfer','birthday_plan') else bank.PRODUCTS if node['tool'] in ('invest','redeem') else []
        item=next((x for x in choices if x['id']==target),None)
        if item:label+=' · '+item['name']
    return label


def public(agent,session,wid):
    bank=agent.bank;policy=enabled(bank,session,wid)
    if not policy:return None
    row=agent._row(session,wid);nodes=json.loads(row['nodes']);next_step=None
    if row['status']=='running':
        ready=ready_node(nodes)
        if ready:
            stamp=fingerprint(row)
            if policy['next_node']!=ready['id'] or policy['fingerprint']!=stamp or not policy['token']:
                token=secrets.token_urlsafe(24)
                bank.db.execute('UPDATE workflow_navigation SET next_node=?,token=?,fingerprint=? WHERE workflow=? AND session=?',(ready['id'],token,stamp,wid,session))
            else:token=policy['token']
            next_step={'id':ready['id'],'name':title(bank,ready),'token':token,'action':'continue'}
    waiting=next((n for n in nodes if n['status']=='waiting'),None)
    return {'id':wid,'kind':'workflow','status':row['status'],'completed':sum(n['status']=='done' for n in nodes),
            'steps':[{'id':n['id'],'name':title(bank,n),'tool':n['tool'],'status':n['status']} for n in nodes],
            'next':next_step,'waiting_plan_id':waiting.get('plan_id') if waiting else None,
            'notice':'下一步只推进当前操作；涉及资金或受控业务时仍须单独核对与验证。'}


def attach(agent,session,result,wid=None):
    with agent.bank.lock,agent.bank.db:
        wid=result.get('workflow_id') or wid
        if not wid and result.get('plan'):
            pid=result['plan']['id']
            for row in agent.bank.db.execute('SELECT w.id,w.nodes FROM workflows w JOIN workflow_navigation n ON n.workflow=w.id WHERE w.session=? AND n.session=? ORDER BY w.created DESC',(session,session)):
                if any(n.get('plan_id')==pid for n in json.loads(row['nodes'])):
                    wid=row['id'];break
        if wid:
            route=public(agent,session,wid)
            if route:
                result['workflow_navigation']=route
                result['execution_trace']=agent.execution_trace(session,{'workflow_id':wid})
    return result


def offer(agent,session,wid,nodes,messages,output):
    agent._save(wid,nodes,'running')
    ready=ready_node(nodes)
    last=next((n for n in reversed(nodes) if n['status']=='done'),None)
    lines=list(messages)
    if not lines and last and isinstance(last.get('result'),dict) and last['result'].get('message'):
        lines.append(last['result']['message'])
    lines.append('下一步：'+title(agent.bank,ready)+'。点击下方按钮继续。')
    result={**output,'workflow_id':wid,'message':'\n'.join(lines)}
    agent.bank.audit('WORKFLOW_NEXT_OFFERED',{'workflow_id':wid,'node':ready['id'],'execution':'awaiting_navigation'})
    return attach(agent,session,result)


def invalidate(bank,session,wid):
    bank.db.execute('UPDATE workflow_navigation SET next_node=NULL,token=NULL,fingerprint=NULL WHERE workflow=? AND session=?',(wid,session))


def proceed(agent,session,body):
    if not isinstance(body,dict) or set(body)!={'id','node_id','token'} or any(not isinstance(v,str) or not 1<=len(v)<=100 for v in body.values()):
        raise BankError('请选择当前办理路径中的下一步。')
    bank=agent.bank
    with bank.lock,bank.db:
        row=agent._row(session,body['id']);policy=enabled(bank,session,row['id'])
        if row['status']!='running' or not policy or not policy['token'] or policy['next_node']!=body['node_id'] or policy['fingerprint']!=fingerprint(row) or not secrets.compare_digest(policy['token'],body['token']):
            raise BankError('办理步骤已变化、暂停或结束，请刷新后使用当前的下一步按钮。')
        nodes=json.loads(row['nodes']);ready=ready_node(nodes)
        if not ready or ready['id']!=body['node_id']:raise BankError('前置步骤尚未完成，不能跳过。')
        if bank.db.execute("SELECT 1 FROM plans WHERE session=? AND status='pending'",(session,)).fetchone():
            raise BankError('请先处理当前待确认业务，下一步尚未执行。')
        invalidate(bank,session,row['id'])
        bank.audit('WORKFLOW_NEXT_SELECTED',{'workflow_id':row['id'],'node':ready['id'],'authorization':'navigation_only'})
        return attach(agent,session,agent._advance(session,row['id'],selected_node=ready['id']))

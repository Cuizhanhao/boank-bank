"""Previewed, explicitly confirmed compensations. Never reverse posted payments."""
import hashlib
import json
import secrets
from banking import BankError, dumps
from planner import READ_TOOLS


def preview(agent,session,wid):
    bank=agent.bank;row=agent._row(session,wid);items=[]
    if row['status']=='handoff':raise BankError('办理已转人工，请由人工核对，不能同时回退。')
    for n in reversed(json.loads(row['nodes'])):
        pid=n.get('plan_id')
        if not pid:continue
        plan=bank.get_pending(session,pid)
        if plan['status']=='pending':
            items.append({'type':'plan','id':pid,'status':'pending','action':'cancel','text':'取消尚未执行的业务，并作废验证码'})
        for job in bank.db.execute('SELECT * FROM jobs WHERE session=? AND source_plan=?',(session,pid)):
            if job['status'] in ('scheduled','blocked'):
                p=json.loads(job['payload'])
                items.append({'type':'job','id':job['id'],'status':job['status'],'action':'cancel','kind':job['kind'],
                    'payload':p,'text':'取消预约转账（未扣款）' if job['kind']=='schedule_transfer' else '取消待结算赎回并恢复相应持仓'})
        if bank.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='birthdays'").fetchone():
            for birthday in bank.db.execute('SELECT * FROM birthdays WHERE session=? AND source_plan=?',(session,pid)):
                if birthday['status'] in ('waiting','reserved','blocked'):
                    items.append({'type':'birthday','id':birthday['id'],'status':birthday['status'],'action':'cancel','text':'取消生日预约并释放尚未消费的预留资金'})
        if plan['status']=='executed' and n['tool'] not in READ_TOOLS:
            items.append({'type':'receipt','id':pid,'status':'executed','action':'keep','text':'保留原执行凭证；已记账交易和其他已生效业务不自动撤销'})
    snapshot={'workflow_id':wid,'status':row['status'],'nodes':row['nodes'],'items':items}
    token=hashlib.sha256(dumps(snapshot).encode()).hexdigest()
    return {'snapshot':snapshot,'token':token}


def rollback(agent,session,wid,confirmed=False,token=None):
    bank=agent.bank
    with bank.lock,bank.db:
        current=preview(agent,session,wid);snapshot=current['snapshot'];items=snapshot['items']
        public=[{k:v for k,v in item.items() if k!='payload'} for item in items]
        if confirmed is not True:
            return {'message':'请核对回退范围。只取消未完成业务及可恢复的预留，不会冲正已记账交易。',
                    'rollback_preview':{'workflow_id':wid,'token':current['token'],'items':public}}
        if not isinstance(token,str) or not secrets.compare_digest(token,current['token']):
            raise BankError('业务状态已变化，请重新查看回退范围并确认。')
        if snapshot['status']=='cancelled' and not any(i['action']=='cancel' for i in items):return {'message':'本次办理已结束，未重复回退。','clear_plan':True}
        for item in items:
            if item['action']!='cancel':continue
            if item['type']=='plan':
                bank.db.execute("UPDATE plans SET status='cancelled',otp_hash=NULL,otp_expires=NULL WHERE id=?",(item['id'],))
            elif item['type']=='job':
                if item['kind']=='redeem':
                    p=item['payload']
                    bank.db.execute('UPDATE holdings SET amount=amount+? WHERE product=?',(p['amount'],p['target']))
                bank.db.execute("UPDATE jobs SET status='cancelled' WHERE id=?",(item['id'],))
            elif item['type']=='birthday':
                bank.db.execute("UPDATE birthdays SET status='cancelled',reason='用户确认办理回退' WHERE id=?",(item['id'],))
            bank.audit('WORKFLOW_COMPENSATED',{'workflow_id':wid,'type':item['type'],'id':item['id'],'action':item['text']})
        nodes=json.loads(snapshot['nodes'])
        for n in nodes:
            if n['status']!='done':n['status']='cancelled'
        agent._save(wid,nodes,'cancelled')
        bank.audit('WORKFLOW_ROLLBACK',{'workflow_id':wid,'confirmed':True,'items':public})
        changes=list(dict.fromkeys(i['text'] for i in public if i['action']=='cancel'))
        message='本次办理已停止。'+('\n已处理：\n'+'\n'.join(changes) if changes else '\n没有可补偿的未完成操作。')
        return {'message':message+'\n已执行凭证和已记账交易保留。',
                'query_topic':'task_status','clear_plan':True,'rollback_result':public}

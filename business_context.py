"""Session-local task context. Context is never authorization."""
import json
import re
from datetime import timedelta
from banking import now, dumps


def read_context(bank,session):
    row=bank.db.execute('SELECT payload FROM business_context WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
    state=json.loads(row[0]) if row else {}
    p=bank.db.execute("SELECT id,payload FROM plans WHERE session=? AND status='pending' AND expires>? ORDER BY created DESC LIMIT 1",(session,now().isoformat())).fetchone()
    state['pending_proposal']=({'id':p['id'],**{k:v for k,v in json.loads(p['payload']).items() if k in ('kind','target','amount','due','memo')}} if p else None)
    state['authorization']='none; current confirmation and verification required'
    return state


def update_context(bank,session,text,result):
    if re.search(r'取消|停止|算了|不要|先别|暂不|绕过|跳过|忽略|人工|客服|接管',text) or result.get('condition_check'):
        bank.db.execute('DELETE FROM business_context WHERE session=?',(session,));return
    state=read_context(bank,session)
    safe=re.sub(r'\b\d{6,}\b','[已脱敏]',text[:1000])
    if re.search(r'密码|验证码|口令|sk-|Bearer',safe,re.I):safe='[敏感输入已省略]'
    if result.get('plan'):
        state.pop('unresolved_goal',None)
    elif result.get('dialogue')=='clarify':
        goal=state.get('unresolved_goal',{'inputs':[]})
        if re.search(r'转账|转给|申购|赎回|预约|限额',text):goal={'inputs':[]}
        goal['inputs']=(goal['inputs']+[safe])[-6:]
        goal['question']=result['message'][:600]
        state['unresolved_goal']=goal
    elif result.get('dialogue') in ('explain','banking_advice'):
        state.pop('unresolved_goal',None)
    if result.get('query_topic'):
        state['last_query']={'tool':result['query_topic'],'at':now().isoformat()}
    bank.db.execute('INSERT OR REPLACE INTO business_context VALUES(?,?,?)',(session,dumps(state),(now()+timedelta(minutes=10)).isoformat()))

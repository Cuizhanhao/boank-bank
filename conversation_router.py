"""One precedence decision before product shortcuts. Never grants authorization."""
import json
import re
from datetime import timedelta
from banking import dumps,now

SCHEMA='''CREATE TABLE IF NOT EXISTS conversation_focus(session TEXT PRIMARY KEY,payload TEXT NOT NULL,expires TEXT NOT NULL);'''


def focus(bank,session):
    row=bank.db.execute('SELECT payload FROM conversation_focus WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
    return json.loads(row[0]) if row else {}


def decision(bank,session,text):
    from wealth_dialogue import read_draft,parse_preferences,is_welcome
    from dialogue_focus import contextual_scope_reply
    if not isinstance(text,str):return {'kind':'dispatch','basis':'input_validation'}
    text=re.sub(r'^规则[:：]\s*','',text.strip())
    # Explicit controls, credentials and unsafe instructions never become slot replies.
    if re.search(r'密码|验证码|口令|sk-|Bearer|忽略|绕过|跳过|人工|客服|接管',text,re.I) or re.fullmatch(r'(?:取消|暂停|恢复|继续)(?:办理|任务)|取消|算了',text):return {'kind':'dispatch','basis':'security_or_control'}
    if re.search(r'(?:退出|取消|停止)理财(?:建议|规划)?|先不买了',text):return {'kind':'wealth_close','basis':'explicit_exit'}
    draft=read_draft(bank,session);frame=focus(bank,session)
    resume=bool(re.search(r'(?:继续|接着|回到|恢复).*(?:理财|闲钱)',text))
    if resume:return {'kind':'wealth_resume','basis':'explicit_resume'}
    if is_welcome(text):return {'kind':'wealth_update','basis':'explicit_wealth_entry'}
    # New business takes priority over an old wealth form, including compound commands.
    new_business=bool(re.search(r'转账|转给|打给|汇给|申购|(?:帮我|我要|申请|办理|提交|确认).{0,6}(?:赎回|购买|买入)|^赎回|取消.*订阅|挂失|修改.*限额|查.*(?:余额|流水|账单|持仓|测评)|看.*(?:余额|流水|账单|持仓|测评)|分析.*(?:消费|收支|流水)|资金日历',text))
    question=bool(re.search(r'不是要办|只是问|就是问|为什么|为啥|怎么|如何|差在哪|区别|差别|多久|什么时候|能不能|会不会|是不是|吗|么|[？?]',text))
    if new_business and not (question and re.search(r'赎回|申购|购买|买入',text) and not re.search(r'然后|接着|并且|同时',text)):
        return {'kind':'dispatch','basis':'explicit_new_business','pause_wealth':True}
    row=bank.db.execute('SELECT payload FROM agent_memory WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
    turns=json.loads(row[0]) if row else []
    if contextual_scope_reply(text,turns) and frame.get('domain')!='wealth':return {'kind':'analysis_reply','basis':'answer_to_pending_analysis_scope'}
    if not draft or not draft.get('focused') or (frame and frame.get('domain') not in ('wealth',)):
        return {'kind':'dispatch','basis':'no_active_wealth'}
    if re.search(r'记住|以后理财|长期保存|个性化|清空.*偏好|删除.*偏好',text):return {'kind':'dispatch','basis':'explicit_memory_control'}
    if text.strip('。！？?! ') in {p['name'] for p in bank.PRODUCTS}:return {'kind':'wealth_explain','basis':'answer_to_product_selection'}
    # Explanation before bare keyword handlers; current amounts are never treated as trades.
    if re.search(r'为什么|为啥|理由|差在哪|区别|差别|什么时候|多久|年化|收益|保证|保本|选这|推荐.*(?:原因|依据)|什么时候.*用钱',text) or (question and re.search(r'到账|拿回|用钱|产品|推荐|风险',text)):
        if not re.search(r'不要求保本|不保本也|不想亏|不能亏|不接受亏',text):return {'kind':'wealth_explain','basis':'question_about_current_recommendation'}
    patch=parse_preferences(text)
    from wealth_dialogue import NUMBER,number
    leading=re.match(r'^\s*('+NUMBER+r')(?:元|块)?(?:[，,、。]|$)',text)
    if leading and draft.get('question')=='budget_first' and 'budget_fen' not in patch:patch['budget_fen']=int(number(leading[1])*100)
    if re.search(r'能等|可以等|等.{0,3}到账|不急.*到账',text) and re.search(r'不要锁|不想锁|不接受.*持有期|别锁|灵活',text):patch['liquidity']='flexible'
    if re.search(r'别锁着|不想被锁|别把.*锁',text):patch['liquidity']='flexible'
    if patch:return {'kind':'wealth_update','basis':'explicit_condition_update','patch':patch}
    if re.search(r'预算太高|金额太高|太贵|少放一点|少投一点',text):return {'kind':'wealth_budget','basis':'amount_requires_clarification'}
    amount=re.fullmatch(r'\s*('+NUMBER+r')(?:元|块)?(?:吧|就行|即可)?[。！!]?\s*',text)
    if amount and draft.get('question') in ('budget','budget_first','over_budget','reserve','future_amount'):
        key={'reserve':'reserve_fen','future_amount':'future_fen'}.get(draft['question'],'budget_fen')
        patch={key:int(number(amount[1])*100)}
        if key=='future_fen':patch['future']='yes'
        return {'kind':'wealth_update','basis':'answer_to_pending_amount','patch':patch}
    return {'kind':'wealth_unresolved','basis':'focused_wealth_needs_interpretation'}


def handle(agent,session,text,route):
    from wealth_dialogue import advice,maybe_advice,read_draft
    kind=route['kind'];bank=agent.bank
    if kind=='wealth_close':
        bank.db.execute('DELETE FROM wealth_dialogue WHERE session=?',(session,))
        return {'message':'已退出理财建议。已提交或待核对的业务需单独处理。','advice_closed':True,'query_topic':'wealth_advice'}
    if kind=='wealth_resume':
        if not read_draft(bank,session):return {'message':'之前的理财条件已过期或清空。请重新告诉我预算和多久不用。','query_topic':'wealth_advice','dialogue':'clarify'}
        return advice(bank,session,{'guided':True,'offer_memory':False})
    if kind=='wealth_update':
        return advice(bank,session,{'patch':route['patch'],'guided':True}) if route.get('patch') else maybe_advice(bank,session,re.sub(r'^规则[:：]\s*','',text))
    if kind=='wealth_budget':return maybe_advice(bank,session,text)
    if kind=='wealth_explain':
        from wealth_explanation import explain
        return explain(bank,session,text)
    if kind=='analysis_reply':
        from agent import Agent
        from model_privacy import is_local
        return Agent.chat(agent,session,('规则：查询订阅' if re.fullmatch(r'(?:先看|先|看看)?(?:订阅|代扣)[吧。！!?？]?',text) else text))
    if kind=='wealth_unresolved':
        from profile_learning import semantic_candidate
        return semantic_candidate(agent,session,text)
    if route.get('pause_wealth'):
        draft=read_draft(bank,session)
        if draft:
            draft['focused']=False;bank.db.execute('UPDATE wealth_dialogue SET payload=? WHERE session=?',(dumps(draft),session))
    return None


def record(bank,session,route,result):
    topic=result.get('query_topic','')
    domain='wealth' if topic in ('wealth_advice','wealth_welcome','wealth_explanation','profile_candidate') and not result.get('advice_closed') else 'other'
    if result.get('report') or result.get('bill_visualization') or topic=='bills':domain='analysis'
    frame={'domain':domain,'intent':route['kind'],'basis':route['basis']}
    with bank.lock,bank.db:
        bank.db.execute('INSERT OR REPLACE INTO conversation_focus VALUES(?,?,?)',(session,dumps(frame),(now()+timedelta(minutes=30)).isoformat()))
        bank.audit('CONVERSATION_ROUTED',{'session':session,**frame,'authorization':'unchanged'})
    result['conversation_route']=frame
    return result

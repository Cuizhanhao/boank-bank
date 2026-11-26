"""Per-session outbound model policy, enforced at the HTTP request boundary."""
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlparse
import hashlib
import json
import re
import secrets
from banking import BankError,now,dumps

CURRENT=ContextVar('bank_model_privacy',default=None)
MODES={'local':'仅本地','summary':'仅汇总','details':'必要明细'}


def policy(bank,session):
    row=bank.db.execute('SELECT mode,revision FROM model_privacy WHERE session=?',(session,)).fetchone()
    return {'mode':row['mode'],'revision':row['revision']} if row else {'mode':'details','revision':0}


def status(bank,session):
    with bank.lock:
        p=policy(bank,session)
        rows=[json.loads(r[0]) for r in bank.db.execute('SELECT payload FROM model_usage WHERE session=? ORDER BY created DESC,id DESC LIMIT 10',(session,))]
    return {'message':'可选择本次会话的数据使用范围。设置对后续模型请求生效，已经发出的数据无法撤回。',
            'query_topic':'model_privacy','model_privacy':{**p,'label':MODES[p['mode']],'usage':rows,
            'notice':'仅本地模式不调用模型。仅汇总模式不发送历史对话正文或工具交易明细，仍发送经基础脱敏的本轮问题和必要汇总。必要明细沿用现有工具事实。基础脱敏不能识别所有主动输入的秘密，不代表模型服务商零留存；请勿输入真实密码、验证码或密钥。'}}


def save(bank,session,body):
    if not isinstance(body,dict) or set(body)!={'mode','confirmed'} or not isinstance(body.get('mode'),str) or body['mode'] not in MODES or body.get('confirmed') is not True:raise BankError('请明确选择并确认本会话数据使用模式。')
    with bank.lock,bank.db:
        p=policy(bank,session);bank.db.execute('INSERT OR REPLACE INTO model_privacy VALUES(?,?,?)',(session,body['mode'],p['revision']+1))
        bank.audit('MODEL_PRIVACY_CHANGED',{'session':session,'mode':body['mode'],'revision':p['revision']+1})
    return status(bank,session)


@contextmanager
def scope(bank,session):
    state={'bank':bank,'session':session,'events':[],'used':None}
    token=CURRENT.set(state)
    try:yield state
    finally:CURRENT.reset(token)


def is_local():
    state=CURRENT.get()
    return bool(state and policy(state['bank'],state['session'])['mode']=='local')


def scrub(text,bank,summary=False):
    text=str(text)
    for c in getattr(bank,'CONTACTS',[]):
        for key in ('name','phone'):
            if c.get(key) and len(c[key])>=2:text=text.replace(c[key],'收款人'+c['id'])
    text=re.sub(r'sk-[A-Za-z0-9_-]{10,}|Bearer\s+[A-Za-z0-9._-]{8,}','[凭据已脱敏]',text,flags=re.I)
    text=re.sub(r'(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)\d{12,}(?!\d)','[长号码已脱敏]',text)
    text=re.sub(r'((?:验证码|支付密码|密码|口令)\s*(?:为|是|[:：])?\s*)[A-Za-z0-9_-]{4,}',r'\1[已脱敏]',text)
    text=re.sub(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}','[邮箱已脱敏]',text)
    if summary:
        public={p['name'] for p in bank.PRODUCTS}
        for row in bank.db.execute('SELECT DISTINCT name FROM ledger WHERE kind=\'expense\''):
            if row[0] and len(row[0])>=2 and row[0] not in public:text=text.replace(row[0],'某商户')
    return text


def summarize(tool,facts):
    # Positive field allowlists prevent future tool fields from silently expanding disclosure.
    allowed={
      'balance':{'available_fen'},'bills':{'start','end','income','expense','categories','monthly','count','comparison','scope'},
      'cashflow_query':{'available_fen','period_start','period_end','expense_fen','expense_count','months_with_records','monthly_reference_fen','assessment_valid','notice'},
      'assessment_status':{'status','valid','risk','level','label','eligible','lowest','expires_at'},
      'products':{'products'},'calculate':{'value'},
      'portfolio_analysis':{'principal_fen','redeemable_now_fen','unavailable_now_fen','risk_distribution','funding','notice'},
      'wealth_review':{'principal_fen','available_fen','principal_change_fen','first_observation','baseline_at','checked_at','warnings','notice'},
      'holdings_query':set(),'goal_context':set(),'cards':set(),
      'funding_options':{'revision','goal','missing','available_fen','gap_fen','reference_gap_fen','first_reserve_breach','options','pending_redemption_count','subscription_authorized','notice'},
      'redemption_tracking':{'counts','total','as_of','notice'},
    }
    out={k:v for k,v in facts.items() if k in allowed.get(tool,set())} if isinstance(facts,dict) else {}
    if tool=='wealth_review' and isinstance(facts,dict):
        goal=facts.get('goal')
        out['goal']={k:goal[k] for k in ('due','required_fen','cash_reference_fen','shortfall_fen','percent') if k in goal} if goal else None
    if tool=='holdings_query' and isinstance(facts,dict):
        hs=facts.get('holdings',[]);out={'position_count':len(hs),'principal_fen':sum(h.get('amount_fen',0) for h in hs)}
    if 'comparison' in out and isinstance(out['comparison'],dict):out['comparison']={k:v for k,v in out['comparison'].items() if k in {'start','end','has_records','income','expense','change','percent','notice'}}
    return out


def inputs(text,context,observations):
    state=CURRENT.get()
    if state is None:return text,context,observations
    bank=state['bank']
    with bank.lock:
        p=policy(bank,state['session']);state['used']=p
        if p['mode']=='local':raise BankError('本会话已选择仅本地模式，已阻止模型网络请求；可使用本地功能或调整数据使用设置。')
        summary=p['mode']=='summary'
        text=scrub(text,bank,summary)
        # Summary mode intentionally omits prior raw conversation and detailed context.
        context=[] if summary else [scrub(v,bank) for v in context or []]
        if observations is not None:
            observations=[{'tool':o['tool'],'facts':summarize(o['tool'],o.get('facts',{})) if summary else o.get('facts',{}),'observed_at':o.get('observed_at')} for o in observations]
            observations=json.loads(scrub(json.dumps(observations,ensure_ascii=False),bank,summary))
        state['fact_fields']={o['tool']:list(o.get('facts',{})) for o in observations or []}
        return text,context,observations


def outbound(messages,planner):
    state=CURRENT.get()
    if state is None:return messages
    bank=state['bank']
    with bank.lock,bank.db:
        latest=policy(bank,state['session'])
        if latest['mode']=='local' or latest!=state['used']:raise BankError('数据使用设置已变化，本次模型请求已停止，请重新发送。')
        result=[{**m,'content':scrub(m['content'],bank)} for m in messages]
        if latest['mode']=='summary':result[0]['content']+=' 当前用户选择仅汇总数据。没有提供商户交易明细或历史对话正文，不得推测具体商户、频次、个人持仓明细或遗漏偏好。缺少明细时说明需用户在隐私设置允许必要明细后重新提问，不要重复索取同一查询以绕过数据限制。'
        raw=json.dumps(result,ensure_ascii=False).encode()
        metadata={'id':secrets.token_hex(12),'at':now().isoformat(),'mode':latest['mode'],'label':MODES[latest['mode']],
                  'provider':planner.provider,'destination':urlparse(planner.endpoint).hostname,'model':planner.model,
                  'included':['本轮问题（基础脱敏）','工具字段定义与业务规则']+(['有限历史上下文'] if len(messages)>2 else [])+(['工具事实'] if state.get('fact_fields') else []),
                  'fact_fields':state.get('fact_fields',{}),
                  'history_included':len(messages)>2,'characters':sum(len(m['content']) for m in result),
                  'messages_sha256':hashlib.sha256(raw).hexdigest(),'status':'已尝试模型请求，网络是否送达以服务响应为准',
                  'notice':'本机仅记录请求元数据及摘要，不在此日志保存请求正文；不涵盖服务商留存或其HTTP认证头。'}
        bank.db.execute('INSERT INTO model_usage VALUES(?,?,?,?)',(metadata['id'],state['session'],dumps(metadata),metadata['at']))
        bank.audit('MODEL_DATA_USAGE',{'session':state['session'],**metadata})
        state['events'].append(metadata)
        return result


def receipt(state):
    p=policy(state['bank'],state['session'])
    return {'mode':p['mode'],'label':MODES[p['mode']],'requests':state['events'],
            'note':'本次未调用模型，数据在本地处理。' if not state['events'] else '以下为本次实际尝试的模型请求元数据；无法据此承诺第三方零留存。'}

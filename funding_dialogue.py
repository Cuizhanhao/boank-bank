"""Goal -> bounded model/tool observations -> explanation -> quoted proposal.

The model chooses read tools and explains facts. Only server-priced, fresh
choices can create an ordinary redeem proposal; it never executes a payment.
"""
import hashlib
import json
import re
import secrets
import time
from datetime import timedelta,date
from banking import BankError,now,dumps,money
from fund_calendar import build,day
from redemption_tracking import preview,records,query as tracking

SCHEMA='''CREATE TABLE IF NOT EXISTS funding_dialogue(
 session TEXT PRIMARY KEY,payload TEXT NOT NULL,expires TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS funding_authorizations(plan TEXT PRIMARY KEY,session TEXT NOT NULL,payload TEXT NOT NULL);'''
PATCH_KEYS={'need_fen','by_date','reserve_fen','protect_term','exclude_products','advance_days','reset','already_planned'}


def validate_patch(body):
    if not isinstance(body,dict) or set(body)-PATCH_KEYS:raise BankError('用款安排参数无效。')
    for key in ('need_fen','reserve_fen'):
        if key in body and (type(body[key]) is not int or not (1 if key=='need_fen' else 0)<=body[key]<=100000000):raise BankError('用款及预留金额须为整数分，最多100万元。')
    if 'by_date' in body:
        if (day(body['by_date'])-now().date()).days>=366:raise BankError('当前只支持未来366天的用款安排。')
    for key in ('protect_term','reset','already_planned'):
        if key in body and type(body[key]) is not bool:raise BankError('请明确是否保留长期持仓或开始新的安排。')
    if 'exclude_products' in body:
        ids=body['exclude_products']
        if not isinstance(ids,list) or len(ids)>7 or any(not isinstance(x,str) or not re.fullmatch(r'p[1-7]',x) for x in ids) or len(set(ids))!=len(ids):raise BankError('请明确要保留的产品。')
    if 'advance_days' in body and (type(body['advance_days']) is not int or not 1<=body['advance_days']<=365 or 'by_date' in body):raise BankError('提前天数须为1至365天，不能同时另设日期。')


def read(bank,session):
    row=bank.db.execute('SELECT payload FROM funding_dialogue WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
    return json.loads(row[0]) if row else None


def store(bank,session,data):
    bank.db.execute('INSERT OR REPLACE INTO funding_dialogue VALUES(?,?,?)',(session,dumps(data),(now()+timedelta(minutes=30)).isoformat()))


def fingerprint(bank,session):
    # No changing clock/context IDs in this hash. Expiry is checked separately.
    account=bank.db.execute('SELECT * FROM account').fetchone()
    source={'account':{k:account[k] for k in ('balance','locked')},'products':bank.PRODUCTS}
    for table in ('holdings','position_unlock','jobs','birthdays','fund_plans','subscriptions'):
        source[table]=[dict(r) for r in bank.db.execute('SELECT * FROM '+table+' ORDER BY 1')]
    source['ledger']=list(bank.db.execute('SELECT COUNT(*),MAX(rowid) FROM ledger').fetchone())
    source['subscription_consent']=[dict(r) for r in bank.db.execute("SELECT id,status,created FROM plans WHERE session=? AND created>? AND payload LIKE '%subscription_list%'",(session,(now()-timedelta(minutes=30)).isoformat()))]
    return hashlib.sha256(dumps(source).encode()).hexdigest()


def evaluate(bank,session,patch=None):
    patch={} if patch is None else patch;validate_patch(patch)
    old=read(bank,session) or {};goal={} if patch.get('reset') else dict(old.get('goal',{}))
    if 'advance_days' in patch:
        if not goal.get('by_date'):raise BankError('请先明确原来的用款日期，才能计算提前天数。')
        goal['by_date']=day((date.fromisoformat(goal['by_date'])-timedelta(days=patch['advance_days'])).isoformat()).isoformat()
    goal.update({k:v for k,v in patch.items() if k not in ('reset','advance_days')})
    if 'already_planned' not in patch and any(goal.get(k)!=old.get('goal',{}).get(k) for k in ('need_fen','by_date')):goal.pop('already_planned',None)
    validate_patch(goal)
    missing=[k for k in ('need_fen','by_date','reserve_fen') if k not in goal]
    complete_need=all(k in goal for k in ('need_fen','by_date'));matches=[]
    if complete_need:
        baseline=build(bank,session,{'days':max(30,(day(goal['by_date'])-now().date()).days+1)})
        matches=[{'id':e['id'],'name':e['name'],'date':e['date'],'amount_fen':e['amount_fen']} for e in baseline['events'] if e['direction']=='expense' and e['counted'] and e['date']==goal['by_date'] and e['amount_fen']==goal['need_fen']]
        if matches and 'already_planned' not in goal or goal.get('already_planned') is True and not matches:missing.append('already_planned')
    calendar=baseline if complete_need and goal.get('already_planned') is True else build(bank,session,{'need_fen':goal['need_fen'],'by_date':goal['by_date']} if complete_need else {})
    holdings=preview(bank,session,{})['redemption_preview']['items'];catalog={p['id']:p for p in bank.PRODUCTS}
    candidates=[];options=[];gap=None;reference_gap=None;breach=None
    if not missing:
        points=[p for p in calendar['points'] if p['date']<=goal['by_date']]
        reserve=goal['reserve_fen'];gap=max(0,reserve-min(p['conservative_fen'] for p in points))
        reference_gap=max(0,reserve-min(p['before_inflow_fen'] for p in points))
        breach=next((p['date'] for p in points if p['conservative_fen']<reserve),None)
        for h in sorted(holdings,key=lambda h:(h.get('estimated_at') or 'z',h['product'])):
            eta=h.get('estimated_at');product=catalog.get(h['product'],{});reasons=[]
            if h['product'] in goal.get('exclude_products',[]) or goal.get('protect_term') and product.get('holding_days',0)>=30:reasons.append('按你的条件保留这笔持仓')
            if not h['can_apply_now']:reasons.append('当前不能申请赎回')
            if not eta or breach and eta[:10]>=breach:reasons.append('预计到账不能保证早于首次用款或预留不足的日期')
            if gap and h['amount_fen']<gap:reasons.append('单笔持仓不足以补足本次缺口')
            candidate={k:h.get(k) for k in ('product','name','amount_fen','estimated_at')};candidate['reasons']=reasons;candidates.append(candidate)
            if gap and not reasons and len(options)<3:
                options.append({'id':'F'+str(len(options)+1),'product':h['product'],'name':h['name'],'amount_fen':gap,'estimated_at':eta,'label':'不依赖预计收入的备选','fee_note':product.get('fee_note','费用待核对')})
    signature=fingerprint(bank,session)
    same=old.get('goal')==goal and old.get('fingerprint')==signature and old.get('quote_expires','')>now().isoformat()
    revision=old['revision'] if same else secrets.token_hex(12)
    quote_expires=old['quote_expires'] if same else (now()+timedelta(minutes=5)).isoformat()
    # A changed/reset goal never silently abandons a pending banking proposal.
    proposal=old.get('proposal')
    if patch.get('reset') and proposal:
        row=bank.db.execute('SELECT status FROM plans WHERE id=? AND session=?',(proposal['id'],session)).fetchone()
        if not row or row['status']!='pending':proposal=None
    proposal_status=None
    if proposal:
        p=bank.db.execute('SELECT status FROM plans WHERE id=? AND session=?',(proposal['id'],session)).fetchone()
        proposal_status=p['status'] if p else None
        if proposal_status in ('pending','executed'):options=[]
    result={'revision':revision,'goal':goal,'missing':missing,'available_fen':calendar['starting_fen'],'gap_fen':gap,'reference_gap_fen':reference_gap,
            'first_reserve_breach':breach,'options':options,'candidates':candidates,'pending_redemption_count':sum(r['state']=='processing' for r in records(bank)),
            'subscription_authorized':calendar['subscription_authorized'],'as_of':now().isoformat(),'quote_expires':quote_expires,'proposal_status':proposal_status,'matching_events':matches,
            'notice':'按已知支出测算；预计收入不当作现金。备选按本地自然日规则计算，不保证真实到账，不计算收益或实际费用。不自动冻结、赎回或转账。'}
    saved={'goal':goal,'revision':revision,'fingerprint':signature,'quote_expires':quote_expires,'advice':result,'proposal':proposal,'active':True}
    store(bank,session,saved)
    bank.audit('FUNDING_OPTIONS_CHECKED',{'session':session,'revision':revision,'missing':missing,'options':len(options),'execution':'read only'})
    return result


def result(data,message=None,source='local-tool'):
    questions={'need_fen':'这笔用款需要多少钱？','by_date':'这笔钱具体哪一天要用？','reserve_fen':'除了这笔用款，你希望另外保留多少生活费或备用金？可以明确填0。','already_planned':'请核对：日历里同日同金额的支出，是否已经包含本次用款？原事项有变化时，请确认是否另加这笔用款，避免重复计算。'}
    if data['missing']:message=questions[data['missing'][0]]
    elif message is None:
        message='按当前已知事项，可以覆盖本次用款和另外保留的备用金，无需为了这笔用款额外赎回。' if data['gap_fen']==0 else '保守口径还需安排 ¥'+money(data['gap_fen'])+'。请核对下面的可选路径。'
        if data['gap_fen'] and not data['options']:message+='当前没有查到一笔既符合保留条件、又能提前覆盖缺口的持仓；可以调整日期或明确修改保留条件。'
    return {'message':message,'query_topic':'funding_options','response_style':'model-concise' if source=='model' else None,'hide_related_questions':True,'funding_advice':data}


def propose(agent,session,body):
    bank=agent.bank
    if not isinstance(body,dict) or set(body)!={'revision','option_id','confirmed'} or body['confirmed'] is not True:raise BankError('请明确选择并核对赎回方案；此操作仅生成待确认卡片。')
    with bank.lock,bank.db:
        old=read(bank,session)
        if not old or old['revision']!=body['revision']:raise BankError('安排已更新或不属于本会话，请使用最新方案。')
        previous=old.get('proposal')
        if previous:
            row=bank.get_pending(session,previous['id']);plan=bank.public_plan(row)
            if row['status']=='pending':return {'message':'这项安排已有待确认方案，请继续核对；没有重复创建。','plan':plan,'workflow_id':previous['workflow_id']}
            if row['status']=='executed':
                jid=(plan.get('result') or {}).get('job_id')
                return tracking(bank,session,{'job_id':jid} if jid else {})
        if old['quote_expires']<=now().isoformat() or old['fingerprint']!=fingerprint(bank,session):
            data=evaluate(bank,session,{})
            return result(data,'资金、持仓或查询有效期已变化，已重新核对。请重新选择；未创建赎回。')
        option=next((o for o in old['advice']['options'] if o['id']==body['option_id']),None)
        if not option or old['advice']['missing']:raise BankError('请选择当前有效且条件完整的赎回方案。')
        fresh=evaluate(bank,session,{})
        match=next((o for o in fresh['options'] if o['id']==option['id'] and o['product']==option['product'] and o['amount_fen']==option['amount_fen']),None)
        if not match or fresh['revision']!=old['revision']:return result(fresh,'用款条件或可赎回状态已变化，请重新核对；没有创建赎回。')
        output=agent.start_workflow(session,[{'id':'n1','tool':'redeem','args':{'target':option['product'],'amount':option['amount_fen']},'depends_on':[]}],'funding-choice')
        if output.get('plan') and output['plan']['kind']=='redeem' and output['plan']['target']==option['product'] and output['plan']['amount']==option['amount_fen'] and not output.get('workflow_focus'):
            saved=read(bank,session);saved['proposal']={'id':output['plan']['id'],'workflow_id':output['workflow_id'],'option_id':option['id']};store(bank,session,saved)
            bank.db.execute('INSERT OR REPLACE INTO funding_authorizations VALUES(?,?,?)',(output['plan']['id'],session,dumps({'goal':saved['goal'],'fingerprint':saved['fingerprint'],'expires':saved['quote_expires']})))
            output['message']='已按你选择的路径生成赎回核对卡；尚未提交赎回。确认与模拟验证码仍需你完成。'
        return output


def guard_confirmation(bank,session,pid):
    row=bank.db.execute('SELECT payload FROM funding_authorizations WHERE plan=? AND session=?',(pid,session)).fetchone()
    if not row:return
    plan=bank.get_pending(session,pid)
    if plan['status']!='pending':return
    binding=json.loads(row[0]);case=read(bank,session)
    if binding['expires']<=now().isoformat() or binding['fingerprint']!=fingerprint(bank,session) or case and case.get('proposal',{} ) and case['proposal']['id']==pid and case['goal']!=binding['goal']:
        raise BankError('用款条件、资金或持仓已变化，原方案不能继续提交。请先取消原方案，再重新核对资金安排。')


def selection(text,case=None):
    if re.search(r'不|别|先看|解释|为什么|能否|可以吗|要不要|取消|如果',text):return False
    if case and len(case.get('advice',{}).get('options',[]))==1 and re.fullmatch(r'(?:请|帮我|好[，,]?)?(?:生成(?:确认卡|方案)?(?:吧)?|按这个办理|就这个方案)[。！!]?',text.strip()):return True
    return bool(re.search(r'选(?:择)?(?:第|方案)?[一二三123]|按(?:第|方案)[一二三123].*(?:办|赎)|赎回(?:缺|差|不够)|就用(?:这|那|第)|生成.*赎回',text))


def interested(text,case):
    if not isinstance(text,str) or text.startswith(('规则：','规则:')) or len(text)>1000:return False
    if re.search(r'取消办理|停止办理|继续办理|查询余额|查询订阅|我要理财|转账|验证码|密码|挂失|打印流水',text):return False
    if case and case.get('active'):
        missing=case.get('advice',{}).get('missing',[])
        if missing and missing[0]=='already_planned' and re.fullmatch(r'(?:是|对|没错|是同一笔|已包含|已经算过|不是|另外一笔|另加一笔|没算进去)[。！!]?',text.strip()):return True
        if missing and missing[0]=='reserve_fen' and re.search(r'不用留|不留|不预留',text):return True
    fresh=bool(re.search(r'房租|学费|付款|用钱|用款|资金|赎回',text) and re.search(r'安排|够不够|钱够|资金够|来得及|赶得上|留.*(?:生活费|备用金)',text))
    if not fresh and re.search(r'消费|账单|订阅|收益|黄金|我要理财|卡号|旅行',text):return False
    follow=bool(case and case.get('active') and re.search(r'哪笔|哪一|第[一二三123]|方案|生成|为什么|解释|赎回|提前|推迟|改到|改成|如果|晚.*天|保留|留.*(?:生活费|备用金)|不动|不碰|长期|到账|到帐|\d|[一二两三四五六七八九十].*(?:元|千|万|天)',text))
    return fresh or follow


def chat(agent,session,text):
    """Model orchestration with a stricter domain allowlist than general chat."""
    from model_privacy import is_local
    if agent.planner.provider=='rules' or is_local():return None
    bank=agent.bank
    with bank.lock,bank.db:
        before=read(bank,session)
        if not interested(text,before):
            if before and before.get('active'):before['active']=False;store(bank,session,before)
            return None
    history=['本轮为用款安排对话。上下文中的候选只是可选路径，不是授权。'+dumps({'goal':(before or {}).get('goal',{}),'previous_options':(before or {}).get('advice',{}).get('options',[]),'allow_proposal':selection(text,before)})]
    observations=[];steps=[];seen=set();started=time.monotonic();latest=None
    try:
        proposal=agent.planner.model_plan(text,history,_funding=True)
        for round_id in range(3):
            if time.monotonic()-started>60:raise BankError('本次安排查询已超时，未创建新业务。')
            nodes=proposal.get('observe') if isinstance(proposal,dict) and 'observe' in proposal else proposal if isinstance(proposal,list) else None
            if nodes is not None:
                if not nodes or len(nodes)>2:raise BankError('用款安排每轮最多查询两个工具。')
                from planner import validate_nodes
                nodes=validate_nodes(nodes)
                if sum(n['tool']=='funding_options' for n in nodes)>1:raise BankError('一轮只核对一组用款条件，未创建新业务。')
                if any(dumps([n['tool'],n['args']]) in seen for n in nodes):
                    if round_id>=2:raise BankError('已停止重复查询，未创建新业务。')
                    proposal=agent.planner.model_plan(text,history+['查询已经完成，不能再次调用工具或再次应用提前天数。只允许nodes为空的dialogue解释已有结果；missing不为空时只追问第一项。'],observations=observations,_funding=True)
                    continue
                if len(nodes)==1 and nodes[0]['tool']=='redeem':
                    if not selection(text,before) or not before:raise BankError('本轮尚未明确选择赎回路径，已阻止模型创建方案。')
                    with bank.lock,bank.db:
                        current=read(bank,session)
                        if not current or current['revision']!=before['revision']:return result(current['advice'] if current else evaluate(bank,session,{}),'安排已变化，请核对最新路径后重新选择；未创建赎回。')
                        option=next((o for o in before['advice']['options'] if nodes[0]['args']=={'target':o['product'],'amount':o['amount_fen']}),None)
                        if not option:raise BankError('模型选择与已展示的赎回路径不一致，未创建方案。')
                    return propose(agent,session,{'revision':before['revision'],'option_id':option['id'],'confirmed':True})
                ordered=[];done=set()
                while len(ordered)<len(nodes):
                    n=next(n for n in nodes if n['id'] not in done and all(d in done for d in n['depends_on']))
                    ordered.append(n);done.add(n['id'])
                for n in ordered:
                    if n['tool'] not in ('funding_options','redemption_tracking'):raise BankError('用款安排只允许核对资金安排和赎回状态；没有创建资金业务。')
                    key=dumps([n['tool'],n['args']])
                    if key in seen or len(steps)>=4:raise BankError('已停止重复查询，未创建新业务。')
                    seen.add(key)
                    with bank.lock,bank.db:
                        if n['tool']=='funding_options':
                            patch=dict(n['args'])
                            # The model cannot silently decide that an existing
                            # same-amount event is a separate additional expense.
                            if 'already_planned' in patch and not (before and 'already_planned' in before.get('advice',{}).get('missing',[]) and re.search(r'是|对|包含|算过|不是|另外|另加|没算|同一笔',text)):patch.pop('already_planned')
                            latest=evaluate(bank,session,patch);facts=latest
                        else:
                            c=read(bank,session);p=(c or {}).get('proposal');jid=None
                            if p:
                                row=bank.get_pending(session,p['id']);jid=json.loads(row['result'] or '{}').get('job_id')
                            latest_tracking=tracking(bank,session,{'job_id':jid} if jid else {});facts=latest_tracking['redemption_tracking']
                    observations.append({'tool':n['tool'],'facts':facts,'observed_at':now().isoformat()});steps.append({'id':'q'+str(len(steps)+1),'tool':n['tool'],'status':'done'})
                proposal=agent.planner.model_plan(text,history,observations=observations,_funding=True)
                continue
            if isinstance(proposal,dict) and 'dialogue' in proposal:
                if not observations:
                    # Query facts before an unsupported clarification rather than
                    # asking users to manually provide data already in the bank.
                    with bank.lock,bank.db:latest=evaluate(bank,session,{})
                    observations=[{'tool':'funding_options','facts':latest,'observed_at':now().isoformat()}];steps.append({'id':'q1','tool':'funding_options','status':'done'})
                    proposal=agent.planner.model_plan(text,history,observations=observations,_funding=True);continue
                from answer_grounding import render
                message,replaced=render(proposal['dialogue']['message'],observations)
                message=re.sub(r'(?<![A-Za-z0-9])F([123])(?![A-Za-z0-9])',r'方案\1',message)
                output=result(latest,message,source='model') if latest else {**latest_tracking,'message':message,'response_style':'model-concise'}
                output['execution_trace']={'planner_source':'model-tool-results','status':'clarify' if latest and latest['missing'] else 'completed','steps':steps,'next_action':'核对用款条件或选择路径；尚未授权赎回'}
                with bank.lock,bank.db:bank.audit('FUNDING_MODEL_EXPLAINED',{'session':session,'reads':len(steps),'money_replaced':replaced,'execution':'none'})
                return output
            raise BankError('模型没有形成有效的用款解释，未创建新业务。')
        raise BankError('本次用款安排达到查询轮数上限，未创建新业务。')
    except BankError as exc:
        with bank.lock,bank.db:bank.audit('FUNDING_MODEL_STOPPED',{'session':session,'reason':str(exc),'execution':'none'})
        raise

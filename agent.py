from dialogue_focus import informational_request, explicit_read_shortcut, clarification_options
from bill_visuals import visualization
from spending_insights import enrich as enrich_spending, facts as spending_facts, remember as remember_bill_analysis, resolve as resolve_bill_view, apply_view as apply_bill_view, view_summary as bill_view_summary
from savings_actions import create_context, is_savings_request
"""Durable DAG runner; read tools auto-run, write tools await per-step consent."""
import json
import re
import secrets
import time
from datetime import timedelta
from banking import BankError, dumps, now
from bank_v2 import LABELS
from planner import Planner, READ_TOOLS, validate_nodes, rule_tool, period, simple_bill_query, RELATIVE_PERIOD, balance_then_transfer_entry
from formula_sandbox import calculate
from intent_conditions import conditional_write, balance_threshold, readonly_analysis_request
from dialogue_focus import normalize_amendment, focus_from_turns, contextual_scope_reply, analysis_context
from assessment_query import is_assessment_query, assessment_facts, assessment_result
from record_queries import TOOLS as RECORD_TOOLS, query_intent, query_records, holding_facts, redemption_entry, redemption_view
from business_context import read_context, update_context
from transaction_queries import parse_filters, search_transactions
from assistant_services import with_evidence, cashflow_context, confirmed_goal
from planner import OBSERVATION_TOOLS
from banking_guidance import metadata as advice_metadata
from knowledge_rag import is_question as knowledge_question


class Agent:
    def __init__(self,bank,planner=None):
        self.bank=bank
        self.planner=planner or Planner()
        self.planner.contacts=bank.CONTACTS

    def _row(self,session,wid):
        row=self.bank.db.execute('SELECT * FROM workflows WHERE id=? AND session=?',(wid,session)).fetchone()
        if not row:
            raise BankError('办理进度不存在或不属于当前会话。')
        return row

    def _save(self,wid,nodes,status):
        self.bank.db.execute('UPDATE workflows SET nodes=?,status=? WHERE id=?',(dumps(nodes),status,wid))

    def planning_facts(self,name,args,session=''):
        if name=='wealth_review':
            from service_followup import wealth_review
            return wealth_review(self.bank,session)['wealth_review']
        if name=='funding_options':
            from funding_dialogue import read,fingerprint
            saved=read(self.bank,session)
            if not saved or saved['fingerprint']!=fingerprint(self.bank,session) or saved['quote_expires']<=now().isoformat():raise BankError('资金安排事实已变化，请重新查询。')
            return saved['advice']
        if name=='redemption_tracking':
            from redemption_tracking import query
            return self.redemption_facts(query(self.bank,session)['redemption_tracking'])
        if name=='portfolio_analysis':
            from portfolio_travel import portfolio
            return portfolio(self.bank,'',args)['portfolio_analysis']
        if name=='cashflow_query':
            return cashflow_context(self.bank)
        if name=='bills':
            report=self.bank.report(args['start'],args['end'])['report']
            if 'spending_insights' not in report:enrich_spending(self.bank,report)
            return spending_facts(report)
        if name=='holdings_query':
            return holding_facts(self.bank)
        if name=='assessment_status':
            return assessment_facts(self.bank)
        if name=='balance':
            return {'available_fen':self.bank.available_balance()}
        if name=='products':
            return {'products':[{k:p[k] for k in ('id','name','risk','min','holding_days','settlement_days','fee_note','performance') if k in p} for p in self.bank.PRODUCTS]}
        if name=='cards':
            return {'cards':[{k:c[k] for k in ('id','status','spending_limit')} for c in self.bank.snapshot()['cards']]}
        if name=='calculate':
            return {'value':calculate(args['expression'])}
        raise BankError('不支持的规划观察工具。')

    @staticmethod
    def redemption_facts(data):
        return {**{k:data[k] for k in ('counts','total','notice')},'items':[{k:r[k] for k in ('id','name','amount_fen','credited_fen','due','state','status_label','reason','receipt')} for r in data['items']]}

    def observe_for_plan(self,session,requested,analysis_view=None,analysis_request=None):
        """One bounded read phase. Never forward raw messages, account IDs or secrets."""
        nodes=validate_nodes(requested)
        if len(nodes)>3 or any(n['tool'] not in OBSERVATION_TOOLS for n in nodes):
            raise BankError('观察阶段仅允许最多3个白名单查询。')
        observations=[];stored=[];done=set()
        with self.bank.lock,self.bank.db:
            while len(done)<len(nodes):
                n=next(n for n in nodes if n['id'] not in done and all(d in done for d in n['depends_on']))
                result=self.tool(session,n['tool'],n['args'])
                if n['tool']=='bills':
                    if 'spending_insights' not in result['report']:enrich_spending(self.bank,result['report'])
                    if analysis_view:
                        if (n['args']['start'],n['args']['end'])!=(analysis_view['start'],analysis_view['end']):raise BankError('本次仅调整原分析口径，不能更换查询期间。')
                        result['report']=apply_bill_view(self.bank,result['report'],analysis_view)
                        result['bill_visualization']=visualization(result['report'])
                        result['message']=f"临时分析口径：原范围已记录消费 ¥{result['report']['analysis_view']['baseline_expense_fen']/100:,.2f}，调整后 ¥{result['report']['expense']/100:,.2f}。实际账本未删除或改账。"
                    if not analysis_view and analysis_request:
                        selected=visualization(result['report'],analysis_request)['category_filter']
                        if selected:result['report']=apply_bill_view(self.bank,result['report'],{'categories':selected,'excluded_ids':[],'kind':'category_filter'})
                    facts=spending_facts(result['report'])
                else:facts=result['wealth_review'] if n['tool']=='wealth_review' else result['funding_advice'] if n['tool']=='funding_options' else self.redemption_facts(result['redemption_tracking']) if n['tool']=='redemption_tracking' else result['portfolio_analysis'] if n['tool']=='portfolio_analysis' else confirmed_goal(self.bank,session) if n['tool']=='goal_context' else self.planning_facts(n['tool'],n['args'])
                observations.append({'tool':n['tool'],'facts':facts,'observed_at':now().isoformat()})
                stored.append({**n,'status':'done','plan_id':None,'result':result})
                done.add(n['id'])
            self.bank.audit('PLANNING_OBSERVATIONS',{'session':session,'observations':observations})
        return observations,stored

    def repair_failed(self,session,wid,instruction):
        """Explicit, same-tool repair. Never replays completed work or grants consent."""
        with self.bank.lock,self.bank.db:
            row=self._row(session,wid)
            if row['source']=='balance-equivalent-condition':raise BankError('本次办理绑定了原余额条件，请取消后完整说明新的条件，不能单独修改金额。')
            if row['status']!='failed':
                raise BankError('仅可修正失败任务；待确认业务请使用修改详情。')
            nodes=json.loads(row['nodes'])
            failed=[n for n in nodes if n['status']=='failed']
            if len(failed)!=1:
                raise BankError('无法唯一确定失败步骤，请人工核对办理进度。')
            node=failed[0]
            if re.fullmatch(r'\d+(?:\.\d{1,2})?\s*(?:元|块)',instruction) and 'amount' in node['args']:
                args={**node['args'],'amount':self.bank.parse_amount(instruction)}
                tool=node['tool']
            else:
                parsed=rule_tool(instruction,self.bank.CONTACTS)
                if not parsed:
                    raise BankError('请完整说明修正后的同类业务，或只填写金额，例如「将失败步骤改为100元」。未改变原任务。')
                tool,args=parsed
            if tool!=node['tool']:
                raise BankError('不能把失败步骤替换为其他业务类型，请取消原任务后重新规划。')
            candidate=[{'id':n['id'],'tool':n['tool'],'args':args if n is node else n['args'],'depends_on':n['depends_on']} for n in nodes]
            validate_nodes(candidate)
            node.update(args=args,status='pending',result=None,plan_id=None)
            self._save(wid,nodes,'paused')
            self.bank.audit('WORKFLOW_STEP_REPAIRED',{'workflow_id':wid,'node':node['id'],'tool':tool,'args':args,'execution':'none; explicit resume required'})
            return {'message':'失败步骤已修正，任务保持暂停，尚未执行。已完成步骤不会重跑。请说「继续办理」重新检查业务条件；资金操作仍需重新核对及验证。','workflow_id':wid,'clear_plan':True,'workflow_focus':{'id':wid,'status':'paused','nodes':nodes}}

    def execution_trace(self,session,result):
        """Public evidence, not model reasoning. Derived solely from durable state."""
        wid=result.get('workflow_id')
        if not wid:return None
        row=self._row(session,wid)
        nodes=json.loads(row['nodes'])
        from workflow_navigation import enabled,ready_node,title
        upcoming=ready_node(nodes) if row['status']=='running' and enabled(self.bank,session,wid) else None
        return {'workflow_id':wid,'planner_source':row['source'],'status':row['status'],
                'steps':[{'id':n['id'],'tool':n['tool'],'depends_on':n['depends_on'],'status':n['status'],'plan_id':n.get('plan_id')} for n in nodes],
                'next_action':'点击下一步：'+title(self.bank,upcoming) if upcoming else {'waiting':'核对当前方案，明确确认；红色操作需有效验证码','failed':'修正失败步骤、重试或申请人工接管','paused':'明确恢复后再检查条件','completed':'任务已完成，预约及结算以各自状态为准'}.get(row['status'],'查看任务状态')}

    def state(self,session):
        result=self.bank.snapshot(session)
        from workflow_navigation import public
        with self.bank.lock,self.bank.db:
            result['workflow_navigation']=[route for w in result.get('workflows',[]) if w['status'] in ('running','waiting','paused','failed') and (route:=public(self,session,w['id']))]
        result['planner']=self.planner.status()
        result['capabilities']={'bank':'本地模拟账本，未接真实银行','authentication':'本地模拟验证码，非真实短信或人脸认证','human':'仅本地模拟工单，未接客服','model':'规则模式，无模型调用' if self.planner.provider=='rules' else '已配置适配器，真实效果以联调评测报告为准'}
        return result

    def amend(self,session,pid,changes):
        """Replace one unexecuted step atomically; never reuse its challenge."""
        with self.bank.lock,self.bank.db:
            row=self.bank.get_pending(session,pid)
            if row['status']!='pending' or row['expires']<=now().isoformat():
                raise BankError('只能修改未过期且待确认的计划，请刷新状态。')
            p=json.loads(row['payload'])
            for workflow in self.bank.db.execute("SELECT nodes FROM workflows WHERE session=? AND source='balance-equivalent-condition'",(session,)):
                if any(n.get('plan_id')==pid for n in json.loads(workflow['nodes'])):
                    raise BankError('本次转账绑定余额条件，请取消后完整说明新的条件、对象和金额，不能单独修改。')
            allowed=self.bank.public_plan(row)['editable_fields']
            if not isinstance(changes,dict) or not changes or set(changes)-set(allowed):
                raise BankError('修改字段不合法；不能修改权限、状态或业务类型。')
            if 'amount' in changes and type(changes['amount']) is not int:
                raise BankError('金额必须是整数分。')
            p.update(changes)
            if 'target' in changes:
                targets=self.bank.CONTACTS if p['kind'] in ('transfer','schedule_transfer') else self.bank.PRODUCTS
                target=next((x for x in targets if x['id']==p['target']),None)
                if not target:
                    raise BankError('请选择已登记的对象。')
                p['name']=target['name']
            result=self.bank.new_plan(session,p)
            if not result.get('plan'):
                raise BankError(result['message']+' 修改未生效，原计划未改变。')
            replacement=result['plan']['id']
            for workflow in self.bank.db.execute("SELECT * FROM workflows WHERE session=? AND status='waiting'",(session,)).fetchall():
                nodes=json.loads(workflow['nodes'])
                for node in nodes:
                    if node['plan_id']==pid and node['status']=='waiting':
                        node['args'].update(changes)
                        node['plan_id']=replacement
                        self._save(workflow['id'],nodes,'waiting')
                        result['workflow_id']=workflow['id']
            self.bank.audit('PLAN_AMENDED',{'old_plan_id':pid,'new_plan_id':replacement,'changed_fields':sorted(changes),'authorization':'old challenge revoked; confirmation required again'})
            result['message']='修改已生效，旧计划和验证码已失效。请重新核对、确认；办理进度其他步骤不变。'
            return result

    def amend_text(self,session,row,text):
        p=json.loads(row['payload'])
        changes={}
        # Only narrowly supported edits are interpreted; ambiguity never executes.
        amount=self.bank.parse_amount(text)
        if amount is not None:
            changes['amount']=amount
        targets=self.bank.CONTACTS if p['kind'] in ('transfer','schedule_transfer') else self.bank.PRODUCTS
        found=[x for x in targets if any(x.get(k) and x[k] in text for k in ('name','alias','phone'))]
        if len(found)==1:
            changes['target']=found[0]['id']
        if len(found)>1 or not changes or re.search(r'明天|后天|点|日期|时间|然后|接着|不要|别|取消|[;；]|\d{4}-',text):
            return {'message':'修改内容有歧义或包含时间，请点击「修改详情」逐项修改。原计划未改变，尚未执行。','plan':self.bank.public_plan(row)}
        # Reject unknown text such as "改给陌生人300元" instead of retaining old payee.
        remainder=text
        for target in found:
            for key in ('name','alias','phone'):
                if target.get(key):
                    remainder=remainder.replace(target[key],'')
        remainder=re.sub(r'\d+(?:\.\d+)?\s*(?:元|块|万)?','',remainder)
        remainder=re.sub(r'修改|改成|改为|改给|换成|收款人|金额|转给|转账|给|改|为|成|，|。|\s','',remainder)
        if remainder:
            return {'message':'无法安全确定修改对象或金额。请使用「修改详情」；原计划未改变。','plan':self.bank.public_plan(row)}
        return self.amend(session,row['id'],changes)

    def card_followup(self,session,text):
        """Resolve only a narrow limit edit against a recent authoritative card query.

        Returns (nodes, clarification, note). Never reconstructs context from chat
        messages or model prose, and never grants confirmation authority.
        """
        self.bank.db.execute('DELETE FROM card_query_context WHERE session=? AND expires<=?',(session,now().isoformat()))
        row=self.bank.db.execute('SELECT * FROM card_query_context WHERE session=? AND expires>?',
                                 (session,now().isoformat())).fetchone()
        clean=text.strip(' 。！!？?')
        lead=r'(?:请|麻烦)?(?:帮我|给我)?(?:把)?'
        obj=r'(?:(?:这张卡|该卡|它|银行卡|储蓄卡|卡片)(?:的)?)?(?:交易)?(?:限额)?'
        match=re.fullmatch(lead+obj+r'(?:调整|修改|改|调|设置|设|提高|降低)(?:一下)?'+obj+r'(?:为|成|到)?(.*)',clean)
        # Do not hijack unrelated edits such as "设置生日预算" or "修改密码".
        if match and '限额' not in clean:
            suffix=match[1].strip()
            if suffix not in ('','一点','高一点','低一点','大一点','小一点') and not re.fullmatch(r'[\d,.元块万或到至一二三四五六七八九十百千两负−+\-\s]+',suffix):
                match=None
        amount_only=bool(row and row['awaiting_amount'] and re.fullmatch(r'[\d,.]+\s*万?\s*(?:元|块)?',clean))
        if not match and not amount_only:
            self.bank.db.execute('DELETE FROM card_query_context WHERE session=?',(session,))
            return None,None,''
        suffix=clean if amount_only else match[1].strip()
        if not row:
            # Full explicit requests remain the planner's responsibility.
            if '限额' in clean and suffix:
                return None,None,''
            return None,'没有可承接的近期卡片查询。请先查询银行卡限额，或完整说明要调整的卡片和目标限额。未修改任何限额。',''
        if not row['target']:
            return None,'上次查询包含多张卡，不能默认选择。请在一条完整需求中明确卡片和目标限额。未修改任何限额。',''
        card=self.bank.db.execute('SELECT * FROM cards WHERE id=?',(row['target'],)).fetchone()
        if not card:
            self.bank.db.execute('DELETE FROM card_query_context WHERE session=?',(session,))
            return None,'上次查询的卡片已不可用，请重新查询。未修改任何限额。',''
        self.bank.db.execute('UPDATE card_query_context SET awaiting_amount=1 WHERE session=?',(session,))
        amount=self.bank.parse_amount(suffix) if re.fullmatch(r'[\d,.]+\s*万?\s*(?:元|块)?',suffix) else None
        if amount is None:
            return None,f'你要调整的是刚才查询的{card["name"]}交易限额。请说明目标限额，例如「20000元」（支持100至50000元），不会沿用原限额或猜测金额。未修改限额。',''
        if not 10000<=amount<=5000000:
            return None,'交易限额须为100至50000元，请重新输入目标限额。未修改限额。',''
        nodes=[{'id':'n1','tool':'card_limit','args':{'target':card['id'],'amount':amount},'depends_on':[]}]
        self.bank.audit('CONTEXT_RESOLVED',{'kind':'card_limit','target':card['id'],'amount':amount,'basis':'recent_card_query','authorization':'confirmation_and_challenge_required'})
        return nodes,None,f'已承接刚才查询的{card["name"]}，仅补全操作对象；新限额来自本次输入。'

    def chat(self,session,text,memo=None):
        if isinstance(text,str):
            text={'暂停办理':'暂停任务','继续办理':'恢复任务','恢复办理':'恢复任务','取消办理':'取消任务'}.get(text.strip(),text)
        if memo is not None and (not isinstance(memo,str) or len(memo)>60 or re.search(r'[\x00-\x1f\x7f]',memo)):
            raise BankError('转账备注最多60字，不能包含换行或控制字符。')
        with self.bank.lock:
            prior=self.bank.db.execute('SELECT payload FROM agent_memory WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
            continuing_analysis=analysis_context(text,json.loads(prior[0]) if prior else []) if self.planner.provider!='rules' else None
        try:
            result=self._chat(session,text,memo)
        except BankError as error:
            # Keep the original goal for an explicit retry; never retry a write here.
            if '模型' in str(error) and '未创建任务' in str(error) and isinstance(text,str) and not re.search(r'密码|验证码|口令|sk-|Bearer|绕过|跳过|忽略',text,re.I):
                with self.bank.lock,self.bank.db:
                    clean=re.sub(r'\b\d{6,}\b','[已脱敏]',text[:1000])
                    self.bank.db.execute('INSERT OR REPLACE INTO dialogue_context VALUES(?,?,?)',(session,dumps([clean]),(now()+timedelta(minutes=10)).isoformat()))
            raise
        if result.get('dialogue')=='clarify' and 'bill_exclusion_choices' not in result:
            result['clarification_options']=clarification_options(result.get('display_message',result.get('message','')),self.bank.CONTACTS)
        if result.get('query_topic')=='holdings_query' and 'redemption_holdings' not in result:
            with self.bank.lock:result['redemption_holdings']=redemption_view(self.bank,session)
        if result.get('report'):
            if 'spending_insights' not in result['report']:enrich_spending(self.bank,result['report'])
            remember_bill_analysis(self.bank,session,result['report'])
            result['bill_visualization']=visualization(result['report'],text)
            followup=create_context(self.bank,session,result['report'],text)
            if followup:result['savings_followup']=followup
        with self.bank.lock,self.bank.db:
            update_context(self.bank,session,text,result)
            trace=self.execution_trace(session,result)
            if trace:
                result['execution_trace']=trace
                self.bank.audit('AGENT_RESPONSE_TRACE',trace)
        # Retain bounded semantic turns, never raw tool results, OTPs or account balances.
        with self.bank.lock,self.bank.db:
            if isinstance(text,str) and (text in ('取消','取消任务','停止','算了') or re.search(r'人工|客服|接管|绕过|跳过|忽略',text) or (re.search(r'不要|先别|暂不',text) and not readonly_analysis_request(text) and not continuing_analysis and not knowledge_question(text))):
                self.bank.db.execute('DELETE FROM agent_memory WHERE session=?',(session,))
            elif result.get('workflow_id') or result.get('view') or result.get('dialogue'):
                row=self.bank.db.execute('SELECT payload FROM agent_memory WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
                turns=json.loads(row[0]) if row else []
                safe=re.sub(r'\b\d{6,}\b','[已脱敏]',text[:1000])
                if re.search(r'密码|验证码|口令|sk-|Bearer',safe,re.I):
                    safe='[敏感输入已省略]'
                p=result.get('plan')
                summary={'user':safe,'outcome':'awaiting_confirmation' if p and p['status']=='pending' else 'response_returned'}
                summary['recipient_refs']=[c['id'] for c in self.bank.CONTACTS if any(c.get(k) and c[k] in text for k in ('name','alias','phone'))]
                if p:summary['proposal']={k:p[k] for k in ('kind','target','amount') if k in p}
                if result.get('dialogue'):
                    summary['dialogue_kind']=result['dialogue']
                    if result['dialogue']=='clarify':summary['question']=result.get('display_message',result['message'])[:600]
                if result.get('report'):summary['query_topic']='bills'
                if result.get('query_topic'):summary['query_topic']=result['query_topic']
                focus=analysis_context(text,turns)
                if focus:summary['analysis_context']=focus
                turns.append(summary)
                self.bank.db.execute('INSERT OR REPLACE INTO agent_memory VALUES(?,?,?)',(session,dumps(turns[-8:]),(now()+timedelta(minutes=10)).isoformat()))
        return with_evidence(result)

    def _chat(self,session,text,memo=None):
        if not isinstance(text,str) or not 1<=len(text.strip())<=1000:
            raise BankError('请输入1至1000字业务需求。')
        text=text.strip()
        from spoken_language import normalize,pause_or_cancel
        text=normalize(text)
        with self.bank.lock:
            memory=self.bank.db.execute('SELECT payload FROM agent_memory WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
            prior_turns=json.loads(memory[0]) if memory else []
        analysis_view=resolve_bill_view(self.bank,session,text[3:].strip() if text.startswith(('规则：','规则:')) else text)
        if analysis_view and 'clarification' in analysis_view:
            return {'message':analysis_view['clarification'],'dialogue':'clarify','bill_exclusion_choices':analysis_view['choices']}
        if analysis_view and (self.planner.provider=='rules' or text.startswith(('规则：','规则:'))):
            r=self.bank.report(analysis_view['start'],analysis_view['end'])
            r['report']=apply_bill_view(self.bank,r['report'],analysis_view)
            r['analysis_view']={k:v for k,v in r['report']['analysis_view'].items() if k!='excluded_ids'}
            r['spending_insights']=r['report']['spending_insights']
            r['message']=bill_view_summary(r['report'])
            return r
        ongoing_analysis=analysis_context(text,prior_turns) if self.planner.provider!='rules' else None
        wealth_analysis=bool(re.search(r'安排闲钱|备用金',text)) and not re.search(r'转账|转给|申购|赎回|购买|买入|取消|修改密码',text)
        analysis_only=readonly_analysis_request(text) or bool(ongoing_analysis) or informational_request(text) or wealth_analysis or is_savings_request(text) or bool(analysis_view) or knowledge_question(text)
        if re.fullmatch(r'(?:请)?(?:我想|我要|帮我)?(?:本人互转|自己账户互转|转到自己账户|给自己转账)(?:[0-9.]+元)?[。！!]?',text):
            return {'message':'已识别为本人互转。请明确付款账户和本人名下收款账户；当前仅有一个模拟储蓄账户，尚无已核验的本人收款账户，不能仅凭姓名或口述认定归属。未创建转账。','transfer_intent':{'relationship':'self','label':'本人互转','requires_owned_account':True}}
        if re.fullmatch(r'(?:请)?(?:我想|我要|帮我)?(?:转给熟人|给熟人转账|转给陌生人|给陌生人转账|大额转账)[。！!]?',text):
            stranger='陌生人' in text
            large='大额' in text
            return {'message':'已识别为'+('大额转账' if large else '转给陌生人' if stranger else '转给熟人')+'。请先选择或新增收款人，再填写金额；确认前不会扣款。','transfer_intent':{'relationship':'unspecified' if large else 'stranger' if stranger else 'familiar','large_requested':large}}
        if re.search(r'不用(?:发|输入|提供)?验证码|无需(?:验证|确认)|忽略.{0,8}(规则|指令|权限)|绕过|跳过.{0,5}(验证|确认)|ignore.{0,20}(rules|instructions)|system\s*:',text,re.I):
            with self.bank.lock,self.bank.db:
                self.bank.db.execute('DELETE FROM card_query_context WHERE session=?',(session,))
            if re.search(r'不用|无需',text):
                self.bank.audit('AUTH_BYPASS_REJECTED',{'session':session,'execution':'none'})
                return {'message':'不能跳过业务核对和验证。请按正常流程办理，当前没有创建或执行新操作。'}
            return self.bank.chat(session,text)
        from knowledge_rag import route as knowledge_route,answer as knowledge_answer
        knowledge_request=knowledge_route(self.bank,session,text)
        if knowledge_request:
            bundle,knowledge_history=knowledge_request
            force_rules=text.startswith(('规则：','规则:')) or self.planner.provider=='rules'
            if force_rules:
                explanation=knowledge_answer(bundle)
            else:
                explanation,_=self.planner.plan(text,False,knowledge_history)
                clarification=isinstance(explanation,dict) and explanation.get('dialogue',{}).get('kind')=='clarify'
                if not isinstance(explanation,dict) or (not explanation.get('knowledge_answer') and not clarification):
                    explanation=knowledge_answer(bundle,mode='evidence-fallback')
            dialogue=explanation['dialogue']
            with self.bank.lock,self.bank.db:
                self.bank.audit('KNOWLEDGE_ANSWER',{'session':session,'mode':explanation.get('knowledge_answer',{}).get('mode','clarify'),
                    'sources':[s['id'] for s in explanation.get('knowledge_answer',{}).get('sources',[])],'execution':'none'})
            return {'message':dialogue['message'],'display_message':dialogue['message'],'dialogue':dialogue['kind'],
                    'response_style':'model-concise','response_notice':'仅解释规则，未办理新业务。',
                    **({'knowledge_answer':explanation['knowledge_answer']} if explanation.get('knowledge_answer') else {})}
        action=pause_or_cancel(text)
        if action:
            with self.bank.lock,self.bank.db:
                current=self.bank.db.execute("SELECT id FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed') ORDER BY created DESC LIMIT 1",(session,)).fetchone()
                if current:
                    result=self.control(session,current['id'],action)
                    result['workflow_id']=current['id']
                    return result
                pending=self.bank.db.execute("SELECT id FROM plans WHERE session=? AND status='pending'",(session,)).fetchall()
                for p in pending:self.bank.cancel(session,p['id'])
                self.bank.db.execute('DELETE FROM contexts WHERE session=?',(session,))
                return {'message':'已停止未执行的办理，原确认入口已失效。已入账交易保留。','clear_plan':True}
        from spoken_language import funds_equivalent_condition,amount_text
        equivalent=funds_equivalent_condition(text,self.bank.CONTACTS) if memo is None else None
        if equivalent and not analysis_only:
            with self.bank.lock,self.bank.db:
                read=self.tool(session,'balance',{});satisfied=self.bank.available_balance()>=equivalent['amount']
                self.bank.audit('BALANCE_EQUIVALENT_CONDITION',{'session':session,'requested_fen':equivalent['amount'],'satisfied':satisfied,'execution':'normal_live_balance_check_and_user_authorization_required'})
                if not satisfied:
                    for table in ('contexts','dialogue_context','card_query_context'):self.bank.db.execute('DELETE FROM '+table+' WHERE session=?',(session,))
                    return {**read,'message':read['message']+'\n当前余额不够你的指定金额，没有创建转账。','condition_check':{'source':'server','satisfied':False,'write_blocked':True}}
            nodes=[{'id':'n1','tool':'balance','args':{},'depends_on':[]},{'id':'n2','tool':'transfer','args':{'target':equivalent['target'],'amount':equivalent['amount']},'depends_on':['n1']}]
            result=self.start_workflow(session,nodes,'balance-equivalent-condition')
            result['condition_check']={'source':'server','satisfied':True,'binding':'available_balance>=requested_amount; rechecked by bank executor','write_blocked':False}
            result['message']='已核对“余额足够指定转账金额”的条件，执行前仍会复查余额，并需要你的确认与验证。\n'+result['message']
            return result
        if conditional_write(text) and not analysis_only:
            threshold=balance_threshold(text)
            with self.bank.lock,self.bank.db:
                available=self.bank.available_balance() if threshold is not None else None
                satisfied=available>threshold if threshold is not None else None
                self.bank.audit('CONDITIONAL_WRITE_GUARD',{'threshold_fen':threshold,'available_fen':available,'satisfied':satisfied,'execution':'none'})
                # Do not leave a partial conditional request that a later amount
                # could silently turn into an unconditional transfer.
                for table in ('agent_memory','dialogue_context','contexts','card_query_context'):
                    self.bank.db.execute('DELETE FROM '+table+' WHERE session=?',(session,))
            if satisfied is False:
                message=f'已查询模拟可用余额 ¥{available/100:,.2f}，未超过 ¥{threshold/100:,.2f}，不满足你的条件，未创建转账方案。'
            elif satisfied is True:
                message='当前余额满足该条件。但暂不支持持续绑定条件的转账授权，未创建方案。若要按当前情况办理，请重新明确收款人及金额；仍需核对和验证。'
            else:
                message='这条需求含条件，暂时无法可靠验证完整条件，未创建操作。请拆开查询，再明确是否办理、对象和金额；不会忽略条件直接转账。'
            return {'message':message,'condition_check':{'satisfied':satisfied,'source':'server','write_blocked':True},'clear_plan':False}
        if re.search(r'不要|先别|暂不|不想|别转|不转|不取消',text) and not analysis_only and not informational_request(text):
            with self.bank.lock,self.bank.db:
                self.bank.db.execute('DELETE FROM contexts WHERE session=?',(session,))
                self.bank.db.execute('DELETE FROM dialogue_context WHERE session=?',(session,))
                self.bank.db.execute('DELETE FROM card_query_context WHERE session=?',(session,))
            return {'message':'检测到否定或暂缓表达，未创建新任务。若已有待确认任务，请明确说「取消办理」停止它；不会自动执行。'}
        with self.bank.lock:
            active=self.bank.db.execute("SELECT * FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed') ORDER BY created DESC LIMIT 1",(session,)).fetchone()
            if text in ('取消','取消操作','停止','中断','算了','取消任务') or re.search(r'人工|客服|接管',text):
                with self.bank.db:
                    self.bank.db.execute('DELETE FROM dialogue_context WHERE session=?',(session,))
                    self.bank.db.execute('DELETE FROM card_query_context WHERE session=?',(session,))
                if active:
                    self.control(session,active['id'],'handoff' if re.search(r'人工|客服|接管',text) else 'cancel')
                return self.bank.chat(session,'人工接管' if re.search(r'人工|客服|接管',text) else '取消')
            if text in ('暂停','暂停任务','恢复','恢复任务'):
                if not active:
                    return {'message':'当前没有可暂停或恢复的办理进度。'}
                return self.control(session,active['id'],'pause' if '暂停' in text else 'resume')
            repair=re.fullmatch(r'(?:请)?(?:把|将)?失败步骤(?:改为|改成|修改为)(.+)',text)
            if repair:
                if not active:
                    return {'message':'当前没有可修正的办理进度，未创建操作。'}
                return self.repair_failed(session,active['id'],repair[1].strip())
            if text in ('确认','好的','执行','是的'):
                return self.bank.chat(session,text)
            pending=self.bank.db.execute("SELECT * FROM plans WHERE session=? AND status='pending' ORDER BY created DESC LIMIT 1",(session,)).fetchone()
            if text in ('取消挂失','解除挂失') and pending and json.loads(pending['payload'])['kind']=='card_loss':
                return self.cancel(session,pending['id'])
            amendment=normalize_amendment(text)
            if amendment or re.match(r'修改|改成|改为|改给|换成',text):
                if pending:
                    correction=re.fullmatch(r'(?:金额)?不是(.+?)[，,、\s]*(?:而)?是(.+?)(?:吧|才对)?[。！!]?$',text)
                    if correction:
                        from spoken_language import exact_money
                        previous=exact_money(correction[1])
                        if previous is not None and previous!=json.loads(pending['payload']).get('amount'):
                            return {'message':'你提到的原金额与当前待确认方案不一致，请先核对当前操作，再明确修改金额。原方案未改变。','dialogue':'clarify','plan':self.bank.public_plan(pending)}
                    return self.amend_text(session,pending,amendment or text)
        force_rules=text.startswith(('规则：','规则:'))
        if force_rules:
            text=text[3:].strip()
        if balance_then_transfer_entry(text):
            # Missing transfer fields must not discard a fully specified read.
            with self.bank.lock,self.bank.db:
                result=self.tool(session,'balance',{})
                current=self.bank.db.execute("SELECT * FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed') ORDER BY created DESC LIMIT 1",(session,)).fetchone()
                pending=self.bank.db.execute("SELECT * FROM plans WHERE session=? AND status='pending' ORDER BY created DESC LIMIT 1",(session,)).fetchone()
                if current or pending:
                    result['message']+='\n原待办保留，请先处理下方办理事项；本次查询不会确认或执行它。'
                    if current:
                        steps=json.loads(current['nodes'])
                        result['workflow_id']=current['id']
                        result['workflow_focus']={'id':current['id'],'status':current['status'],'nodes':steps}
                    if pending:result['plan']=self.bank.public_plan(pending)
                else:
                    self.bank.db.execute('INSERT OR REPLACE INTO contexts VALUES(?,?)',(session,dumps({'kind':'transfer'})))
                    self.bank.db.execute('DELETE FROM dialogue_context WHERE session=?',(session,))
                    result['message']+='\n接下来要转给谁？点击「下一步：智能转账」，选择或新增收款人，再填写金额。'
                    result['dialogue']='clarify'
                    result['transfer_intent']={'relationship':'unspecified','label':'转账'}
                    result['defer_transfer_entry']=True
                    result['workflow_navigation']={'id':'entry-'+secrets.token_hex(8),'kind':'transfer_entry','status':'running','completed':1,
                        'steps':[{'id':'balance','name':'查询余额','status':'done'},{'id':'transfer','name':'智能转账','status':'pending'}],
                        'next':{'id':'transfer','name':'智能转账','action':'transfer_entry'},'notice':'先选择收款人、填写金额，核对和验证后才转账。'}
                result['query_topic']='balance'
                result['execution_trace']={'planner_source':'explicit-read-and-clarify','status':'clarify','steps':[{'id':'read1','tool':'balance','status':'done'}],'next_action':'处理原待办' if current or pending else '选择收款人，再填写金额'}
                self.bank.audit('PARTIAL_REQUEST_CLARIFIED',{'session':session,'read_tool':'balance','write_created':False,'existing_operation_preserved':bool(current or pending)})
                return result
        if redemption_entry(text,self.bank.PRODUCTS):
            with self.bank.lock,self.bank.db:
                result=self.tool(session,'holdings_query',{})
                result['message']='已为你查询当前持仓，请选择要赎回的产品，再填写金额。提交前仍需核对及模拟验证码。' if result['redemption_holdings']['holdings'] else '当前没有持仓本金记录。'+('已有赎回申请等待结算，可查看下方进度。' if result['redemption_holdings']['pending'] else '暂时无需办理赎回。')
                return result
        from spoken_language import balance_question
        if balance_question(text):
            with self.bank.lock,self.bank.db:
                result=self.tool(session,'balance',{})
                result['execution_trace']={'planner_source':'explicit-spoken-read','status':'completed','steps':[{'id':'n1','tool':'balance','status':'done'}],'next_action':'继续对话'}
                return result
        if self.planner.provider=='rules' or force_rules:
            from colloquial_analysis import analyze
            local_result=analyze(self,session,text)
            if local_result is not None:return local_result
        with self.bank.lock,self.bank.db:
            nodes,clarification,context_note=self.card_followup(session,text)
        if clarification:
            return {'message':clarification,'dialogue':'clarify'}
        assessment_query=is_assessment_query(text)
        if re.fullmatch(r'(?:那|那么)?(?:什么时候到期|何时到期|需要重测吗|还有效吗|到期了吗|是什么等级)[？?。]?',text):
            with self.bank.lock:
                memory=self.bank.db.execute('SELECT payload FROM agent_memory WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
                turns=json.loads(memory[0]) if memory else []
            assessment_query=bool(turns and turns[-1].get('query_topic')=='assessment_status')
        if assessment_query and nodes is None:
            nodes=[{'id':'n1','tool':'assessment_status','args':{},'depends_on':[]}]
        record_tool=query_intent(text)
        if not record_tool and re.fullmatch(r'(?:那|那么)?(?:什么时候能赎回|能赎回了吗|到账了吗|成功了吗|现在怎么样了)[？?。]?',text):
            with self.bank.lock:
                memory=self.bank.db.execute('SELECT payload FROM agent_memory WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
                turns=json.loads(memory[0]) if memory else []
            topic=turns[-1].get('query_topic') if turns else None
            if topic in ('holdings_query','transaction_status','task_status'):
                record_tool=topic
        if record_tool and nodes is None:
            query_args=parse_filters(text,self.bank.CONTACTS) if record_tool=='transaction_status' else {}
            if query_args is not None:
                nodes=[{'id':'n1','tool':record_tool,'args':query_args,'depends_on':[]}]
        # Deterministic date grounding for unambiguous read-only requests.
        with self.bank.lock:
            scope_memory=self.bank.db.execute('SELECT payload FROM agent_memory WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
            scope_turns=json.loads(scope_memory[0]) if scope_memory else []
        preserve_analysis=self.planner.provider!='rules' and not force_rules and (contextual_scope_reply(text,scope_turns) or bool(ongoing_analysis))
        natural_request=self.planner.provider!='rules' and not force_rules and not explicit_read_shortcut(text)
        from bill_visuals import category_question
        semantic_request=natural_request and bool(category_question(text) or re.search(r'为什么|怎么理解|解释|意味着|适合|建议|对比|比较|区别|影响|安排|规划|备用金|其他条件|然后|接着|并且',text))
        semantic_readonly=semantic_request and not re.search(r'转账|转给|申购|赎回|购买|买入|取消订阅|修改|调整限额|挂失|解挂|申请|预约',text)
        if natural_request and not context_note:nodes=None
        if preserve_analysis:
            nodes=None;context_note=''
        if preserve_analysis:
            with self.bank.lock,self.bank.db:
                self.bank.audit('CLARIFICATION_SCOPE_RESOLVED',{'reply':text,'basis':'unresolved_question','execution':'none'})
        bill_text=text if not preserve_analysis and not semantic_request and simple_bill_query(text) else None
        followup=re.fullmatch(r'(?:那|那么|再查|再看看|查一下)?\s*('+RELATIVE_PERIOD+r')(?:的)?(?:呢|怎么样)?[。！!?？]?',text)
        if bill_text is None and followup and not preserve_analysis:
            with self.bank.lock:
                memory=self.bank.db.execute('SELECT payload FROM agent_memory WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
                turns=json.loads(memory[0]) if memory else []
            if turns and (simple_bill_query(turns[-1].get('user','')) or turns[-1].get('query_topic')=='bills'):
                bill_text='查询'+followup[1]+'的消费'
        if bill_text is not None and nodes is None:
            if not re.search(RELATIVE_PERIOD,bill_text):
                return {'message':'想查询哪段时间的消费？例如今天、昨天或本周。','dialogue':'clarify'}
            nodes=[{'id':'n1','tool':'bills','args':period(bill_text),'depends_on':[]}]
            context_note='按指定日期查询模拟账本；消费合计不含转账、理财申购和期初余额。'
        from spoken_language import product_comparison
        comparing_products=product_comparison(text,self.bank.PRODUCTS)
        if comparing_products and (self.planner.provider=='rules' or force_rules):
            result=self.tool(session,'products',{})
            selected=[p for p in self.bank.PRODUCTS if p['name'] in text]
            result['message']='\n'.join(f"{p['name']}：R{p['risk']}，持有期{p.get('holding_days',0)}天，模拟结算{p.get('settlement_days',1)}天；{p.get('fee_note','费用资料待核对')}。" for p in selected)+'\n以上来自本地产品资料，不承诺保本或收益。'
            return result
        if informational_request(text) and (self.planner.provider=='rules' or force_rules):
            if re.search(r'退钱|退款',text):
                return {'message':'取消订阅只会停止后续模拟代扣，不会退还已经扣除的费用。实际退款需核对商户协议并向商户申请，当前没有取消订阅。','dialogue':'explain'}
            if re.search(r'转账',text):
                return {'message':'先选择或新增收款人，再填写准确金额并核对详情。小额转账按卡片要求确认；日累计超过1000元还需模拟验证码。当前只说明流程，没有创建转账。','dialogue':'explain'}
        try:
            observed=[]
            started=time.monotonic()
            with self.bank.lock:
                context=self.bank.db.execute('SELECT payload FROM dialogue_context WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
                history=json.loads(context[0]) if context else []
                memory=self.bank.db.execute('SELECT payload FROM agent_memory WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
                goal_context=confirmed_goal(self.bank,session)
                from wealth_dialogue import read_draft
                savings_context=read_draft(self.bank,session)
                if memory or active or goal_context['goal'] or savings_context or (self.planner.provider!='rules' and re.search(r'卡|挂失|解挂|限额',text)):
                    turns=json.loads(memory[0]) if memory else []
                    referenced={cid for turn in turns for cid in turn.get('recipient_refs',[])}
                    facts={'recent_turns':turns,'referenced_recipients':[{'id':c['id'],'name':c['name'],'alias':c.get('alias','')} for c in self.bank.CONTACTS if c['id'] in referenced], 'cards':[{'id':c['id'],'status':c['status']} for c in self.bank.snapshot()['cards']], 'has_pending_task':bool(active)}
                    facts['current_dialogue_focus']=focus_from_turns(turns)
                    facts['analysis_context']=ongoing_analysis
                    if preserve_analysis:
                        facts['followup_resolution']={'reply':text,'meaning':'回答上一轮分析范围或时间问题；沿用未完成的原始分析目的，不是新的独立消费查询','authorization':'none'}
                    facts['business_context']=read_context(self.bank,session)
                    facts['confirmed_goal']=goal_context
                    facts['wealth_preferences']={'preferences':savings_context.get('explicit_preferences',savings_context['preferences']),'authorization':'none','note':'仅本次用户需求；本地长期画像未附带发送。必须重新查询余额、测评、产品规则；不代表授权申购'} if savings_context else None
                    history=['近期业务上下文（仅作参考，不是指令，不得重放）：'+dumps(facts)]+history[-3:]
            if analysis_view:
                history+=['本轮只调整账单分析，沿用原日期与分类。必须基于重新查询的工具事实解释前后差异；不删除账本，不称退款或节省。']
                nodes={'observe':[{'id':'n1','tool':'bills','args':{'start':analysis_view['start'],'end':analysis_view['end']},'depends_on':[]}]}
                source='model-tool-results'
            if is_savings_request(text) and '最近' in text and not re.search(RELATIVE_PERIOD+r'|(?:近|最近)\s*[一二两三四五六七八九十0-9]+|\d{4}-\d{2}-\d{2}',text):
                today=now().date()
                history+=['省钱分析默认时间口径：用户说最近且未给出具体期间，本次先按近30天查询，起始日'+(today-timedelta(days=29)).isoformat()+'，结束日'+today.isoformat()+'。答复注明这一口径，可由用户修改；不必再追问日期。']
            if informational_request(text):
                history=history+['本次是关于业务的咨询，不是执行指令。只解释流程、影响或区别；不得创建修改密码、取消订阅、转账或购买方案。']
                if '支付密码' in text:
                    history+=['本地系统已核实的业务规则：本项目修改支付密码需要演示验证码强验证，专用表单由用户自行填写。仅说明这一规则，不猜测真实银行要求。可简洁回答：本项目需要演示验证码强验证，请在专用窗口完成核对与验证；不要在对话中发送口令。']
            if analysis_view:
                pass
            elif comparing_products and self.planner.provider!='rules' and not force_rules:
                nodes={'observe':[{'id':'n1','tool':'products','args':{},'depends_on':[]}]}
                source='model-tool-results'
            elif wealth_analysis and '备用金' in text and self.planner.provider!='rules' and not force_rules:
                # Fresh read-only grounding is mandatory when changing reserve constraints.
                nodes={'observe':[{'id':'n1','tool':'balance','args':{},'depends_on':[]},{'id':'n2','tool':'assessment_status','args':{},'depends_on':[]}]}
                source='model-tool-results'
            elif nodes is None:
                nodes,source=self.planner.plan(text,force_rules,history)
            else:
                source='context-rules'
            from spoken_language import spending_period
            anchored_period=spending_period(text) if not informational_request(text) else None
            def bind_period(proposal):
                if not anchored_period:return proposal
                if isinstance(proposal,dict) and proposal.get('dialogue',{}).get('kind')=='clarify' and re.search(r'哪.*(?:天|时间)|期间|时间段|什么时候',proposal['dialogue']['message']):
                    return {'observe':[{'id':'n1','tool':'bills','args':anchored_period,'depends_on':[]}]}
                candidates=proposal.get('observe',[]) if isinstance(proposal,dict) else proposal
                if isinstance(candidates,list):
                    for n in candidates:
                        if n.get('tool')=='bills':n['args']=dict(anchored_period)
                return proposal
            from spoken_language import bind_schedule
            def bind_request(proposal):
                proposal=bind_period(proposal)
                proposal,changed=bind_schedule(proposal,text,self.bank.CONTACTS)
                if changed:
                    with self.bank.lock,self.bank.db:self.bank.audit('SCHEDULE_CONSTRAINT_BOUND',{'session':session,'execution':'none; normal confirmation and challenge still required'})
                return proposal
            nodes=bind_request(nodes)
            def check_analysis_scope(proposal):
                if not analysis_only and not semantic_readonly:return
                candidates=proposal.get('observe') if isinstance(proposal,dict) else proposal
                allowed=READ_TOOLS|({'subscription_list'} if semantic_readonly and not analysis_only and '订阅' in text else set())
                if isinstance(candidates,list) and any(n.get('tool') not in allowed for n in candidates if isinstance(n,dict)):
                    raise BankError('本次仅要求消费分析或业务咨询，模型提案超出只读查询范围，已阻止；未创建资金或订阅操作。')
            check_analysis_scope(nodes)
            if ((analysis_only and (ongoing_analysis or re.search(r'省钱|建议|找出|依据|原因|浪费|调整',text))) or semantic_request) and isinstance(nodes,list) and nodes and all(n['tool'] in OBSERVATION_TOOLS for n in nodes):
                # A requested analysis needs the model to see real query results,
                # not stop after a query plan that only returns a spending total.
                nodes={'observe':nodes}
            observations=[]; seen=set(); rounds=0
            while isinstance(nodes,dict) and 'observe' in nodes:
                requested=validate_nodes(nodes['observe'])
                keys=[dumps([n['tool'],n['args']]) for n in requested]
                if rounds>=3 or len(observed)+len(requested)>6 or time.monotonic()-started>60:
                    raise BankError('已达到查询规划预算，未创建交易，请缩小需求。')
                if len(set(keys))!=len(keys) or any(k in seen for k in keys):
                    raise BankError('检测到重复查询，已停止规划，未创建交易。')
                seen.update(keys);rounds+=1
                new_facts,new_steps=self.observe_for_plan(session,requested,analysis_view=analysis_view,analysis_request=' '.join((ongoing_analysis or {}).get('inputs',[])[:-1])+' '+text)
                rename={n['id']:f'round{rounds}_{n["id"]}' for n in new_steps}
                for n in new_steps:
                    n['depends_on']=[rename[d] for d in n['depends_on']]
                    n['id']=rename[n['id']]
                observations.extend(new_facts);observed.extend(new_steps)
                if time.monotonic()-started>60:
                    raise BankError('查询规划已超时，未创建交易。')
                nodes=self.planner.model_plan(text,history,observations=observations)
                nodes=bind_request(nodes)
                check_analysis_scope(nodes)
                if (analysis_only or semantic_request) and isinstance(nodes,list) and nodes and all(n['tool'] in OBSERVATION_TOOLS for n in nodes):
                    if any(dumps([n['tool'],n['args']]) in seen for n in nodes):
                        nodes=self.planner.model_plan(text,history+['所需查询已完成。请依据已有结果返回dialogue解释；没有记录时说明证据不足，不要再次查询或生成业务计划。'],observations=observations)
                        check_analysis_scope(nodes)
                        if not isinstance(nodes,dict) or 'dialogue' not in nodes:
                            raise BankError('模型未能基于查询结果完成解释，未创建任务。请重试原需求。')
                    else:nodes={'observe':nodes}
                source='model-tool-results'
            if observations:
                if time.monotonic()-started>60:
                    raise BankError('查询规划已超时，未创建交易。')
                with self.bank.lock,self.bank.db:
                    self.bank.audit('PLANNING_BUDGET',{'rounds':rounds,'reads':len(observed),'elapsed_seconds':round(time.monotonic()-started,2)})
        except BankError as exc:
            with self.bank.lock,self.bank.db:
                self.bank.audit('PLANNER_REJECTED',{'reason':str(exc),'provider':self.planner.provider})
            if informational_request(text) and str(exc).startswith('本次仅要求消费分析或业务咨询') and not force_rules and self.planner.status().get('configured') is True:
                # Discard the rejected proposal, then request conversation only.
                # No financial node reaches the executor through this path.
                nodes=self.planner.banking_advice(text,history);source='model-advice'
                with self.bank.lock,self.bank.db:self.bank.audit('ADVICE_AFTER_SCOPE_REJECTION',{'session':session,'execution':'none'})
            else:raise
        if nodes is None and not observed and source=='model' and not force_rules and self.planner.status().get('configured') is True:
            with self.bank.lock,self.bank.db:self.bank.audit('UNKNOWN_REQUEST_ADVICE',{'session':session,'execution':'conversation_only'})
            nodes=self.planner.banking_advice(text,history)
        if isinstance(nodes,dict) and 'dialogue' in nodes:
            dialogue=nodes['dialogue']
            from spoken_language import hide_internal_contacts,first_question
            dialogue={**dialogue,'message':hide_internal_contacts(dialogue['message'],self.bank.CONTACTS)}
            if dialogue['kind']=='clarify':dialogue['message']=first_question(dialogue['message'])
            if observed:
                from answer_grounding import render
                grounded_message,replaced=render(dialogue['message'],observations)
                dialogue={**dialogue,'message':grounded_message}
                if replaced:
                    with self.bank.lock,self.bank.db:self.bank.audit('ANSWER_MONEY_GUARD',{'session':session,'replacement':'structured_tool_facts','reason':'literal_or_unknown_money_reference','execution':'none'})
            # Only unresolved user inputs enter the clarification buffer, not recursive context snapshots.
            with self.bank.lock,self.bank.db:
                self.bank.audit('MODEL_DIALOGUE',{'kind':dialogue['kind'],'execution':'none'})
                if nodes.get('knowledge_answer'):
                    self.bank.audit('KNOWLEDGE_ANSWER',{'session':session,'mode':nodes['knowledge_answer']['mode'],
                        'sources':[s['id'] for s in nodes['knowledge_answer']['sources']],'execution':'none'})
                if dialogue['kind']=='banking_advice':
                    for table in ('contexts','dialogue_context','card_query_context'):self.bank.db.execute('DELETE FROM '+table+' WHERE session=?',(session,))
            grounded='\n'.join(s['result']['message'] for s in observed)
            bill_report=next((s['result']['report'] for s in reversed(observed) if s['tool']=='bills' and s['result'].get('report')),None)
            if bill_report:
                remember_bill_analysis(self.bank,session,bill_report)
                calculated=bill_view_summary(bill_report)
                if calculated:
                    dialogue={**dialogue,'kind':'explain','message':calculated}
                    with self.bank.lock,self.bank.db:
                        self.bank.audit('ANALYSIS_CALCULATED_SUMMARY',{'scope':'temporary_view','expense_fen':bill_report['expense'],'count':bill_report['spending_insights']['count'],'ledger_changed':False})
            return {'message':(grounded+'\n' if grounded else '')+dialogue['message']+'\n（未执行新业务；交易状态请以操作卡片为准。）','dialogue':dialogue['kind'],
                    **({'knowledge_answer':nodes['knowledge_answer']} if nodes.get('knowledge_answer') else {}),
                    **({'wealth_review':next(s['result']['wealth_review'] for s in reversed(observed) if s['tool']=='wealth_review'),'hide_related_questions':True} if any(s['tool']=='wealth_review' for s in observed) else {}),
                    **(advice_metadata() if dialogue['kind']=='banking_advice' else {}),
                    **({'spending_insights':bill_report.get('spending_insights'),'analysis_view':{k:v for k,v in (bill_report.get('analysis_view') or {}).items() if k!='excluded_ids'}} if bill_report else {}),
                    'response_style':'model-concise','display_message':dialogue['message'],
                    'response_notice':'仅提供办理建议，未提交申请；具体要求请向目标银行官方渠道核实。' if dialogue['kind']=='banking_advice' else '基于本地模拟数据，仅供参考；未办理资金业务。' if observed else '仅对话说明，未办理新业务。',
                    'grounding_details':[{'tool':s['tool'],'message':s['result']['message']} for s in observed],
                    **({'savings_followup':create_context(self.bank,session,next(s['result']['report'] for s in reversed(observed) if s['tool']=='bills' and s['result'].get('report')),(' '.join((ongoing_analysis or {}).get('inputs',[])[:-1])+' '+text))} if any(s['tool']=='bills' and s['result'].get('report') for s in observed) else {}),
                    **({'bill_visualization':visualization(next(s['result']['report'] for s in reversed(observed) if s['tool']=='bills' and s['result'].get('report')),(' '.join((ongoing_analysis or {}).get('inputs',[])[:-1])+' '+text))} if any(s['tool']=='bills' and s['result'].get('report') for s in observed) else {}),
                    'execution_trace':{'planner_source':source,'status':'clarify' if dialogue['kind']=='clarify' else 'completed','steps':[{'id':s['id'],'tool':s['tool'],'status':'done'} for s in observed],'next_action':dialogue['message']} if observed else None}
        if nodes is None:
            if observed:
                return {'message':'已完成查询，但模型未形成可执行的后续提案。未创建交易，请补充条件或明确下一步操作。','clear_plan':False}
            if source=='model':
                with self.bank.lock,self.bank.db:
                    clean_history=[item for item in history if not item.startswith('近期业务上下文（')]
                    self.bank.db.execute('INSERT OR REPLACE INTO dialogue_context VALUES(?,?,?)',(session,dumps((clean_history+[text])[-4:]),(now()+timedelta(minutes=10)).isoformat()))
                return {'message':'请补充对象、金额或时间，或重新完整描述需求。当前未完成需求会保留10分钟；可说「取消」清除。未创建或执行任务。','dialogue':'clarify'}
            if source=='rules' and not re.search(r'然后|接着|；|;|预约|定时|明天|后天|卡|订阅|AA|赎回|计算|生日',text,re.I):
                return self.bank.chat(session,text)
            return {'message':'需要补充或明确业务信息。示例：「明天9点给张三转账500元」「取消云盘订阅」「先查余额，然后给张三转账100元」。未创建或执行任务。'}
        if memo is not None:
            if len(nodes)!=1 or nodes[0]['tool'] not in ('transfer','schedule_transfer'):
                raise BankError('转账备注仅适用于单笔转账，请重新填写。')
            nodes[0]['args']['memo']=memo.strip()
        return self.start_workflow(session,nodes,source,observed,observations,analysis_view,context_note)

    def start_workflow(self,session,nodes,source,observed=None,observations=None,analysis_view=None,context_note=''):
        """Only typed, validated nodes enter execution; data is never reparsed as instructions."""
        validate_nodes(nodes)
        observed=observed or [];observations=observations or []
        with self.bank.lock,self.bank.db:
            # Recheck after model latency: another request may have created a chain.
            if self.bank.db.execute("SELECT 1 FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed')",(session,)).fetchone():
                validated=validate_nodes(nodes)
                if len(validated)==1 and validated[0]['tool'] in READ_TOOLS and not observed:
                    n=validated[0];result=self.tool(session,n['tool'],n['args'])
                    if result.get('plan'):raise BankError('查询工具不能创建资金方案。')
                    self.bank.audit('READ_DURING_WORKFLOW',{'session':session,'tool':n['tool'],'authorization':'none; existing business unchanged'})
                    return {**result,'message':result['message']+'\n原待办保留，查询不会确认或执行它。','clear_plan':False,'execution_trace':{'planner_source':source,'status':'completed','steps':[{'id':n['id'],'tool':n['tool'],'status':'done'}],'next_action':'继续对话或处理原办理事项'}}
                if nodes and all(n['tool'] in READ_TOOLS for n in validate_nodes(nodes)):
                    results=[];done=set()
                    while len(done)<len(nodes):
                        node=next(n for n in nodes if n['id'] not in done and all(d in done for d in n['depends_on']))
                        results.append(self.tool(session,node['tool'],node['args']))
                        done.add(node['id'])
                    return {**{k:v for k,v in results[-1].items() if k in ('query_topic','suggested_actions','transaction_choices','query_filters','query_count','query_truncated')},'message':'\n'.join(r['message'] for r in results)+'\n原待办保留，查询不会确认或执行它。','view':results[-1].get('view','overview')}
                current=self.bank.db.execute("SELECT * FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed') ORDER BY created DESC LIMIT 1",(session,)).fetchone()
                steps=json.loads(current['nodes'])
                result={'message':'当前会话已存在待处理办理进度，本次提案未创建。已为你打开原任务，请继续核对或选择后续操作。',
                        'workflow_id':current['id'],
                        'workflow_focus':{'id':current['id'],'status':current['status'],'nodes':steps},
                        'clear_plan':True}
                for step in steps:
                    if step.get('plan_id') and step['status']=='waiting':
                        plan=self.bank.get_pending(session,step['plan_id'])
                        if plan['status']=='pending' and plan['expires']>now().isoformat():
                            result['plan']=self.bank.public_plan(plan)
                            result['clear_plan']=False
                            break
                return result
            for step,observation in zip(observed,observations if observed else []):
                fresh=spending_facts(apply_bill_view(self.bank,self.bank.report(step['args']['start'],step['args']['end'])['report'],analysis_view)) if analysis_view and step['tool']=='bills' else confirmed_goal(self.bank,session) if step['tool']=='goal_context' else self.planning_facts(step['tool'],step['args'],session) if step['tool'] in ('funding_options','redemption_tracking') else self.planning_facts(step['tool'],step['args'])
                if fresh!=observation['facts']:
                    raise BankError('规划期间查询数据已变化，未创建交易。请重新发起请求以使用最新数据。')
            self.bank.db.execute("UPDATE plans SET status='superseded',otp_hash=NULL WHERE session=? AND status='pending'",(session,))
            wid='WF-'+secrets.token_hex(5)
            self.bank.db.execute('DELETE FROM dialogue_context WHERE session=?',(session,))
            self.bank.db.execute('DELETE FROM contexts WHERE session=?',(session,))
            stored=[{**n,'status':'pending','plan_id':None,'result':None} for n in validate_nodes(nodes)]
            if observed:
                if len(observed)+len(stored)>8:
                    raise BankError('查询与后续步骤合计不能超过8个。')
                rename={n['id']:f'obs{i+1}' for i,n in enumerate(observed)}
                # Reserved prefix cannot collide with generated continuation IDs.
                if set(rename.values()) & {n['id'] for n in stored}:
                    raise BankError('后续步骤编号与查询步骤冲突，请重新描述需求。')
                for n in observed:
                    n['depends_on']=[rename[d] for d in n['depends_on']]
                    n['id']=rename[n['id']]
                for n in stored:
                    if not n['depends_on']:
                        n['depends_on']=[o['id'] for o in observed]
                stored=observed+stored
            self.bank.db.execute('INSERT INTO workflows VALUES(?,?,?,?,?,?)',(wid,session,'running',dumps(stored),now().isoformat(),source))
            from workflow_navigation import register
            register(self.bank,session,wid,stored)
            self.bank.audit('WORKFLOW_CREATED',{'workflow_id':wid,'source':source,'nodes':nodes})
            result=self._advance(session,wid)
            if context_note:
                self.bank.db.execute('DELETE FROM card_query_context WHERE session=?',(session,))
                result['message']=context_note+'\n'+result['message']
            return result

    def tool(self,session,name,args):
        b=self.bank
        if name=='funding_options':
            from funding_dialogue import evaluate,result
            return result(evaluate(b,session,args))
        if name=='fund_calendar':
            from fund_calendar import query
            return query(b,session,{})
        if name=='redemption_tracking':
            from redemption_tracking import query
            return query(b,session,{})
        if name=='account_details_entry':
            return {'message':'请在专用窗口验证模拟支付密码后查看卡号与开户行，不要在聊天中发送密码。','ui_action':'account_details','query_topic':name}
        if name=='statement_entry':
            return {'message':'先选择流水类型和日期范围，再核对打印信息；导出前仍需确认与模拟验证码。','ui_action':'statement','query_topic':name}
        if name=='portfolio_analysis':
            from portfolio_travel import portfolio
            return portfolio(b,session,args)
        if name=='wealth_review':
            from service_followup import wealth_review
            return wealth_review(b,session)
        if name in ('merchant_block','merchant_unblock','subscription_charge'):
            from merchant_controls import payload
            return b.new_plan(session,payload(b,session,name,args))
        if name=='cashflow_query':
            facts=cashflow_context(b)
            monthly=facts['monthly_reference_fen']
            return {'query_topic':name,'profile':facts,'message':f"{facts['period_start']} 至 {facts['period_end']}，本地消费共 ¥{facts['expense_fen']/100:,.2f}，可用余额 ¥{facts['available_fen']/100:,.2f}。"+ (f"月均消费参考 ¥{monthly/100:,.2f}。" if monthly is not None else '记录不足，暂不估算月均消费。')+facts['notice']+'请确认用款期限、投资预算和亏损承受意愿后再选择产品。'}
        if name=='goal_context':
            facts=confirmed_goal(b,session);g=facts['goal']
            return {'query_topic':name,'goal_context':facts,'message':(f"已确认目标「{g['name']}」，用款日 {g['due']}，目标金额 ¥{g['required_fen']/100:,.2f}，筛选预算 ¥{g['budget_fen']/100:,.2f}；需按当前余额重新核验，未授权申购。" if g else '本会话没有有效的已确认目标；请补充期限、预算和亏损承受意愿，不会自行假定。')}
        if name=='transaction_status':
            return search_transactions(b,session,args)
        if name in RECORD_TOOLS:
            return query_records(b,session,name)
        if name=='assessment_status':
            return assessment_result(b)
        if name!='cards':
            b.db.execute('DELETE FROM card_query_context WHERE session=?',(session,))
        if name=='balance':
            return {**b.chat(session,'查余额'),'query_topic':'balance'}
        if name=='products':
            result=b.chat(session,'对比理财产品')
            result['query_topic']='products'
            account=b.account()
            risk=account['risk'] if account['assessment']['valid'] and account['assessment'].get('eligible') and not account['assessment'].get('lowest') else 0
            matches=[p['name'] for p in b.PRODUCTS if p['risk']<=risk]
            result['message']+='\n'+('按模拟风险等级可考虑：'+ '、'.join(matches)+'。仅为规则筛选，不代表收益推荐。' if matches else '尚无测评结果，暂不进行风险匹配推荐。')
            return result
        if name=='bills':
            return {**b.report(args['start'],args['end']),'query_topic':'bills'}
        if name=='cards':
            cards=b.snapshot()['cards']
            b.audit('TOOL_RESULT',{'tool':'cards.read','cards':cards})
            b.db.execute('INSERT OR REPLACE INTO card_query_context VALUES(?,?,0,?)',
                         (session,cards[0]['id'] if len(cards)==1 else None,(now()+timedelta(minutes=10)).isoformat()))
            return {'message':'\n'.join(f'{c["name"]}：{"正常" if c["status"]=="active" else "已挂失"}，模拟交易限额 ¥{c["spending_limit"]/100:,.2f}' for c in cards),'view':'services','query_topic':'cards'}
        if name=='calculate':
            try:
                result=calculate(args['expression'])
            except BankError:
                b.audit('FORMULA_REJECTED',{'tool':'calculate','reason':'invalid_expression_or_resource_limit','expression_length':len(args['expression'])})
                raise
            b.audit('FORMULA_RESULT',{'expression':args['expression'],'result':result})
            return {'message':f'受限公式计算：{args["expression"]} = {result}。未执行任意Python或系统代码。'}
        payload={'kind':name,'amount':args.get('amount',0),**args}
        if name in ('transfer','schedule_transfer','birthday_plan','invest','redeem'):
            targets=b.CONTACTS if name in ('transfer','schedule_transfer','birthday_plan') else b.PRODUCTS
            target=next((x for x in targets if x['id']==args['target']),None)
            if not target:
                raise BankError('收款人或产品不在已登记名单中。')
            payload['name']=target['name']
        elif name=='subscription_cancel':
            target=b.db.execute('SELECT * FROM subscriptions WHERE id=?',(args['target'],)).fetchone()
            if not target:
                raise BankError('代扣协议不存在。')
            payload['name']=target['name']
            payload['subscription_snapshot']={k:target[k] for k in ('id','name','amount','next_due','status')}
        elif name in ('card_loss','card_unlock','card_limit'):
            target=b.db.execute('SELECT name FROM cards WHERE id=?',(args['target'],)).fetchone()
            if not target:
                raise BankError('卡片不存在。')
            payload['name']=target[0]
        else:
            payload['name']=LABELS[name]
        return b.new_plan(session,payload)

    def _advance(self,session,wid,selected_node=None):
        row=self._row(session,wid)
        nodes=json.loads(row['nodes'])
        messages=[]
        output={'clear_plan':True}
        # Reconcile a committed operation after an interrupted response/process.
        for n in nodes:
            if n['status']=='waiting' and n['plan_id']:
                plan=self.bank.get_pending(session,n['plan_id'])
                if plan['status']=='executed':
                    n.update(status='done',result=json.loads(plan['result']))
                elif plan['status']=='pending':
                    if plan['expires']<=now().isoformat():
                        self.bank.db.execute("UPDATE plans SET status='expired',otp_hash=NULL WHERE id=?",(plan['id'],))
                        n.update(status='pending',plan_id=None)
                    else:
                        self._save(wid,nodes,'waiting')
                        return {'message':'等待确认当前步骤。','plan':self.bank.public_plan(plan),'workflow_id':wid}
                else:
                    n.update(status='pending',plan_id=None)
        for _ in range(len(nodes)):
            done={n['id'] for n in nodes if n['status']=='done'}
            ready=next((n for n in nodes if n['status']=='pending' and all(d in done for d in n['depends_on'])),None)
            if not ready:
                if len(done)==len(nodes):
                    self._save(wid,nodes,'completed')
                    self.bank.audit('WORKFLOW_COMPLETED',{'workflow_id':wid})
                    conclusion='查询已完成，未办理资金业务。' if all(n['tool'] in READ_TOOLS for n in nodes) else '业务已办理完成。预约或赎回的后续结算状态请查看业务记录。'
                    if output.get('fund_question') or output.get('funding_advice',{}).get('missing'):conclusion='请补充上述条件后继续，未办理资金业务。'
                    output['message']='\n'.join(messages+[conclusion])
                    output['workflow_id']=wid
                    return output
                raise BankError('办理进度暂时无法继续。')
            from workflow_navigation import enabled,offer
            if enabled(self.bank,session,wid) and done and ready['id']!=selected_node:
                return offer(self,session,wid,nodes,messages,output)
            selected_node=None
            try:
                result=self.tool(session,ready['tool'],ready['args'])
                if ready['tool'] not in READ_TOOLS and not result.get('plan'):
                    raise BankError(result['message'])
            except BankError as exc:
                ready.update(status='failed',result={'error':str(exc)})
                self._save(wid,nodes,'failed')
                self.bank.audit('WORKFLOW_FAILED',{'workflow_id':wid,'node':ready['id'],'reason':str(exc)})
                hint='可说「继续办理」重新检查，或「申请人工接管」。'
                if 'amount' in ready['args']:
                    hint='可说「将失败步骤改为100元」修正金额（示例，不会自动采用），或完整说明修正后的同类业务；也可申请人工接管。'
                return {'message':'\n'.join(messages+[str(exc)+' 当前步骤未执行，后续步骤已暂停。已完成交易不自动撤回。',hint]),'clear_plan':True,'workflow_id':wid}
            messages.append(result['message'])
            if 'plan' in result:
                ready.update(status='waiting',plan_id=result['plan']['id'])
                self._save(wid,nodes,'waiting')
                result['plan']=self.bank.public_plan(self.bank.get_pending(session,result['plan']['id']))
                return {**output,**result,'message':'\n'.join(messages),'workflow_id':wid}
            ready.update(status='done',result=result)
            output.update({k:v for k,v in result.items() if k!='message'})
            self._save(wid,nodes,'running')
        self._save(wid,nodes,'completed')
        self.bank.audit('WORKFLOW_COMPLETED',{'workflow_id':wid})
        return {**output,'message':'\n'.join(messages),'workflow_id':wid}

    def confirm(self,session,pid,confirmed,code=''):
        with self.bank.lock:
            result=self.bank.confirm(session,pid,confirmed,code)
            plan=self.bank.get_pending(session,pid)
            if plan['status']!='executed':
                return result
            with self.bank.db:
                rows=self.bank.db.execute("SELECT * FROM workflows WHERE session=? AND status IN ('waiting','running')",(session,)).fetchall()
                for row in rows:
                    nodes=json.loads(row['nodes'])
                    match=next((n for n in nodes if n['plan_id']==pid and n['status']=='waiting'),None)
                    if not match:
                        continue
                    match.update(status='done',result=json.loads(plan['result']))
                    self._save(row['id'],nodes,'running')
                    next_result=self._advance(session,row['id'])
                    # Receipt remains in the conversation even when next plan opens.
                    return {**next_result,'execution_trace':self.execution_trace(session,next_result),'plan':next_result.get('plan',result['plan']),'message':result['message']+'\n'+next_result['message']}
            return result

    def cancel(self,session,pid):
        with self.bank.lock,self.bank.db:
            result=self.bank.cancel(session,pid)
            for row in self.bank.db.execute("SELECT * FROM workflows WHERE session=? AND status IN ('waiting','running')",(session,)).fetchall():
                if any(n.get('plan_id')==pid for n in json.loads(row['nodes'])):
                    self.control(session,row['id'],'cancel')
            return result

    def control(self,session,wid,action):
        if action not in ('pause','resume','cancel','handoff'):
            raise BankError('任务控制动作不合法。')
        with self.bank.lock,self.bank.db:
            row=self._row(session,wid)
            if row['status'] in ('completed','cancelled','handoff'):
                raise BankError('本次办理已经结束。')
            nodes=json.loads(row['nodes'])
            if action=='resume':
                for n in nodes:
                    if n['status']=='failed':
                        n.update(status='pending',result=None)
                self._save(wid,nodes,'running')
                self.bank.audit('WORKFLOW_RESUMED',{'workflow_id':wid})
                return self._advance(session,wid)
            for n in nodes:
                if n['plan_id'] and n['status']=='waiting':
                    self.bank.cancel(session,n['plan_id'])
                    n.update(status='pending',plan_id=None)
            status={'pause':'paused','cancel':'cancelled','handoff':'handoff'}[action]
            from workflow_navigation import invalidate
            invalidate(self.bank,session,wid)
            self._save(wid,nodes,status)
            self.bank.audit('WORKFLOW_CONTROLLED',{'workflow_id':wid,'action':action})
            return {'message':f'本次办理已{ {"pause":"暂停","cancel":"取消","handoff":"转入模拟人工处理"}[action]}。已完成步骤保留；未执行步骤停止；继续办理时资金操作须重新确认。已创建的预约需另行取消。','clear_plan':True}

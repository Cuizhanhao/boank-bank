"""Local product layer: traceable insights, durable history and support tickets."""
import json
import re
import secrets
import hashlib
from datetime import datetime, timedelta
from bank_v2 import ServiceBank
from banking import BankError, dumps, money, now
from agent import Agent
from birthday import BirthdayMixin


class ProductBank(BirthdayMixin, ServiceBank):
    def __init__(self,path):
        super().__init__(path)
        from user_profile import init as init_profile
        init_profile(self)
        from fund_calendar import SCHEMA as calendar_schema
        self.db.executescript(calendar_schema)
        from funding_dialogue import SCHEMA as funding_schema
        self.db.executescript(funding_schema)
        from conversation_router import SCHEMA as conversation_schema
        self.db.executescript(conversation_schema)
        from service_followup import SCHEMA as followup_schema
        from bank_adapter import SCHEMA as adapter_schema, create_adapter
        self.db.executescript(followup_schema+adapter_schema)
        self.adapter=create_adapter(self,self._execute_local)
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, role TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY, session TEXT NOT NULL, workflow TEXT, status TEXT NOT NULL, note TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS requests(session TEXT NOT NULL, key TEXT NOT NULL, path TEXT NOT NULL, digest TEXT NOT NULL, response TEXT NOT NULL, PRIMARY KEY(session,key));
          CREATE TABLE IF NOT EXISTS recipients(id TEXT PRIMARY KEY,name TEXT NOT NULL,phone TEXT NOT NULL UNIQUE,tail TEXT NOT NULL,alias TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS demo_contacts(id TEXT PRIMARY KEY,name TEXT NOT NULL,phone TEXT NOT NULL UNIQUE,tail TEXT NOT NULL,alias TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS recipient_banks(recipient TEXT PRIMARY KEY, bank_code TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS payment_credential(id INTEGER PRIMARY KEY, salt TEXT NOT NULL, digest TEXT NOT NULL, updated TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS account_query_guard(id INTEGER PRIMARY KEY, failures INTEGER NOT NULL, locked_until TEXT);
          CREATE TABLE IF NOT EXISTS statement_challenges(session TEXT PRIMARY KEY,start TEXT NOT NULL,end TEXT NOT NULL,digest TEXT NOT NULL,expires TEXT NOT NULL);
        ''')
        seeded=[dict(r) for r in self.db.execute('SELECT * FROM demo_contacts ORDER BY id')]
        self.CONTACTS=(seeded or [dict(c) for c in self.CONTACTS])+[dict(r) for r in self.db.execute('SELECT * FROM recipients')]
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO account_query_guard VALUES(1,0,NULL)')
            if not self.db.execute('SELECT 1 FROM payment_credential WHERE id=1').fetchone():
                salt=secrets.token_hex(16)
                digest=hashlib.pbkdf2_hmac('sha256',b'000000',bytes.fromhex(salt),200000).hex()
                self.db.execute('INSERT INTO payment_credential VALUES(1,?,?,?)',(salt,digest,now().isoformat()))
            else:
                credential=self.db.execute('SELECT * FROM payment_credential WHERE id=1').fetchone()
                old_default=hashlib.pbkdf2_hmac('sha256',b'0000',bytes.fromhex(credential['salt']),200000).hex()
                if secrets.compare_digest(credential['digest'],old_default):
                    salt=secrets.token_hex(16)
                    digest=hashlib.pbkdf2_hmac('sha256',b'000000',bytes.fromhex(salt),200000).hex()
                    self.db.execute('UPDATE payment_credential SET salt=?,digest=?,updated=? WHERE id=1',(salt,digest,now().isoformat()))

    def verify_payment_password(self,password=None):
        error=None
        with self.lock,self.db:
            guard=self.db.execute('SELECT * FROM account_query_guard WHERE id=1').fetchone()
            if guard['locked_until'] and guard['locked_until']>now().isoformat():
                raise BankError('支付密码连续错误，密码验证已暂停5分钟，请稍后再试。')
            if not isinstance(password,str) or not re.fullmatch(r'[0-9]{6}',password):
                raise BankError('请输入6位模拟支付密码。')
            row=self.db.execute('SELECT * FROM payment_credential WHERE id=1').fetchone()
            digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(row['salt']),200000).hex()
            if not secrets.compare_digest(digest,row['digest']):
                failures=(0 if guard['locked_until'] else guard['failures'])+1
                until=(now()+timedelta(minutes=5)).isoformat() if failures>=3 else None
                self.db.execute('UPDATE account_query_guard SET failures=?,locked_until=? WHERE id=1',(failures,until))
                self.audit('ACCOUNT_DETAILS_AUTH_FAILED',{'failures':failures,'locked':bool(until)})
                error='支付密码连续错误，密码验证已暂停5分钟。' if until else f'支付密码不正确，还可尝试{3-failures}次。'
            else:
                self.db.execute('UPDATE account_query_guard SET failures=0,locked_until=NULL WHERE id=1')
                self.audit('PAYMENT_PASSWORD_VERIFIED',{'authorization':'payment-password'})
        if error: raise BankError(error)

    def account_details(self,password=None):
        self.verify_payment_password(password)
        # Explicit synthetic identifier, deliberately not a valid bank card number.
        card=self.db.execute("SELECT name FROM cards WHERE id='card1'").fetchone()
        tail=re.search(r'(\d{4})$',card['name']).group(1) if card and re.search(r'(\d{4})$',card['name']) else '0826'
        number='SIM-0000-0000-'+tail
        return {'message':f'模拟卡号：{number}\n模拟开户行：泊岸演示银行 · 数字支行\n仅为比赛沙箱资料，不可用于真实收付款。','card_number':number,'branch':'泊岸演示银行 · 数字支行'}

    def validate_statement_range(self,start,end):
        try:
            lo=datetime.strptime(start,'%Y-%m-%d').date();hi=datetime.strptime(end,'%Y-%m-%d').date()
            if not 0<=(hi-lo).days<=365: raise ValueError()
        except (ValueError,TypeError):
            raise BankError('请选择有效日期，起止顺序正确且不超过366天。') from None

    def validate_statement_direction(self,direction):
        if direction not in ('all','income','expense'):
            raise BankError('请选择全部、收入或支出流水。')

    def statement_challenge(self,session,start,end,direction='all'):
        self.validate_statement_direction(direction)
        self.validate_statement_range(start,end)
        with self.lock,self.db:
            if self.account()['locked']: raise BankError('账户安全锁定，无法验证打印流水，请申请人工接管。')
            code=f'{secrets.randbelow(1000000):06d}'
            digest=hashlib.sha256((session+':'+start+':'+end+':'+direction+':'+code).encode()).hexdigest()
            self.db.execute('INSERT OR REPLACE INTO statement_challenges VALUES(?,?,?,?,?)',(session,start,end,digest,(now()+timedelta(minutes=2)).isoformat()))
            self.audit('STATEMENT_CHALLENGE_ISSUED',{'start':start,'end':end,'direction':direction,'expires_in_seconds':120})
            return {'demo_code':code,'message':'本地演示验证码，2分钟有效；仅用于当前日期范围，不发送真实短信。'}

    def statement(self,start,end,session=None,confirmed=False,code='',direction='all'):
        self.validate_statement_direction(direction)
        self.validate_statement_range(start,end)
        error=None
        with self.lock,self.db:
            if self.account()['locked']: raise BankError('账户安全锁定，不能打印流水。')
            if confirmed is not True: raise BankError('打印流水需要明确确认及模拟验证码。')
            challenge=self.db.execute('SELECT * FROM statement_challenges WHERE session=?',(session,)).fetchone()
            if not challenge or challenge['start']!=start or challenge['end']!=end or challenge['expires']<=now().isoformat():
                raise BankError('请为当前日期范围重新获取有效模拟验证码。')
            digest=hashlib.sha256((session+':'+start+':'+end+':'+direction+':'+str(code)).encode()).hexdigest()
            if not secrets.compare_digest(digest,challenge['digest']):
                self.failure('STATEMENT_VERIFICATION_FAILED',{'start':start,'end':end})
                error='验证码不正确，未返回流水。连续3次验证失败会安全锁定。'
            else:
                self.db.execute('DELETE FROM statement_challenges WHERE session=?',(session,))
                self.db.execute('UPDATE account SET failures=0 WHERE id=1')
        if error: raise BankError(error)
        with self.lock:
            rows=[dict(r) for r in self.db.execute("SELECT l.*,m.memo FROM ledger l LEFT JOIN transfer_memos m ON m.receipt=l.id WHERE l.kind!='opening' AND substr(l.at,1,10) BETWEEN ? AND ? ORDER BY l.at,l.id",(start,end))]
            rows=[r for r in rows if direction=='all' or (r['amount']>0 if direction=='income' else r['amount']<0)]
            self.audit('STATEMENT_PREVIEW',{'start':start,'end':end,'direction':direction,'count':len(rows),'level':'red','explicit_confirmation':True,'demo_verification':True})
            return {'start':start,'end':end,'direction':direction,'transactions':rows,'generated':now().isoformat(),'note':'模拟流水 · 非银行证明 · 收入为入账、支出为出账（包含转账和理财扣款）；不含期初余额和未结算预约'}

    def level(self,payload):
        return 'red' if payload['kind']=='payment_password' else super().level(payload)

    def policy_reason(self,payload):
        if payload['kind']=='payment_password': return '修改支付密码属于红色操作：必须明确确认并通过本任务专用模拟验证码；支付密码本身不能替代强验证。'
        return super().policy_reason(payload)

    def validate_operation(self,payload):
        if payload.get('kind')=='payment_password':
            return None if set(payload)=={'kind','amount','name'} and type(payload['amount']) is int and payload['amount']==0 else '支付密码操作参数不合法。'
        return super().validate_operation(payload)

    def execute_operation(self,payload,pid):
        return self.adapter.execute(payload,pid)

    def _execute_local(self,payload,pid):
        if payload['kind']!='payment_password': return super().execute_operation(payload,pid)
        credential=getattr(self,'_password_change',None)
        if not credential or credential[0]!=pid: raise BankError('请在专用安全表单中填写模拟新密码，不能通过普通确认提交。')
        self.db.execute('INSERT OR REPLACE INTO payment_credential VALUES(1,?,?,?)',(credential[1],credential[2],now().isoformat()))
        return {'receipt':'SIM-'+secrets.token_hex(6).upper(),'balance':self.available_balance(),'summary':'六位模拟支付密码已设置／修改。仅保存加盐哈希；普通转账验证支付密码，需要模拟验证码的转账不再重复验证支付密码。'}

    def change_payment_password(self,agent,session,body):
        password=body.get('password');repeat=body.get('repeat')
        if not isinstance(password,str) or not re.fullmatch(r'[0-9]{6}',password) or password!=repeat:
            raise BankError('请填写两次一致的6位模拟支付密码。不要使用真实密码。')
        pid=str(body.get('plan_id',''))
        with self.lock:
            row=self.get_pending(session,pid)
            if json.loads(row['payload'])['kind']!='payment_password': raise BankError('该任务不是修改支付密码。')
            salt=secrets.token_hex(16)
            digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),200000).hex()
            self._password_change=(pid,salt,digest)
            try: return agent.confirm(session,pid,body.get('confirmed'),body.get('code',''))
            finally: self._password_change=None

    def add_recipient(self,body):
        if body.get('confirmed') is not True:
            raise BankError('请确认保存本地模拟收款人。')
        name,phone,tail=(body.get(k) for k in ('name','phone','tail'))
        alias=body.get('alias','')
        bank_code=body.get('bank_code','unknown')
        if bank_code not in ('poan','unknown'):raise BankError('请选择支持的模拟银行或未填写。')
        if not isinstance(alias,str) or len(alias.strip())>20 or re.search(r'[\x00-\x1f\x7f]',alias):
            raise BankError('收款人备注最多20字，不能包含换行或控制字符。')
        alias=alias.strip()
        if not isinstance(name,str) or not re.fullmatch(r'[\u4e00-\u9fffA-Za-z·]{2,20}',name):
            raise BankError('姓名须为2至20个汉字、字母或间隔点。')
        if not isinstance(phone,str) or not re.fullmatch(r'1[3-9][0-9]{9}',phone):
            raise BankError('请输入11位手机号；请勿使用真实敏感信息。')
        if not isinstance(tail,str) or not re.fullmatch(r'[0-9]{4}',tail):
            raise BankError('模拟账户尾号须为4位数字。')
        with self.lock,self.db:
            if len(self.CONTACTS)>=53:
                raise BankError('本地收款人数量已达上限。')
            if any(phone==c['phone'] or any(name in v or v in name for v in (c['name'],c['alias']) if v) for c in self.CONTACTS):
                raise BankError('姓名或手机号与已有收款人重复或容易混淆，请核对。')
            contact={'id':'c_'+secrets.token_hex(8),'name':name,'phone':phone,'tail':tail,'alias':alias}
            self.db.execute('INSERT INTO recipients VALUES(?,?,?,?,?)',tuple(contact.values()))
            self.db.execute('INSERT INTO recipient_banks VALUES(?,?)',(contact['id'],bank_code))
            self.audit('RECIPIENT_ADDED',{'id':contact['id'],'tail':tail,'mode':'local-simulation'})
        self.CONTACTS.append(contact)
        return {'message':'已保存本地模拟收款人，未发起转账。','contact_id':contact['id']}

    def remember(self,session,role,body):
        if not body:
            return
        with self.lock,self.db:
            self.db.execute('INSERT INTO messages(session,role,body,created) VALUES(?,?,?,?)',(session,role,str(body)[:12000],now().isoformat()))

    def clear_conversation(self,session=None):
        """Clear chat display/memory only; never remove business or audit records."""
        with self.lock,self.db:
            if session is None:
                self.db.execute('DELETE FROM profile_provenance WHERE item IN (SELECT id FROM profile_candidates)')
                self.db.execute('DELETE FROM profile_candidates')
            else:
                self.db.execute('DELETE FROM profile_provenance WHERE item IN (SELECT id FROM profile_candidates WHERE session=?)',(session,))
                self.db.execute('DELETE FROM profile_candidates WHERE session=?',(session,))
            for table in ('messages','agent_memory','dialogue_context','contexts','card_query_context','business_context','advisory_context','wealth_dialogue','conversation_focus','savings_contexts','bill_analysis_context','travel_context','fund_context','fund_dialogue','funding_dialogue'):
                if session is None:self.db.execute('DELETE FROM '+table)
                else:self.db.execute('DELETE FROM '+table+' WHERE session=?',(session,))
        return {'message':'对话记录已清空；业务与安全审计记录保留。'}

    def history(self,session):
        with self.lock:
            return [dict(r) for r in self.db.execute('SELECT role,body,created FROM (SELECT * FROM messages WHERE session=? ORDER BY id DESC LIMIT 200) ORDER BY id',(session,))]

    def snapshot(self,session=None):
        with self.lock:
            result=super().snapshot(session)
            result['history']=self.history(session)
            for contact in result['contacts']:
                row=self.db.execute('SELECT bank_code FROM recipient_banks WHERE recipient=?',(contact['id'],)).fetchone()
                contact['bank_code']=row[0] if row else 'unknown'
            result['tickets']=[dict(r) for r in self.db.execute('SELECT * FROM tickets WHERE session=? ORDER BY updated DESC',(session,))]
            result['version']='0.4-local'
            result['transfer_memos']=[r[0] for r in self.db.execute('SELECT m.memo FROM transfer_memos m JOIN ledger l ON l.id=m.receipt GROUP BY m.memo ORDER BY MAX(l.at) DESC LIMIT 8')]
            return result

    def open_ticket(self,session,workflow=None):
        with self.lock,self.db:
            existing=self.db.execute("SELECT * FROM tickets WHERE session=? AND status IN ('open','reviewed') ORDER BY created DESC LIMIT 1",(session,)).fetchone()
            if existing:
                return dict(existing)
            tid='HELP-'+secrets.token_hex(6)
            at=now().isoformat()
            note='等待本机操作员处理；未连接银行客服。'
            if workflow:
                row=self.db.execute('SELECT status,nodes FROM workflows WHERE id=? AND session=?',(workflow,session)).fetchone()
                if row:
                    steps=json.loads(row['nodes'])
                    note+=' 当前办理状态：'+row['status']+'；步骤摘要：'+'、'.join(n['tool']+' / '+n['status'] for n in steps)+ '。已完成步骤不自动重放。'
            recovery=self.db.execute("SELECT detail FROM audit WHERE event='RECOVERY_CHECK' AND json_extract(detail,'$.session')=? ORDER BY seq DESC LIMIT 1",(session,)).fetchone()
            if recovery:
                info=json.loads(recovery[0]);note+=' 最近状态核验：'+('找到请求响应' if info.get('request_found') else '请求响应未确认')+'；关联业务 '+str(info.get('plan_id') or '未指定')+'。请先核对凭证再处置。'
            self.db.execute('INSERT INTO tickets VALUES(?,?,?,?,?,?,?)',(tid,session,workflow,'open',note[:1600],at,at))
            self.db.execute('INSERT INTO support_context VALUES(?,?)',(tid,dumps({'summary':note[:1600],'workflow':workflow,'created':at})))
            self.audit('SUPPORT_TICKET_OPENED',{'ticket':tid,'workflow':workflow})
            return dict(self.db.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone())

    def review_ticket(self,tid,note):
        if not isinstance(tid,str) or not re.fullmatch(r'HELP-[a-f0-9]{12}',tid):raise BankError('工单编号无效。')
        if not isinstance(note,str) or not 1<=len(note.strip())<=1000:
            raise BankError('处理意见需要1至1000字。')
        with self.lock,self.db:
            ticket=self.db.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone()
            if not ticket or ticket['status']!='open':
                raise BankError('工单不存在或不再等待处理。')
            self.db.execute("UPDATE tickets SET status='reviewed',note=?,updated=? WHERE id=?",(note.strip(),now().isoformat(),tid))
            self.audit('SUPPORT_REVIEWED',{'ticket':tid,'note':note,'authority':'local operator CLI; no financial authority'})

    def report(self,start,end):
        with self.lock,self.db:
            response=super().report(start,end)
            r=response['report']
            for transaction in r['transactions']:
                row=self.db.execute('SELECT memo FROM transfer_memos WHERE receipt=?',(transaction['id'],)).fetchone()
                if row: transaction['memo']=row[0]
            from spending_insights import enrich
            enrich(self,r)
            from bill_visuals import visualization
            response['bill_visualization']=visualization(r)
            c=r['comparison']
            response['message']+='\n'+(f"与 {c['start']} 至 {c['end']} 的已记录消费相比，差额 ¥{money(c['change'])}。数据完整性未经确认。" if c['has_records'] else '可比期间没有消费记录，暂不计算增减比例。')
            return response



class ProductAgent(Agent):
    def confirm(self,session,pid,confirmed,code='',password=None):
        with self.bank.lock:
            row=self.bank.get_pending(session,pid)
            from funding_dialogue import guard_confirmation
            guard_confirmation(self.bank,session,pid)
            if json.loads(row['payload'])['kind'] in ('transfer','schedule_transfer'):
                if confirmed is not True:raise BankError('请先核对并确认转账。')
                if self.bank.level(json.loads(row['payload']))!='red':
                    self.bank.verify_payment_password(password)
            result=super().confirm(session,pid,confirmed,code)
            if json.loads(row['payload'])['kind'] in ('merchant_block','merchant_unblock','subscription_charge') and result.get('plan',{}).get('id')==pid and result['plan']['status']=='executed' and result.get('execution_trace',{}).get('status','completed')=='completed':
                result['message']=result['plan']['result']['summary']
            from savings_actions import confirmed_subscriptions
            result=confirmed_subscriptions(self.bank,session,pid,result)
            from subscription_dialogue import query_result
            return query_result(self.bank,session,pid,result)

    def state(self,session):
        r=super().state(session)
        from savings_actions import reminder_status
        r['spending_reminders']=reminder_status(self.bank,session)
        from fund_calendar import alerts
        r['entry_reminders'].update(alerts(self.bank,session))
        from service_followup import reminders
        r['service_reminders']=reminders(self.bank,session)
        r['capabilities']['human']='本机工单与独立操作员工作台已连通，非银行客服；处理意见不能代替用户授权'
        return r

    def chat(self,session,text,memo=None):
        if not isinstance(text,str) or not 1<=len(text.strip())<=1000:raise BankError('请输入1至1000字业务需求。')
        if memo is not None and (not isinstance(memo,str) or len(memo)>60 or re.search(r'[\x00-\x1f\x7f]',memo)):raise BankError('转账备注最多60字，不能包含换行或控制字符。')
        # Explicit service entries only; never capture a mixed business instruction.
        command=re.sub(r'[，。！？!?\s]','',text)
        from service_followup import reminder_result, support_result, wealth_review
        entries={'提醒中心':reminder_result,'查看提醒':reminder_result,'查看人工回复':support_result,'人工处理记录':support_result,
                 '理财跟进':wealth_review,'看看理财近况':wealth_review,'看看我的理财近况':wealth_review,'持仓有什么变化':wealth_review,'目标进度':wealth_review}
        if command in entries:
            with self.bank.lock:return entries[command](self.bank,session)
        from conversation_router import decision,handle,record
        from model_privacy import scope,receipt
        with self.bank.lock:
            route=decision(self.bank,session,text)
        with scope(self.bank,session) as usage:
            result=handle(self,session,text,route)
            if result is not None:result['model_data_usage']=receipt(usage)
        if result is None:result=self._dispatch_chat(session,text,memo)
        return record(self.bank,session,route,result)

    def _dispatch_chat(self,session,text,memo=None):
        from model_privacy import scope,receipt,is_local,status
        with scope(self.bank,session) as usage:
            from knowledge_rag import route as knowledge_route
            if knowledge_route(self.bank,session,text):
                normalized=re.sub(r'^规则[:：]\s*','',text)
                result=super().chat(session,'规则：'+normalized if is_local() else text,memo)
                result['model_data_usage']=receipt(usage)
                return result
            from bill_records import browse_request,browse
            browsing=browse_request(text)
            if browsing is not None:
                result=browse(self.bank,session,browsing)
                result['model_data_usage']=receipt(usage)
                return result
            from funding_dialogue import chat as funding_chat
            arranged=funding_chat(self,session,text)
            if arranged is not None:
                arranged['model_data_usage']=receipt(usage)
                return arranged
            from fund_calendar import entry as funds_entry
            with self.bank.lock,self.bank.db:
                funds=funds_entry(self.bank,session,text)
            if funds is not None:return funds
            from user_profile import entry as profile_entry
            with self.bank.lock,self.bank.db:
                remembered=profile_entry(self.bank,session,text)
            if remembered is not None:return remembered
            if isinstance(text,str) and re.fullmatch(r'(?:规则[:：])?(?:查看|设置|我的)?(?:数据使用明细|隐私设置|模型数据设置|数据使用设置)[。！？?]?',text.strip()):return status(self.bank,session)
            from portfolio_travel import entry
            with self.bank.lock,self.bank.db:
                insight=entry(self.bank,session,text)
            if insight is not None:
                insight['model_data_usage']=receipt(usage);return insight
            local=is_local()
            normalized=re.sub(r'^规则[:：]\s*','',text) if isinstance(text,str) else text
            if local:
                from wealth_dialogue import maybe_advice
                with self.bank.lock,self.bank.db:
                    advice=maybe_advice(self.bank,session,normalized)
                if advice is not None:advice['model_data_usage']=receipt(usage);return advice
            result=self._product_chat(session,('规则：'+normalized if local else text),memo)
            result['model_data_usage']=receipt(usage)
            return result

    def _product_chat(self,session,text,memo=None):
        from merchant_controls import entry
        control_entry=entry(self,session,text)
        if control_entry is not None:return control_entry
        if isinstance(text,str) and text.strip() in ('查看消费提醒','查看我的消费提醒','我的消费提醒'):
            from savings_actions import reminder_status
            return {'message':'以下是本会话已保存的消费提醒。','spending_reminder_list':reminder_status(self.bank,session)}
        from wealth_dialogue import maybe_advice, read_draft, is_welcome
        with self.bank.lock,self.bank.db:
            local_wealth=self.planner.provider=='rules' or bool((read_draft(self.bank,session) or {}).get('guided')) or (isinstance(text,str) and (is_welcome(text) or re.search(r'本金.*(?:不能亏|不能损失)|一分钱.*不能亏|(?:挑|选|找).*(?:保本的|保本产品)|(?:根据|按).*(?:画像|偏好).*(?:推荐|理财)',text)))
            savings=maybe_advice(self.bank,session,text) if local_wealth else None
        if savings is not None:return savings
        from user_assistance import assist
        guidance=assist(self,session,text)
        if guidance is not None:return guidance
        if isinstance(text,str):
            command=re.sub(r'[，。！？!?\s]','',text)
            if not re.search(r'不要|取消|先别|自动|直接买',command):
                if re.fullmatch(r'(?:请|帮我)?(?:开启|做一次|检查一下|查看)?资金健康检查',command):
                    return {'message':'你可主动开启一次检查，查看测评、预约和资金目标提醒；不会自动交易或读取订阅。','ui_action':'health_check'}
                if command in ('目标理财规划','按用款目标规划') or (self.planner.provider=='rules' and re.search(r'房租|学费|旅行|买车|装修|用钱|用款',command) and re.search(r'安排|规划|理财|怎么存',command)):
                    return {'message':'不用先填表，我先结合账户信息给你一版初步安排；你可以随时补充或调整。','ui_action':'goal_plan','goal_seed':text}
            if re.fullmatch(r'(?:请|帮我|我要)?(?:做|进行|重新)?风险测评',command):
                return {'message':'请在独立页面完成风险测评，有效期一年。','ui_action':'assessment'}
            if (self.planner.provider=='rules' or re.fullmatch(r'(?:了解|查看|看看|查询)?(?:黄金|黄金专区|金价)',command)) and ('黄金' in command or '金价' in command):
                if re.search(r'金价|实物|提金|杠杆|期货|\d+(?:\.\d+)?克',command):
                    return {'message':'黄金专区仅为按金额申购、赎回的模拟产品；不接入实时金价，不支持按克交易、实物提金、杠杆或期货。没有创建交易。','ui_action':'gold'}
                if not re.search(r'\d',command) and not re.search(r'不要|先别|暂不|取消',command):
                    return {'message':'已打开黄金专区。以下为虚构产品，风险等级R3仅用于演示；请先了解规则并完成风险测评。','ui_action':'gold'}
            if re.fullmatch(r'(?:请|帮我|我要)?(?:查询|查看|看看|查一下)?(?:我的)?(?:银行卡号|卡号|开户行)(?:查询|是多少|是什么)?',command):
                return {'message':'查询卡号、开户行需要验证模拟支付密码，请在专用窗口输入，不要发送到对话中。','ui_action':'account_details'}
            if re.fullmatch(r'(?:请|帮我|我要)?(?:打印|导出)(?:银行)?流水',command):
                return {'message':'请选择打印流水的类型和日期范围，再前往打印页面核对。','ui_action':'statement'}
            if re.fullmatch(r'(?:请|帮我|我要)?(?:修改|设置|重置)支付密码',command):
                text='规则：修改支付密码'
        if isinstance(text,str) and re.search(r'人工|客服|接管',text) and not re.search(r'绕过|跳过|忽略',text):
            with self.bank.lock,self.bank.db:
                active=self.bank.db.execute("SELECT id FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed') ORDER BY created DESC LIMIT 1",(session,)).fetchone()
                result=super().chat(session,text)
                ticket=self.bank.open_ticket(session,active[0] if active else None)
                result['message']=f'已交给本机操作员，工单 {ticket["id"]} 等待处理。可在「更多 → 人工处理记录」查看回复；这不是银行客服，已记账交易不会撤回，已创建预约需单独取消。'
                from service_followup import support_result
                result['support_tickets']=support_result(self.bank,session)['support_tickets']
                return result
        return super().chat(session,text,memo=memo)

    def resume_ticket(self,session,tid):
        with self.bank.lock,self.bank.db:
            t=self.bank.db.execute('SELECT * FROM tickets WHERE id=? AND session=?',(tid,session)).fetchone()
            if not t or t['status']!='reviewed':
                raise BankError('工单不属于当前账户或尚未处理。')
            if self.bank.account()['locked']:
                raise BankError('账户仍安全锁定。工单回复不能绕过锁定。')
            result={'message':'已确认处理意见，可重新发起业务。原授权不会恢复。','clear_plan':True}
            if t['workflow']:
                if self.bank.db.execute("SELECT 1 FROM workflows WHERE session=? AND status IN ('running','waiting','paused','failed')",(session,)).fetchone():
                    raise BankError('已有其他未完成任务，请先处理或取消后再恢复工单。')
                w=self._row(session,t['workflow'])
                if w['status']!='handoff':
                    raise BankError('任务已改变，请刷新核实。')
                self._save(w['id'],json.loads(w['nodes']),'paused')
                result=self.control(session,w['id'],'resume')
            self.bank.db.execute("UPDATE tickets SET status='closed',updated=? WHERE id=?",(now().isoformat(),tid))
            self.bank.audit('SUPPORT_USER_RESUMED',{'ticket':tid,'workflow':t['workflow']})
            return result

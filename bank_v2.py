"""Additional local-simulation tools behind the existing authorization gate."""
import calendar
import json
import re
import secrets
from datetime import datetime, timedelta
from banking import Bank, BankError, TZ, dumps, money, now


LABELS = {'transfer': '转账', 'invest': '申购', 'redeem': '赎回申请', 'schedule_transfer': '预约转账', 'subscription_list': '订阅查询', 'subscription_cancel': '取消订阅', 'card_apply': '申请银行卡', 'card_loss': '卡片挂失', 'card_unlock': '卡片解挂', 'card_limit': '交易限额调整', 'aa_request': 'AA收款单'}


LABELS['payment_password']='修改模拟支付密码'
LABELS.update(merchant_block='阻止商户扣款',merchant_unblock='解除商户扣款阻止',subscription_charge='演示订阅扣款')

class ServiceBank(Bank):
    def __init__(self, path):
        super().__init__(path)
        from redemption_tracking import SCHEMA as tracking_schema
        self.db.executescript(tracking_schema)
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS bill_analysis_context(session TEXT PRIMARY KEY,payload TEXT NOT NULL,expires TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS savings_contexts(id TEXT PRIMARY KEY,session TEXT NOT NULL,payload TEXT NOT NULL,expires TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS savings_subscription_scopes(plan_id TEXT PRIMARY KEY,session TEXT NOT NULL,payload TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS spending_reminders(id TEXT PRIMARY KEY,session TEXT NOT NULL,payload TEXT NOT NULL,status TEXT NOT NULL,created TEXT NOT NULL);

            CREATE TABLE IF NOT EXISTS cards(id TEXT PRIMARY KEY, name TEXT NOT NULL, status TEXT NOT NULL, spending_limit INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS subscriptions(id TEXT PRIMARY KEY, name TEXT NOT NULL, amount INTEGER NOT NULL, next_due TEXT NOT NULL, status TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, session TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL, due TEXT NOT NULL, status TEXT NOT NULL, result TEXT, source_plan TEXT UNIQUE NOT NULL);
            CREATE TABLE IF NOT EXISTS position_unlock(product TEXT PRIMARY KEY, at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS aa_requests(id TEXT PRIMARY KEY, payload TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS workflows(id TEXT PRIMARY KEY, session TEXT NOT NULL, status TEXT NOT NULL, nodes TEXT NOT NULL, created TEXT NOT NULL, source TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS workflow_navigation(workflow TEXT PRIMARY KEY,session TEXT NOT NULL,next_node TEXT,token TEXT,fingerprint TEXT);
            CREATE TABLE IF NOT EXISTS browser_sessions(hash TEXT PRIMARY KEY, expires TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS dialogue_context(session TEXT PRIMARY KEY, payload TEXT NOT NULL, expires TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS card_query_context(session TEXT PRIMARY KEY, target TEXT, awaiting_amount INTEGER NOT NULL, expires TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS agent_memory(session TEXT PRIMARY KEY, payload TEXT NOT NULL, expires TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS business_context(session TEXT PRIMARY KEY, payload TEXT NOT NULL, expires TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS advisory_context(session TEXT PRIMARY KEY, payload TEXT NOT NULL, expires TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS wealth_dialogue(session TEXT PRIMARY KEY, payload TEXT NOT NULL, expires TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS travel_context(session TEXT PRIMARY KEY,payload TEXT NOT NULL,expires TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS model_privacy(session TEXT PRIMARY KEY,mode TEXT NOT NULL,revision INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS model_usage(id TEXT PRIMARY KEY,session TEXT NOT NULL,payload TEXT NOT NULL,created TEXT NOT NULL);
        ''')
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO cards VALUES('card1','储蓄卡 •0826','active',500000)")
            for sid, name, amount in [('sub1', '云盘会员', 3000), ('sub2', '视频会员', 2500)]:
                self.db.execute('INSERT OR IGNORE INTO subscriptions VALUES(?,?,?,?,?)', (sid, name, amount, (now()+timedelta(days=3)).date().isoformat(), 'active'))
            # Conservative migration: aggregate position uses latest purchase time.
            for h in self.db.execute('SELECT product FROM holdings').fetchall():
                p = next(p for p in self.PRODUCTS if p['id'] == h['product'])
                at = self.db.execute("SELECT MAX(at) FROM ledger WHERE kind='invest' AND name=?", (p['name'],)).fetchone()[0] or now().isoformat()
                days = p.get('holding_days',{'p1': 0, 'p2': 30, 'p3': 90}.get(p['id'],0))
                self.db.execute('INSERT OR IGNORE INTO position_unlock VALUES(?,?)', (p['id'], (datetime.fromisoformat(at)+timedelta(days=days)).isoformat()))
        from merchant_controls import initialize
        initialize(self)

    def transfer_intent(self, payload):
        contact=next((c for c in self.CONTACTS if c['id']==payload.get('target')),None)
        familiar=bool(contact and contact['id'] in ('c1','c2','c3'))
        large=self.daily()+payload.get('amount',0)>100000
        return {'relationship':'familiar' if familiar else 'stranger',
                'label':'转给熟人' if familiar else '转给陌生人',
                'large':large,'large_label':'大额转账（日累计超过1,000元）' if large else '',
                'basis':'预置模拟熟人记录' if familiar else '新增收款人，关系与账户归属未经核验',
                'warning':'请通过可靠渠道核对收款人及用途；新增联系人不等于可信收款人。' if not familiar else '熟人身份不代表交易无风险，请核对收款账户与金额。'}

    def level(self, payload):
        kind = payload['kind']
        if kind in ('merchant_block','merchant_unblock','subscription_charge'):return 'red'
        if kind=='transfer' and self.transfer_intent(payload)['relationship']=='stranger':
            return 'red'
        if kind in ('schedule_transfer', 'redeem', 'card_loss', 'card_unlock', 'card_limit'):
            return 'red'
        if kind in ('subscription_list', 'subscription_cancel', 'card_apply', 'aa_request'):
            return 'yellow'
        return super().level(payload)

    def public_plan(self, row):
        result = super().public_plan(row)
        from savings_actions import scoped_subscription_plan
        result=scoped_subscription_plan(self,row,result)
        for workflow in self.db.execute("SELECT nodes FROM workflows WHERE session=? AND source='balance-equivalent-condition'",(row['session'],)):
            if any(n.get('plan_id')==row['id'] for n in json.loads(workflow['nodes'])):
                result['editable_fields']=[]
                result['condition_notice']='本次绑定可用余额不少于原指定转账金额，执行前重新核对；变更条件、对象或金额请取消后重新办理。'
                result['details']=result['condition_notice']
                break
        result['label'] = LABELS.get(result['kind'], result['kind'])
        if row['status']=='pending':
            result['level']=self.level(result)
            result['policy_reason']=self.policy_reason(result)
            result['dag'][3]['label']='确认 + 模拟验证码' if result['level']=='red' else '等待明确确认'
        if result['kind'] in ('transfer','schedule_transfer'):
            contact=next((c for c in self.CONTACTS if c['id']==result['target']),None)
            available=self.available_balance()
            cutoff=(now()-timedelta(minutes=10)).isoformat()
            duplicates=self.db.execute("SELECT l.id,l.at FROM ledger l JOIN plans p ON p.id=l.plan_id WHERE l.kind='transfer' AND l.amount=? AND l.at>=? AND l.plan_id!=? AND json_extract(p.payload,'$.target')=? ORDER BY l.at DESC LIMIT 3",(-result['amount'],cutoff,row['id'],result['target'])).fetchall()
            result['transfer_review']={
                'intent':self.transfer_intent(result),
                'checked_at':now().isoformat(),'payer':'模拟储蓄账户 · '+self.db.execute("SELECT name FROM cards WHERE id='card1'").fetchone()['name'],
                'payee':{'name':contact['name'],'alias':contact['alias'],'phone':contact['phone'][:3]+'****'+contact['phone'][-4:],'tail':contact['tail']} if contact else None,
                'available':available,'daily_out':self.daily(),'threshold':100000,
                'after_transfer':available-result['amount'] if result['kind']=='transfer' and row['status']=='pending' else None,
                'daily_after':self.daily()+result['amount'] if result['kind']=='transfer' and row['status']=='pending' else None,
                'duplicate_matches':[dict(x) for x in duplicates] if row['status']=='pending' else [],
                'fee':0,'scheduled':result['kind']=='schedule_transfer',
                'note':'当前账本快照，执行前重新检查；预约不冻结资金，到期可能因余额不足受阻。' if result['kind']=='schedule_transfer' else '当前账本快照，非扣款结果；执行前会重新核对余额和当日累计。',
            }
        result['dag'][1]['label'] = '检查业务条件与可用额度'
        if result['kind'] in ('merchant_block','merchant_unblock','subscription_charge'):
            result.pop('authorization_session',None)
            snap=result.get('merchant_snapshot',{})
            result['details']='商户：'+snap.get('merchant',{}).get('name','待核对')+'；范围：'+ '、'.join(s['name'] for s in snap.get('protocols',[]))+'。仅本地模拟，不影响历史扣费。'+('本次将实际扣除模拟余额，需确认及验证码。' if result['kind']=='subscription_charge' else '阻止不等于取消订阅；解除阻止不会恢复已取消协议。')
        result['dag'][-1]['label'] = '写入业务状态与回执' if row['status'] in ('pending', 'executed') else '未执行'
        if result['kind']=='aa_request':
            members=result['members']
            names={c['id']:c['name'] for c in self.CONTACTS}
            result['details']='；'.join(f'{names[c]} ¥{money(result["amount"]//len(members)+(i<result["amount"]%len(members)))}' for i,c in enumerate(members))
        if result['kind']=='schedule_transfer':
            result['details']='预约时间（北京时间）：'+result['due']+'；需要本次强验证授权，到期自动执行。'
        if result['kind']=='redeem':
            product=next(p for p in self.PRODUCTS if p['id']==result['target'])
            result['details']=f"确认后持仓转入待结算，模拟T+{product['settlement_days']}自然日到账；到账前可取消恢复持仓。"
        if result['kind']=='invest':
            product=next(p for p in self.PRODUCTS if p['id']==result['target'])
            result['details']=(f"{product['category']} · 产品风险 R{product['risk']}。最低持有 {product['holding_days']} 天，满足持有期后申请赎回，模拟 T+{product['settlement_days']} 自然日到账（服务需运行）。"
                f"申购前可用余额 ¥{money(self.available_balance())}；"+
                (f"本次申购后预计可用 ¥{money(self.available_balance()-result['amount'])}（尚未扣款）。" if row['status']=='pending' else '以账本实际余额为准。')+
                f"{product['fee_note']}。虚构产品，不保本；仅记录本金，不计算收益。追加申购会重新计算整笔持仓的持有期。")
        result['editable_fields'] = {
            'transfer':['target','amount'], 'schedule_transfer':['target','amount','due'],
            'invest':['target','amount'], 'redeem':['target','amount'], 'card_limit':['amount']
        }.get(result['kind'],[]) if row['status']=='pending' else []
        if result.get('condition_notice'):result['editable_fields']=[]
        result['outcome_label']='待你确认'
        if row['status']=='executed':
            result['outcome_label']={'transfer':'模拟转账已记账','invest':'模拟申购已记账','schedule_transfer':'预约已创建，尚未转账','redeem':'赎回已受理，等待结算','aa_request':'收款单已创建，等待付款','subscription_list':'订阅查询完成'}.get(result['kind'],'模拟业务已完成')
            if result['result'].get('job_id'):
                job=self.db.execute('SELECT status FROM jobs WHERE id=?',(result['result']['job_id'],)).fetchone()
                if job:
                    result['outcome_label']={'completed':'模拟转账已记账' if result['kind']=='schedule_transfer' else '模拟赎回已到账','cancelled':'后续任务已取消','blocked':'后续任务受阻，尚未到账','expired':'预约已过期，未转账'}.get(job[0],result['outcome_label'])
        return result

    def policy_reason(self, payload):
        if payload['kind'] in ('merchant_block','merchant_unblock','subscription_charge'):
            return '商户扣款控制变更或演示资金扣款均采用红色策略，需单独明确确认及绑定本方案的模拟验证码；执行前重新检查商户、协议和授权范围。'
        if payload['kind']=='transfer' and self.transfer_intent(payload)['relationship']=='stranger':
            return '收款人关系未经核验，按陌生人转账处理；无论金额大小均需确认及模拟验证码。大额规则仍适用。'
        reasons={
            'schedule_transfer':'预约授权允许未来自动转账，无论金额大小均须模拟强验证；到期仍会检查账户状态与余额。',
            'invest':'理财申购涉及资金与产品风险，无论金额大小均须模拟强验证，并检查风险适配。',
            'redeem':'赎回会改变持仓并创建结算任务，本原型采用更严格的红色验证策略。',
            'card_loss':'挂失会改变卡片使用状态，须模拟强验证。',
            'card_unlock':'解挂会恢复卡片使用状态，须模拟强验证。',
            'card_limit':'调整交易限额会改变卡片使用约束，本原型采用红色验证策略。',
            'subscription_list':'为保护用户授权，订阅查询需用户明确确认。',
            'subscription_cancel':'取消本地代扣协议需用户明确确认，不影响历史扣费。',
            'card_apply':'申请模拟银行卡需用户明确确认。',
            'aa_request':'创建应收单需用户明确确认，不会自动扣款或增加余额。'
        }
        return reasons.get(payload['kind']) or super().policy_reason(payload)

    def validate_operation(self, p):
        kind = p.get('kind')
        if kind in ('merchant_block','merchant_unblock','subscription_charge'):
            from merchant_controls import validate
            return validate(self,p)
        if kind in ('transfer', 'invest'):
            return super().validate_operation(p)
        if kind not in LABELS or type(p.get('amount')) is not int or not 0 <= p['amount'] <= 100000000:
            return '业务类型或金额不合法。'
        if kind in ('subscription_list', 'subscription_cancel', 'card_apply', 'card_loss', 'card_unlock') and p['amount'] != 0:
            return '该操作不接受资金金额。'
        if kind == 'schedule_transfer':
            problem = super().validate_operation({**p, 'kind': 'transfer'})
            if problem:
                return problem
            try:
                due = datetime.fromisoformat(p['due'])
                if due.tzinfo is None or due.utcoffset()!=timedelta(hours=8) or not now() < due <= now()+timedelta(days=30):
                    return '预约时间须为未来30天内的北京时间。'
            except (KeyError, TypeError, ValueError):
                return '预约时间不合法。'
        if kind == 'redeem':
            product = next((x for x in self.PRODUCTS if x['id'] == p.get('target')), None)
            holding = self.db.execute('SELECT amount FROM holdings WHERE product=?', (p.get('target'),)).fetchone()
            if not product or p.get('name') != product['name'] or p['amount'] <= 0 or not holding or holding[0] < p['amount']:
                return '可赎回持仓不足或产品不合法。'
            unlock = self.db.execute('SELECT at FROM position_unlock WHERE product=?', (p['target'],)).fetchone()
            if not unlock or now().isoformat() < unlock[0]:
                return '该持仓尚未满足持有期，暂不可赎回。'
        if kind == 'subscription_cancel':
            sub = self.db.execute('SELECT * FROM subscriptions WHERE id=?', (p.get('target'),)).fetchone()
            if not sub or sub['name'] != p.get('name') or sub['status'] != 'active':
                return '订阅不存在或已取消。'
            snapshot=p.get('subscription_snapshot')
            if snapshot and any(sub[k]!=snapshot.get(k) for k in ('id','name','amount','next_due','status')):
                return '订阅信息已变化，请重新查询并确认。'
        if kind in ('card_loss', 'card_unlock', 'card_limit'):
            card = self.db.execute('SELECT * FROM cards WHERE id=?', (p.get('target'),)).fetchone()
            if not card or card['name'] != p.get('name'):
                return '卡片不存在。'
            expected = 'lost' if kind == 'card_unlock' else 'active'
            if card['status'] != expected:
                return '卡片当前状态不支持该操作。'
            if kind == 'card_limit' and not 10000 <= p['amount'] <= 5000000:
                return '交易限额须为100至50000元。'
        if kind == 'card_apply' and self.db.execute("SELECT COUNT(*) FROM cards WHERE id!='card1'").fetchone()[0] >= 3:
            return '演示账户最多申请3张银行卡。'
        if kind == 'aa_request':
            members = p.get('members')
            if not isinstance(members, list) or not 2 <= len(members) <= 3 or len(set(members)) != len(members) or any(x not in {c['id'] for c in self.CONTACTS} for x in members):
                return 'AA收款需要2至3名不同的已登记联系人。'
            if p['amount'] < len(members):
                return 'AA总金额至少应能让每人分摊1分钱。'
        return None

    def execute_operation(self, p, pid):
        kind = p['kind']
        if kind in ('merchant_block','merchant_unblock','subscription_charge'):
            from merchant_controls import execute
            return execute(self,p,pid)
        if kind in ('transfer', 'invest'):
            result = super().execute_operation(p, pid)
            if kind == 'invest':
                product=next(product for product in self.PRODUCTS if product['id']==p['target'])
                days = product.get('holding_days',{'p1': 0, 'p2': 30, 'p3': 90}.get(p['target'],0))
                self.db.execute('INSERT OR REPLACE INTO position_unlock VALUES(?,?)', (p['target'], (now()+timedelta(days=days)).isoformat()))
            return result
        result = {'receipt': 'SIM-'+secrets.token_hex(6).upper(), 'at': now().isoformat(), 'amount': p['amount'], 'name': p['name'], 'balance': self.account()['balance']}
        if kind in ('schedule_transfer', 'redeem'):
            job_id = 'JOB-'+secrets.token_hex(5)
            from settlement_rules import arrival
            due = p['due'] if kind == 'schedule_transfer' else arrival(next(product for product in self.PRODUCTS if product['id']==p['target']),now()).isoformat()
            if kind == 'redeem':
                self.db.execute('UPDATE holdings SET amount=amount-? WHERE product=?', (p['amount'], p['target']))
            session = self.db.execute('SELECT session FROM plans WHERE id=?', (pid,)).fetchone()[0]
            self.db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,NULL,?)', (job_id, session, kind, dumps(p), due, 'scheduled', pid))
            if kind=='redeem':
                from redemption_tracking import record
                record(self,job_id)
            result.update(job_id=job_id, due=due)
            result['summary'] = f'已创建模拟{"预约转账" if kind == "schedule_transfer" else "赎回结算"}任务 {job_id}，预计 {due[:19]}（北京时间）处理。' + ('尚未扣款；到期将按本次授权执行并重新检查账户。' if kind == 'schedule_transfer' else '持仓已转为待结算，预计时间按产品模拟自然日规则计算；到账前余额不增加。')
        elif kind == 'subscription_list':
            from merchant_controls import ensure_mappings,insights
            ensure_mappings(self)
            subscriptions = [dict(r) for r in self.db.execute('SELECT * FROM subscriptions')]
            for s in subscriptions:s['charge_insights']=insights(self,s['id'])
            candidates = [dict(r) for r in self.db.execute("SELECT name,COUNT(*) occurrences,MIN(-amount) minimum,MAX(-amount) maximum FROM ledger WHERE kind='expense' GROUP BY name HAVING COUNT(DISTINCT substr(at,1,7)) >= 2 AND MAX(-amount)<=MIN(-amount)*1.1")]
            result['subscriptions'] = subscriptions
            result['candidates'] = candidates
            due_soon=[s['name'] for s in subscriptions if s['status']=='active' and 0 <= (datetime.fromisoformat(s['next_due']).date()-now().date()).days <= 3]
            result['renewal_reminders']=due_soon
            result['summary'] = '已确认查询模拟代扣协议：\n' + '\n'.join(f'{s["name"]}：¥{money(s["amount"])}，{"有效" if s["status"]=="active" else "已取消"}，下次 {s["next_due"]}' for s in subscriptions) + f'\n另识别 {len(candidates)} 个跨月金额相近的重复扣费候选，需人工核对，不会自动取消。'
            if due_soon:
                result['summary']+='\n未来3天续费提醒：'+'、'.join(due_soon)+'（仅页面提醒，不发送外部通知）。'
            for s in subscriptions:
                for warning in s['charge_insights']['warnings']:result['summary']+='\n'+s['name']+'：'+warning
        elif kind == 'subscription_cancel':
            self.db.execute("UPDATE subscriptions SET status='cancelled' WHERE id=?", (p['target'],))
            result['summary'] = f'已取消本地模拟代扣协议「{p["name"]}」。未向真实商户发送请求，不退还历史扣费。'
        elif kind == 'card_apply':
            card_id = 'virtual-'+secrets.token_hex(3)
            self.db.execute('INSERT INTO cards VALUES(?,?,?,?)', (card_id, '模拟银行卡 '+card_id[-4:], 'active', 100000))
            result['summary'] = f'模拟银行卡已创建，内部编号 {card_id}。不生成可支付的真实卡号。'
        elif kind in ('card_loss', 'card_unlock'):
            self.db.execute('UPDATE cards SET status=? WHERE id=?', ('lost' if kind=='card_loss' else 'active', p['target']))
            result['summary'] = f'{p["name"]}模拟{ "挂失" if kind == "card_loss" else "解挂"}完成。'
        elif kind == 'card_limit':
            self.db.execute('UPDATE cards SET spending_limit=? WHERE id=?', (p['amount'], p['target']))
            result['summary'] = f'{p["name"]}的本地模拟交易限额已设置为 ¥{money(p["amount"])}；尚未接入银行卡交易授权系统。'
        elif kind == 'aa_request':
            n = len(p['members'])
            shares = [{'contact': member, 'amount': p['amount']//n+(i<p['amount']%n), 'status':'awaiting_payment'} for i, member in enumerate(p['members'])]
            self.db.execute('INSERT INTO aa_requests VALUES(?,?,?)', (result['receipt'], dumps(shares), now().isoformat()))
            result['shares'] = shares
            names = {c['id']:c['name'] for c in self.CONTACTS}
            result['summary'] = '已建立模拟AA收款单：'+ '；'.join(f'{names[s["contact"]]} ¥{money(s["amount"])}' for s in shares) + '。只记录应收，未发送收款消息，也未计入余额。'
        self.db.execute('UPDATE account SET failures=0 WHERE id=1')
        return result

    def tick(self):
        """Durable due-job executor; callable repeatedly and safe across threads."""
        with self.lock, self.db:
            jobs = self.db.execute("SELECT * FROM jobs WHERE status='scheduled' AND due<=? ORDER BY due", (now().isoformat(),)).fetchall()
            for job in jobs:
                p = json.loads(job['payload'])
                if job['kind']=='redeem' and self.db.execute("SELECT 1 FROM ledger WHERE plan_id=? AND kind='redeem'",(job['id'],)).fetchone():
                    self.db.execute("UPDATE jobs SET status='blocked',result=? WHERE id=?",(dumps({'reason':'已存在入账凭证，停止再次结算，请核对账本。'}),job['id']))
                    self.audit('JOB_SETTLEMENT_INCONSISTENT',{'job_id':job['id'],'action':'stopped; no additional credit'})
                    from redemption_tracking import record
                    record(self,job['id'])
                    continue
                if self.account()['locked']:
                    self.db.execute("UPDATE jobs SET status='blocked',result=? WHERE id=?", (dumps({'reason':'账户安全锁定，请取消后重新授权'}), job['id']))
                    self.audit('JOB_BLOCKED', {'job_id':job['id'], 'reason':'locked'})
                    if job['kind']=='redeem':
                        from redemption_tracking import record
                        record(self,job['id'])
                    continue
                if job['kind'] == 'schedule_transfer':
                    if now() > datetime.fromisoformat(job['due'])+timedelta(hours=24):
                        self.db.execute("UPDATE jobs SET status='expired',result=? WHERE id=?", (dumps({'reason':'超过预约时间24小时，需要重新授权'}),job['id']))
                        self.audit('JOB_EXPIRED', {'job_id':job['id']})
                        continue
                    p['kind'] = 'transfer'
                    problem = super().validate_operation(p)
                    if problem:
                        self.db.execute("UPDATE jobs SET status='blocked',result=? WHERE id=?", (dumps({'reason':problem}),job['id']))
                        self.audit('JOB_BLOCKED', {'job_id':job['id'], 'reason':problem})
                        continue
                    # Every schedule required red verification when created.
                    self.audit('SCHEDULE_POLICY_RECHECK', {'job_id':job['id'], 'daily_before':self.daily(), 'level':self.level(p), 'authorization':'red task-bound schedule mandate'})
                    result = super().execute_operation(p, job['id'])
                else:
                    receipt = 'SIM-'+secrets.token_hex(6).upper()
                    self.db.execute('UPDATE account SET balance=balance+? WHERE id=1', (p['amount'],))
                    self.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)', (receipt, now().isoformat(), 'redeem', p['name'], '理财赎回', p['amount'], job['id']))
                    result = {'receipt':receipt, 'amount':p['amount'], 'summary':'模拟赎回本金到账，不生成虚构收益。'}
                self.db.execute("UPDATE jobs SET status='completed',result=? WHERE id=?", (dumps(result),job['id']))
                self.audit('JOB_COMPLETED', {'job_id':job['id'], 'result':result})
                if job['kind']=='redeem':
                    from redemption_tracking import record
                    record(self,job['id'])

    def cancel_job(self, session, jid):
        with self.lock, self.db:
            job = self.db.execute('SELECT * FROM jobs WHERE id=? AND session=?', (jid,session)).fetchone()
            if not job or job['status'] not in ('scheduled', 'blocked'):
                raise BankError('任务不属于本会话或已经结束。')
            if job['kind']=='redeem':
                if self.db.execute("SELECT 1 FROM ledger WHERE plan_id=? AND kind='redeem'",(jid,)).fetchone():
                    raise BankError('已有入账凭证，不能撤销并恢复持仓；请核对到账状态。')
                p=json.loads(job['payload'])
                self.db.execute('UPDATE holdings SET amount=amount+? WHERE product=?', (p['amount'],p['target']))
            self.db.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (jid,))
            if job['kind']=='redeem':
                from redemption_tracking import record
                record(self,jid)
            self.audit('JOB_CANCELLED', {'job_id':jid})
            return {'message':'已取消未执行的预约；如为待结算赎回，持仓已恢复。'}

    def report(self, start, end):
        try:
            lo, hi = datetime.strptime(start, '%Y-%m-%d'), datetime.strptime(end, '%Y-%m-%d')
            if lo > hi or (hi-lo).days > 366:
                raise ValueError()
        except (TypeError, ValueError):
            raise BankError('报告日期须有效，起止顺序正确，跨度不超过366天。')
        with self.lock, self.db:
            rows=[dict(r) for r in self.db.execute("SELECT * FROM ledger WHERE kind!='opening' AND substr(at,1,10) BETWEEN ? AND ? ORDER BY at DESC",(start,end))]
            categories, monthly = {}, {}
            for r in rows:
                if r['kind']=='expense':
                    categories[r['category']]=categories.get(r['category'],0)-r['amount']
                    monthly[r['at'][:7]]=monthly.get(r['at'][:7],0)-r['amount']
            result={'start':start,'end':end,'transactions':rows,'categories':categories,'monthly':monthly,'expense':sum(categories.values()),'anomalies':[r for r in rows if r['kind']=='expense' and r['amount']<=-300000]}
            self.audit('REPORT_GENERATED', {'start':start,'end':end,'expense':result['expense'],'rows':len(rows)})
            return {'message':f'{start} 至 {end}：消费 ¥{money(result["expense"])}，{len(rows)} 笔非期初流水，{len(result["anomalies"])} 笔大额消费提示。数据范围没有记录的月份不补造数据。','report':result,'view':'bills'}

    def snapshot(self, session=None):
        with self.lock:
            result=super().snapshot()
            result['cards']=[dict(r) for r in self.db.execute('SELECT * FROM cards')]
            result['jobs']=[{**dict(r),'payload':json.loads(r['payload']),'result':json.loads(r['result']) if r['result'] else None} for r in self.db.execute('SELECT * FROM jobs WHERE session=? ORDER BY due DESC LIMIT 30',(session or '',))]
            result['workflows']=[{**dict(r),'nodes':json.loads(r['nodes'])} for r in self.db.execute('SELECT * FROM workflows WHERE session=? ORDER BY created DESC LIMIT 10',(session or '',))]
            result['aa_requests']=[{**dict(r),'payload':json.loads(r['payload'])} for r in self.db.execute('SELECT * FROM aa_requests ORDER BY created DESC LIMIT 10')]
            pending=self.db.execute("SELECT * FROM plans WHERE session=? AND status='pending' AND expires>? ORDER BY created DESC LIMIT 1", (session or '',now().isoformat())).fetchone()
            result['pending_plan']=self.public_plan(pending) if pending else None
            result['version']='0.2'
            # Read-only entry reminders; subscription details still require yellow consent.
            today=now().date()
            start=(today-timedelta(days=29)).isoformat()
            end=today.isoformat()
            review_count=self.db.execute("SELECT COUNT(*) FROM ledger WHERE kind='expense' AND amount<=-300000 AND substr(at,1,10) BETWEEN ? AND ?",(start,end)).fetchone()[0]
            renewal_count=self.db.execute("SELECT COUNT(*) FROM subscriptions WHERE status='active' AND next_due BETWEEN ? AND ?",(end,(today+timedelta(days=3)).isoformat())).fetchone()[0]
            result['entry_reminders']={'bill_count':review_count,'subscription_count':renewal_count,'start':start,'end':end,'renewal_days':3}
            from merchant_controls import insights
            mapped=self.db.execute("SELECT s.id FROM subscriptions s JOIN subscription_merchants sm ON sm.subscription_id=s.id WHERE s.status='active'").fetchall()
            result['entry_reminders']['fee_change_count']=sum(bool(insights(self,s['id'])['warnings']) for s in mapped)
            return result

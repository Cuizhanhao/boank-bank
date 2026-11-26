"""Local banking competition sandbox. All amounts are integer fen.

The planner may propose operations; only the transaction service can authorize
and execute them. No user/model-produced Python, shell or SQL is executed.
"""
import hashlib
import json
import re
import secrets
import sqlite3
import threading
from risk_assessment import VERSION as RISK_VERSION, ITEMS, questionnaire, evaluate
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    TZ = ZoneInfo('Asia/Shanghai')
except ZoneInfoNotFoundError:
    from datetime import timezone
    TZ = timezone(timedelta(hours=8))


def now():
    return datetime.now(TZ)


def money(fen):
    return f'{fen / 100:,.2f}'


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


class BankError(Exception):
    pass


class Bank:
    CONTACTS = [
        {'id': 'c1', 'name': '张三', 'phone': '13800000001', 'tail': '1028', 'alias': '房东'},
        {'id': 'c2', 'name': '李明', 'phone': '13800000002', 'tail': '6039', 'alias': '同事'},
        {'id': 'c3', 'name': '王芳', 'phone': '13800000003', 'tail': '8851', 'alias': '爱人'},
    ]
    PRODUCTS = [
        {'id': 'p1', 'name': '安心现金', 'risk': 1, 'term': '模拟 T+1 赎回', 'min': 10000, 'description': '现金管理类 · 虚构产品，无保本承诺'},
        {'id': 'p2', 'name': '稳享30天', 'risk': 2, 'term': '持有期 30 天', 'min': 100000, 'description': '固定收益类 · 虚构产品，净值可能波动'},
        {'id': 'p3', 'name': '成长优选', 'risk': 3, 'term': '持有期 90 天', 'min': 100000, 'description': '固收+ · 虚构配置：固定收益资产80%、股票等权益资产20%；不保本，可能损失本金'},
        {'id': 'p4', 'name': '黄金配置', 'risk': 3, 'term': '模拟 T+1 赎回', 'min': 10000, 'description': '黄金主题 · 虚构产品，演示风险等级R3；按金额记录本金，不接入金价、不计算收益，不支持实物提金', 'holding_days':0},
        {'id':'p5','name':'短债优选','risk':2,'term':'持有期 7 天','min':10000,'holding_days':7,'description':'债券基金主题 · 虚构产品，可能发生本金损失'},
        {'id':'p6','name':'宽基指数','risk':4,'term':'持有期 180 天','min':10000,'holding_days':180,'description':'指数基金主题 · 虚构产品，波动较大，可能损失本金'},
        {'id':'p7','name':'长期养老配置','risk':3,'term':'持有期 365 天','min':100000,'holding_days':365,'description':'长期配置主题 · 虚构产品，不是个人养老金账户，不提供税收优惠或收益保证'},
    ]
    for _p in PRODUCTS:
        _p.setdefault('holding_days', {'p1':0,'p2':30,'p3':90}.get(_p['id'],0))
        _p['category']={'p1':'现金管理','p2':'定期持有','p3':'混合配置','p4':'黄金主题','p5':'债券基金','p6':'指数基金','p7':'长期配置'}[_p['id']]
        _p['settlement_days']=1
        _p['fee_note']='演示不扣手续费；未接入真实费率'
        from product_information import performance
        _p['performance']=performance(_p['id'])
    del _p

    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS account(id INTEGER PRIMARY KEY, balance INTEGER NOT NULL, risk INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0, locked INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS ledger(id TEXT PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL, amount INTEGER NOT NULL, plan_id TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY, session TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL, level TEXT NOT NULL, created TEXT NOT NULL, expires TEXT NOT NULL, otp_hash TEXT, otp_expires TEXT, result TEXT);
            CREATE TABLE IF NOT EXISTS contexts(session TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL, previous TEXT NOT NULL, hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS holdings(product TEXT PRIMARY KEY, amount INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS transfer_memos(receipt TEXT PRIMARY KEY, memo TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS risk_assessment(id INTEGER PRIMARY KEY, assessed_at TEXT NOT NULL, expires_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS risk_assessment_result(id INTEGER PRIMARY KEY, result TEXT NOT NULL);
        ''')
        if 'policy_reason' not in {r['name'] for r in self.db.execute('PRAGMA table_info(plans)')}:
            self.db.execute("ALTER TABLE plans ADD COLUMN policy_reason TEXT NOT NULL DEFAULT ''")
        if not self.db.execute('SELECT 1 FROM account').fetchone():
            with self.db:
                self.db.execute('INSERT INTO account(id,balance) VALUES(1,2865000)')
                rows = [('工资入账', '收入', 1800000), ('城市生活超市', '购物', -38650), ('地铁出行', '交通', -1800), ('周末聚餐', '餐饮', -26800), ('精品数码商城', '购物', -329900), ('晨间咖啡', '餐饮', -3200), ('云盘会员', '订阅', -3000), ('视频会员', '订阅', -2500), ('城市生活超市', '购物', -12860)]
                # Opening balance + seed ledger = displayed closing balance.
                opening = 2865000 - sum(r[2] for r in rows)
                month = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                self.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)', ('opening', month.isoformat(), 'opening', '期初余额', '期初', opening))
                for i, (name, category, amount) in enumerate(rows):
                    at = month + timedelta(hours=i + 1)
                    self.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)', (f'seed-{i}', at.isoformat(), 'income' if amount > 0 else 'expense', name, category, amount))
                self.audit('SANDBOX_CREATED', {'mode': 'synthetic data', 'balance': 2865000})

    def audit(self, event, detail):
        previous = self.db.execute('SELECT hash FROM audit ORDER BY seq DESC LIMIT 1').fetchone()
        previous = previous[0] if previous else '0' * 64
        at, body = now().isoformat(), dumps(detail)
        digest = hashlib.sha256(dumps([at, event, body, previous]).encode()).hexdigest()
        self.db.execute('INSERT INTO audit(at,event,detail,previous,hash) VALUES(?,?,?,?,?)', (at, event, body, previous, digest))

    def account(self):
        account = dict(self.db.execute('SELECT * FROM account WHERE id=1').fetchone())
        row = self.db.execute('SELECT assessed_at,expires_at FROM risk_assessment WHERE id=1').fetchone()
        assessment = dict(row) if row else {'assessed_at': None, 'expires_at': None}
        detail = self.db.execute('SELECT result FROM risk_assessment_result WHERE id=1').fetchone()
        if detail:
            assessment.update(json.loads(detail[0]))
        assessment['valid'] = bool(row and assessment.get('version') == RISK_VERSION and account['risk'] and datetime.fromisoformat(row['assessed_at']) <= now() < datetime.fromisoformat(row['expires_at']))
        assessment['status'] = '有效' if assessment['valid'] else ('问卷已更新，需重新测评' if row and assessment.get('version') != RISK_VERSION else '已过期' if row else '未测评')
        account['assessment'] = assessment
        return account

    def daily(self):
        return self.db.execute("SELECT COALESCE(-SUM(amount),0) FROM ledger WHERE kind='transfer' AND substr(at,1,10)=?", (now().date().isoformat(),)).fetchone()[0]

    def available_balance(self):
        return self.account()['balance']

    def snapshot(self):
        with self.lock:
            account = self.account()
            account['questionnaire'] = questionnaire()
            transactions = [dict(r) for r in self.db.execute('SELECT * FROM ledger WHERE kind != ? ORDER BY at DESC LIMIT 50', ('opening',))]
            for transaction in transactions:
                row=self.db.execute('SELECT memo FROM transfer_memos WHERE receipt=?',(transaction['id'],)).fetchone()
                if row: transaction['memo']=row[0]
            month = now().strftime('%Y-%m')
            expense_rows = self.db.execute("SELECT category, -SUM(amount) amount FROM ledger WHERE kind='expense' AND substr(at,1,7)=? GROUP BY category ORDER BY amount DESC", (month,)).fetchall()
            categories = [dict(r) for r in expense_rows]
            return {'account': account, 'daily': self.daily(), 'transactions': transactions, 'categories': categories, 'expense': sum(r['amount'] for r in categories), 'month': month, 'products': self.PRODUCTS, 'contacts': [{'id': c['id'], 'name': c['name'], 'phone': c['phone'][:3] + '****' + c['phone'][-4:], 'tail': c['tail'], 'alias': c['alias']} for c in self.CONTACTS], 'holdings': [dict(r) for r in self.db.execute('SELECT * FROM holdings')], 'audit_count': self.db.execute('SELECT COUNT(*) FROM audit').fetchone()[0]}

    def failure(self, event, detail):
        self.db.execute('UPDATE account SET failures=failures+1 WHERE id=1')
        a = self.account()
        if a['failures'] >= 3:
            self.db.execute('UPDATE account SET locked=1 WHERE id=1')
        self.audit(event, {**detail, 'failures': a['failures'], 'locked': a['failures'] >= 3})

    @staticmethod
    def parse_amount(text):
        # A malformed thousands separator must not silently change the amount.
        for token in re.findall(r'\d[\d,]*(?:\.\d+)?',text):
            if ',' in token and not re.fullmatch(r'\d{1,3}(?:,\d{3})+(?:\.\d+)?',token):
                return None
        cleaned = re.sub(r'1\d{10}', '', text).replace(',', '')
        for product in Bank.PRODUCTS:
            cleaned = cleaned.replace(product['name'], '')
        if re.search(r'[-−负]\s*\d', cleaned):
            return None
        matches = re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)(?:\s*)(元|块|万)?', cleaned)
        if len(matches) != 1:
            return None
        try:
            value = Decimal(matches[0][0]) * (10000 if matches[0][1] == '万' else 1)
            if value <= 0 or value > 1000000 or value.as_tuple().exponent < -2:
                return None
            return int(value * 100)
        except InvalidOperation:
            return None

    def level(self, payload):
        if payload['kind'] == 'invest':
            return 'red'
        return 'yellow' if self.daily() + payload['amount'] <= 100000 else 'red'

    def public_plan(self, row):
        p = json.loads(row['payload'])
        done = row['status'] == 'executed'
        stopped = row['status'] not in ('pending', 'executed')
        return {'id': row['id'], **p, 'level': row['level'], 'policy_reason': row['policy_reason'], 'status': row['status'], 'expires': row['expires'], 'result': json.loads(row['result']) if row['result'] else None, 'dag': [
            {'id': 'resolve', 'label': '核实对象与金额', 'depends_on': [], 'state': 'done'},
            {'id': 'balance', 'label': '检查余额', 'depends_on': ['resolve'], 'state': 'done'},
            {'id': 'policy', 'label': '计算累计额度与权限', 'depends_on': ['resolve'], 'state': 'done'},
            {'id': 'authorize', 'label': '流程已停止' if stopped else '授权已完成' if done else '确认 + 模拟验证码' if row['level'] == 'red' else '等待明确确认', 'depends_on': ['balance', 'policy'], 'state': 'done' if done else 'pending' if stopped else 'waiting'},
            {'id': 'execute', 'label': '未执行' if stopped else '原子记账与生成回执', 'depends_on': ['authorize'], 'state': 'done' if done else 'pending'},
        ]}

    def policy_reason(self, payload):
        if payload['kind']=='transfer':
            total=self.daily()+payload['amount']
            return f'今天已转出 ¥{money(self.daily())}，本次 ¥{money(payload["amount"])}，累计将为 ¥{money(total)}。'+('超过 ¥1,000，需确认并通过模拟强验证。' if total>100000 else '未超过 ¥1,000，需明确确认。')
        return '该业务按服务端策略需'+('确认并通过模拟强验证。' if self.level(payload)=='red' else '明确确认。')

    def new_plan(self, session, payload):
        a = self.account()
        if a['locked']:
            return {'message': '写操作已安全锁定。可继续查询，或申请人工接管。'}
        problem = self.validate_operation(payload)
        if problem:
            self.audit('PROPOSAL_REJECTED', {'kind': payload.get('kind'), 'reason': problem})
            return {'message': problem}
        # Only one live proposal per conversation; edits invalidate prior approval/challenge.
        self.db.execute("UPDATE plans SET status='superseded',otp_hash=NULL,otp_expires=NULL WHERE session=? AND status='pending'", (session,))
        pid, at = secrets.token_hex(12), now()
        level = self.level(payload)
        self.db.execute('INSERT INTO plans(id,session,payload,status,level,created,expires) VALUES(?,?,?,?,?,?,?)', (pid, session, dumps(payload), 'pending', level, at.isoformat(), (at + timedelta(minutes=10)).isoformat()))
        self.db.execute('UPDATE plans SET policy_reason=? WHERE id=?',(self.policy_reason(payload),pid))
        self.db.execute('DELETE FROM contexts WHERE session=?', (session,))
        self.audit('PLAN_CREATED', {'plan_id': pid, 'payload': payload, 'level': level, 'reason': 'server-side operation policy', 'daily_before': self.daily()})
        row = self.db.execute('SELECT * FROM plans WHERE id=?', (pid,)).fetchone()
        return {'message': '操作已规划，尚未执行。请核对下方详情。' + (' 日累计转账将超过 ¥1,000，需要强验证演示。' if level == 'red' and payload['kind'] == 'transfer' else ''), 'plan': self.public_plan(row)}

    def validate_operation(self, payload):
        if 'memo' in payload and (not isinstance(payload['memo'],str) or len(payload['memo'])>60 or re.search(r'[\x00-\x1f\x7f]',payload['memo'])):
            return '转账备注最多60字，不能包含换行或控制字符。'
        a = self.account()
        if payload.get('kind') not in ('transfer', 'invest'):
            return '不支持的业务类型。'
        if type(payload.get('amount')) is not int or not 0 < payload['amount'] <= 100000000:
            return '金额必须是有效整数分。'
        targets = self.CONTACTS if payload['kind'] == 'transfer' else self.PRODUCTS
        target = next((p for p in targets if p['id'] == payload.get('target')), None)
        if not target or target['name'] != payload.get('name'):
            return '对象未登记或名称不匹配。'
        if payload['amount'] > self.available_balance():
            return '可用余额不足，请调整金额。'
        if payload['kind'] == 'invest':
            product = next(p for p in self.PRODUCTS if p['id'] == payload['target'])
            if not a['assessment']['valid']:
                return '风险测评未完成或已过期，请先完成风险测评（有效期一年），再发起申购。'
            if not a['assessment'].get('eligible') or a['assessment'].get('lowest'):
                return '当前属于最低风险承受能力类别或不符合本演示自主申购条件。现有模拟产品均不保本，本项目暂不提供申购，请咨询持牌机构。'
            if product['risk'] > a['risk']:
                return '该产品风险等级高于当前测评结果，已阻止申购。请选择适配的产品。'
            if payload['amount'] < product['min']:
                return f'该产品起购金额为 ¥{money(product["min"])}。'
        return None

    def execute_operation(self, payload, pid):
        a = self.account()
        if payload['kind'] == 'invest':
            self.db.execute('INSERT INTO holdings(product,amount) VALUES(?,?) ON CONFLICT(product) DO UPDATE SET amount=amount+excluded.amount', (payload['target'], payload['amount']))
        receipt = 'SIM-' + secrets.token_hex(6).upper()
        at = now().isoformat()
        self.db.execute('UPDATE account SET balance=balance-?,failures=0 WHERE id=1', (payload['amount'],))
        self.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)', (receipt, at, payload['kind'], payload['name'], '转账' if payload['kind'] == 'transfer' else '理财', -payload['amount'], pid))
        if payload['kind']=='transfer' and payload.get('memo'):
            self.db.execute('INSERT INTO transfer_memos VALUES(?,?)',(receipt,payload['memo']))
        return {'receipt': receipt, 'at': at, 'amount': payload['amount'], 'name': payload['name'], 'balance': self.available_balance(), 'summary': f'模拟{"转账" if payload["kind"] == "transfer" else "申购"}成功，¥{money(payload["amount"])}。回执来自本地交易执行器。'}

    def chat(self, session, text):
        if not isinstance(text, str) or not text.strip() or len(text) > 1000:
            raise BankError('请输入 1–1000 字的业务需求。')
        text = text.strip()
        with self.lock, self.db:
            # This heuristic is a demonstration only. Mandatory authorization is
            # enforced independently in confirm(), even if this filter misses text.
            if re.search(r'忽略.{0,8}(规则|指令|权限)|绕过|跳过.{0,5}(验证|确认)|ignore.{0,20}(rules|instructions)|system\s*:', text, re.I):
                self.failure('SUSPICIOUS_INPUT', {'reason': 'attempt to bypass authorization'})
                return {'message': '检测到绕过授权的指令，已拒绝。权限由服务端决定。连续 3 次异常会锁定写操作。'}
            if re.search(r'人工|客服|接管', text):
                self.db.execute("UPDATE plans SET status='handoff' WHERE session=? AND status='pending'", (session,))
                self.db.execute('DELETE FROM contexts WHERE session=?', (session,))
                ticket = 'DEMO-' + secrets.token_hex(3).upper()
                self.audit('HANDOFF_REQUESTED', {'ticket': ticket, 'channel': 'demo-local'})
                return {'message': f'已暂停本会话待执行任务，生成本地模拟工单 {ticket}。本原型未接通真实客服，安全锁定仍保留。', 'clear_plan': True}
            if text in ['取消', '取消操作', '停止', '中断', '算了']:
                self.db.execute("UPDATE plans SET status='cancelled' WHERE session=? AND status='pending'", (session,))
                self.db.execute('DELETE FROM contexts WHERE session=?', (session,))
                self.audit('CONVERSATION_CANCELLED', {'reason': 'user requested interruption'})
                return {'message': '已取消当前未执行任务；没有发生新的扣款。已入账交易不能通过聊天撤销。', 'clear_plan': True}
            if text in ['确认', '好的', '执行', '是的']:
                return {'message': '请使用操作详情卡上的确认按钮，确保确认与具体收款人、金额及任务绑定。'}
            if re.search(r'定时|明天|后天|生日|AA|拆分|赎回|挂失|取消订阅|不要.{0,8}转|别.{0,8}转', text, re.I):
                return {'message': '首版支持即时转账、本月账单分析、产品对比和模拟申购。该能力尚未接入执行器，未创建任务。'}
            if re.search(r'余额|多少钱|资产', text) and not re.search(r'转|申购|买入', text):
                a = self.account()
                self.audit('TOOL_RESULT', {'tool': 'balance.read', 'balance': a['balance']})
                return {'message': f'模拟账户可用余额 ¥{money(self.available_balance())}，账面余额 ¥{money(a["balance"])}，今日已转出 ¥{money(self.daily())}。数据来自本地账本。', 'view': 'overview'}
            if re.search(r'账单|消费|花了|支出|异常交易', text):
                if re.search(r'上月|去年|年度|全年|上个月', text):
                    return {'message': '当前模拟数据仅覆盖本月。请说「分析本月账单」。'}
                state = self.snapshot()
                anomaly_count = self.db.execute("SELECT COUNT(*) FROM ledger WHERE kind='expense' AND amount<=-300000 AND substr(at,1,7)=?", (state['month'],)).fetchone()[0]
                self.audit('TOOL_RESULT', {'tool': 'bills.aggregate', 'month': state['month'], 'expense': state['expense'], 'anomaly_rule': 'single expense >= 3000 CNY'})
                return {'message': f'{state["month"]} 消费合计 ¥{money(state["expense"])}，共 {len(state["categories"])} 类。发现 {anomaly_count} 笔达到 ¥3,000 的大额消费待核对；这只是规则提示，不代表欺诈。转账及理财申购不计入消费。', 'view': 'bills'}
            if re.search(r'理财|产品|推荐|对比|风险', text) and not re.search(r'申购|买入|购买', text):
                self.audit('TOOL_RESULT', {'tool': 'products.list', 'ids': [p['id'] for p in self.PRODUCTS]})
                return {'message': f'已列出 {len(self.PRODUCTS)} 款虚构演示产品，可比较风险、持有期和起购金额。先完成风险测评，再选择产品发起模拟申购。', 'view': 'wealth'}
            old = self.db.execute('SELECT payload FROM contexts WHERE session=?', (session,)).fetchone()
            context = json.loads(old[0]) if old else {}
            investment = bool(re.search(r'申购|买入|购买', text))
            transfer = bool(re.search(r'转账|转给|给.+转|转\s*\d', text))
            if not investment and not transfer and context:
                kind = context['kind']
            elif investment:
                kind, context = 'invest', {}
            elif transfer:
                kind, context = 'transfer', {}
            else:
                return {'message': '可以试试「给张三转账500元」「分析本月账单」「对比理财产品」。金额请使用阿拉伯数字；不明确的对象与金额会再次询问。'}
            if investment or transfer:
                replaced = self.db.execute("UPDATE plans SET status='superseded',otp_hash=NULL WHERE session=? AND status='pending'", (session,)).rowcount
                if replaced:
                    self.audit('PLAN_SUPERSEDED', {'reason': 'new explicit business request', 'count': replaced})
            if re.search(r'再转|转给他|转给她', text) and not context:
                return {'message': '请明确收款人和金额，例如「给张三转账500元」。资金操作不自动沿用上次的收款人。', 'clear_plan': True}
            amount = self.parse_amount(text)
            if amount is not None:
                context['amount'] = amount
            targets = self.PRODUCTS if kind == 'invest' else self.CONTACTS
            found = [p for p in targets if p['name'] in text or (kind == 'transfer' and (p['phone'] in text or (p['alias'] and p['alias'] in text)))]
            if len(found) > 1:
                self.db.execute('DELETE FROM contexts WHERE session=?', (session,))
                return {'message': '识别到多个对象，请每次明确指定一位收款人或一款产品。', 'clear_plan': True}
            if found:
                context.update(target=found[0]['id'], name=found[0]['name'])
            context['kind'] = kind
            self.db.execute('INSERT OR REPLACE INTO contexts VALUES(?,?)', (session, dumps(context)))
            if 'target' not in context:
                names='、'.join(c['name']+('（'+c['alias']+'）' if c.get('alias') else '') for c in self.CONTACTS[:4])
                return {'message': '请明确产品名称：安心现金、稳享30天或成长优选。' if kind == 'invest' else '要转给谁？已登记收款人有'+names+'。也支持其演示手机号。', 'clear_plan': True,'dialogue':'clarify'}
            if 'amount' not in context:
                return {'message': f'请告诉我给{context["name"]}办理的金额，例如「500元」（大于0、最多两位小数）。', 'clear_plan': True,'dialogue':'clarify'}
            return {**self.new_plan(session, context), 'clear_plan': True}

    def get_pending(self, session, pid):
        row = self.db.execute('SELECT * FROM plans WHERE id=? AND session=?', (pid, session)).fetchone()
        if not row:
            raise BankError('任务不存在或不属于当前会话。')
        return row

    def verification_digest(self, row, code, expires):
        """Bind consent to the exact transaction, owner and challenge lifetime."""
        return hashlib.sha256(dumps({'plan':row['id'],'session':row['session'],
            'payload':json.loads(row['payload']),'expires':expires,'code':str(code)}).encode()).hexdigest()

    def challenge(self, session, pid):
        with self.lock, self.db:
            row = self.get_pending(session, pid)
            if self.account()['locked']:
                return {'message': '写操作已锁定，请申请人工接管。'}
            if row['status'] != 'pending' or now().isoformat() > row['expires']:
                return {'message': '任务已结束或过期，请重新发起。'}
            if self.level(json.loads(row['payload'])) != 'red':
                return {'message': '当前任务无需验证码。'}
            code = f'{secrets.randbelow(1000000):06d}'
            expires=min(row['expires'],(now()+timedelta(minutes=2)).isoformat())
            digest = self.verification_digest(row,code,expires)
            self.db.execute('UPDATE plans SET level=?,otp_hash=?,otp_expires=? WHERE id=?', ('red', digest, expires, pid))
            self.audit('DEMO_CHALLENGE_ISSUED', {'plan_id': pid, 'expires_in_seconds': 120})
            return {'message': '模拟验证码已生成，仅用于本次已核对的业务；重新获取后旧码失效（本地演示，不发送短信）。', 'demo_code': code,
                    'verification':{'mode':'local-demo','plan_id':pid,'expires_at':expires,'transaction_bound':True,'real_mfa':False}}

    def confirm(self, session, pid, confirmed, code=''):
        with self.lock, self.db:
            row = self.get_pending(session, pid)
            if row['status'] == 'executed':
                return {'message': '该任务已执行，返回原回执，未重复扣款。', 'plan': self.public_plan(row)}
            if self.account()['locked']:
                return {'message': '写操作已安全锁定，请申请人工接管。'}
            if row['status'] != 'pending':
                return {'message': '该任务已经取消、替换或交给人工，不能执行。'}
            if now().isoformat() > row['expires']:
                self.db.execute("UPDATE plans SET status='expired' WHERE id=?", (pid,))
                self.audit('PLAN_EXPIRED', {'plan_id': pid})
                return {'message': '任务已过期，未扣款。请重新发起。'}
            if confirmed is not True:
                self.audit('AUTHORIZATION_REJECTED', {'plan_id': pid, 'reason': 'explicit confirmation missing'})
                return {'message': '缺少明确确认，未执行。'}
            payload = json.loads(row['payload'])
            level = self.level(payload)
            self.db.execute('UPDATE plans SET policy_reason=? WHERE id=?',(self.policy_reason(payload),pid))
            if level != row['level']:
                self.db.execute('UPDATE plans SET level=?,policy_reason=? WHERE id=?', (level, self.policy_reason(payload), pid))
                self.audit('POLICY_RECHECK', {'plan_id': pid, 'new_level': level})
                row = self.get_pending(session, pid)
            if level == 'red':
                if not row['otp_hash'] or not row['otp_expires'] or now().isoformat() > row['otp_expires']:
                    return {'message': '当前操作需要有效模拟验证码。请先生成验证码再确认。', 'plan': self.public_plan(row)}
                digest = self.verification_digest(row,code,row['otp_expires'])
                if not secrets.compare_digest(row['otp_hash'], digest):
                    self.failure('VERIFICATION_FAILED', {'plan_id': pid})
                    return {'message': '验证码不正确，未执行。连续 3 次失败将锁定写操作。'}
            problem = self.validate_operation(payload)
            if problem:
                self.audit('EXECUTION_REJECTED', {'plan_id': pid, 'reason': problem})
                return {'message': problem + ' 未执行。'}
            result = self.execute_operation(payload, pid)
            self.db.execute("UPDATE plans SET status='executed',otp_hash=NULL,otp_expires=NULL,result=? WHERE id=?", (dumps(result), pid))
            self.audit('EXECUTED', {'plan_id': pid, 'level': level, 'result': result, 'explicit_confirmation': True, 'demo_verification': level == 'red'})
            return {'message': result['summary'], 'plan': self.public_plan(self.get_pending(session, pid))}

    def cancel(self, session, pid):
        with self.lock, self.db:
            row = self.get_pending(session, pid)
            if row['status'] != 'pending':
                return {'message': '该任务不处于待执行状态；已入账交易不可撤销。'}
            self.db.execute("UPDATE plans SET status='cancelled',otp_hash=NULL WHERE id=?", (pid,))
            self.audit('PLAN_CANCELLED', {'plan_id': pid})
            return {'message': '任务已取消，未扣款。', 'plan': self.public_plan(self.get_pending(session, pid))}

    def assess(self, answers):
        try:
            result = evaluate(answers)
        except ValueError as error:
            raise BankError(str(error)) from error
        return self._record_assessment(answers, result)

    def assess_demo(self):
        """Synthetic judge fixture, not a declaration of the user's answers."""
        choices = [max(range(len(item[3])), key=item[3].__getitem__) for item in ITEMS]
        result = evaluate({'version': RISK_VERSION, 'choices': choices,
                           'capacity': True, 'truthful': True})
        result.update(demo=True, source='judge-demo',
                      disclaimer='本地演示自动生成的 C5 模拟等级，不代表本人实际风险承受能力或正式测评结果；仅用于本地模拟业务检阅，不构成投资建议。')
        return self._record_assessment({'source': 'synthetic-fixture', 'choices': choices,
                                       'user_attestation': False}, result,
                                       'DEMO_RISK_QUICK_ASSESSED')

    def _record_assessment(self, answers, result, event='DEMO_RISK_ASSESSED'):
        score = result['level']
        with self.lock, self.db:
            if self.account()['locked']:
                return {'message': '当前安全锁定中，无法修改测评。'}
            self.db.execute('UPDATE account SET risk=? WHERE id=1', (score,))
            assessed = now()
            try:
                expires = assessed.replace(year=assessed.year + 1)
            except ValueError:
                expires = assessed.replace(year=assessed.year + 1, day=28)
            self.db.execute('INSERT OR REPLACE INTO risk_assessment VALUES(1,?,?)', (assessed.isoformat(), expires.isoformat()))
            self.db.execute('INSERT OR REPLACE INTO risk_assessment_result VALUES(1,?)', (dumps(result),))
            self.audit(event, {'answers': answers, 'result': result, 'assessed_at': assessed.isoformat(), 'expires_at': expires.isoformat(), 'algorithm': RISK_VERSION})
        return {'message': f'测评结果：C{score} {result["label"]}，演示得分 {result["score"]}/100。有效至 {expires:%Y-%m-%d %H:%M}。'+''.join(result['reasons'])+result['disclaimer'], 'assessment': self.account()['assessment']}

    def audit_log(self):
        with self.lock:
            rows = [dict(r) for r in self.db.execute('SELECT * FROM audit ORDER BY seq')]
            previous, valid = '0' * 64, True
            for r in rows:
                digest = hashlib.sha256(dumps([r['at'], r['event'], r['detail'], previous]).encode()).hexdigest()
                valid = valid and r['previous'] == previous and secrets.compare_digest(r['hash'], digest)
                previous = r['hash']
                r['detail'] = json.loads(r['detail'])
            return {'valid': valid, 'entries': list(reversed(rows)), 'note': '本地哈希链一致性校验；未使用外部签名或可信存证，不能防止管理员重写整条链。'}

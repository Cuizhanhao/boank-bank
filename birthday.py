"""Durable, explicitly authorized birthday simulation. No merchant/network access."""
import json
import secrets
from datetime import datetime, timedelta
from banking import BankError, TZ, dumps, money, now


OFFERS = (('flowers', '模拟鲜花', 35000), ('cake', '模拟蛋糕', 25000))


def merchant_quote():
    """Local fixed-price fixture, replace only with a separately authorized adapter."""
    return OFFERS


def dates(birthday):
    day = datetime.strptime(birthday, '%Y-%m-%d').replace(tzinfo=TZ, hour=9)
    due = day - timedelta(days=2)
    reserve = min(day.replace(day=1, hour=0), due)
    return day, reserve, due


class BirthdayMixin:
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS birthdays(
            id TEXT PRIMARY KEY, session TEXT NOT NULL, target TEXT NOT NULL,
            name TEXT NOT NULL, birthday TEXT NOT NULL, budget INTEGER NOT NULL,
            reserve_at TEXT NOT NULL, due TEXT NOT NULL, status TEXT NOT NULL,
            reason TEXT NOT NULL, source_plan TEXT UNIQUE NOT NULL, result TEXT);
        ''')

    def reserved_balance(self):
        return self.db.execute("SELECT COALESCE(SUM(budget),0) FROM birthdays WHERE status='reserved'").fetchone()[0]

    def available_balance(self):
        return self.account()['balance'] - self.reserved_balance()

    def level(self, p):
        return 'red' if p['kind'] == 'birthday_plan' else super().level(p)

    def policy_reason(self, p):
        if p['kind'] == 'birthday_plan':
            return '跨场景预约会预留预算并在未来自动模拟消费，无论金额大小均须明确确认及任务绑定的模拟强验证。'
        return super().policy_reason(p)

    def validate_operation(self, p):
        if p.get('kind') != 'birthday_plan':
            return super().validate_operation(p)
        contact = next((c for c in self.CONTACTS if c['id'] == p.get('target')), None)
        if not contact or contact['name'] != p.get('name'):
            return '生日对象必须是已登记联系人。'
        if type(p.get('amount')) is not int or not 60000 <= p['amount'] <= 100000000:
            return '预算须为600至100万元；固定模拟鲜花350元、蛋糕250元，共600元。'
        try:
            day, reserve, due = dates(p['birthday'])
            if due <= now() or day > now() + timedelta(days=366):
                return '生日须在未来一年内，且生日前两天09:00的下单时间尚未到达（北京时间）。'
        except (KeyError, TypeError, ValueError):
            return '请提供有效生日日期，例如2026-10-20。'
        if self.db.execute("SELECT 1 FROM birthdays WHERE target=? AND birthday=? AND status IN ('waiting','reserved','completed')", (p['target'], p['birthday'])).fetchone():
            return '该联系人这一天已有生日任务，请核实，避免重复购买。'
        if p['amount'] > self.available_balance():
            return '可用余额不足，无法授权该预算；未来预留时仍会再次核验。'
        return None

    def public_plan(self, row):
        r = super().public_plan(row)
        if r['kind'] == 'birthday_plan':
            _, reserve, due = dates(r['birthday'])
            r['label'] = '生日预算与礼物预约'
            r['details'] = f'生日 {r["birthday"]}；预算上限 ¥{money(r["amount"])}。北京时间 {reserve:%Y-%m-%d %H:%M} 预留（已到则立即）；{due:%Y-%m-%d %H:%M} 模拟购买鲜花350元、蛋糕250元，共600元，剩余预算释放。月初生日提前到下单日预留。仅本地模拟，不寄送、不联系商户；失败停止，取消释放预留，已消费不自动撤回。'
            if row['status'] == 'executed':
                task = self.db.execute('SELECT status FROM birthdays WHERE source_plan=?', (row['id'],)).fetchone()
                r['outcome_label'] = {'waiting':'已授权，等待预留', 'reserved':'预算已预留，尚未消费', 'completed':'模拟消费已记账，未真实下单', 'cancelled':'预约已取消，预留已释放', 'blocked':'任务受阻，预留已释放', 'expired':'授权过期，预留已释放'}.get(task[0] if task else '', '预约状态待核实')
        return r

    def execute_operation(self, p, pid):
        if p['kind'] != 'birthday_plan':
            r = super().execute_operation(p, pid)
            r['balance'] = self.available_balance()
            return r
        _, reserve, due = dates(p['birthday'])
        sid = self.db.execute('SELECT session FROM plans WHERE id=?', (pid,)).fetchone()[0]
        bid = 'BDAY-' + secrets.token_hex(6)
        status = 'reserved' if reserve <= now() else 'waiting'
        self.db.execute('INSERT INTO birthdays VALUES(?,?,?,?,?,?,?,?,?,?,?,NULL)', (bid, sid, p['target'], p['name'], p['birthday'], p['amount'], reserve.isoformat(), due.isoformat(), status, '', pid))
        self.audit('BIRTHDAY_AUTHORIZED', {'birthday_id':bid, 'plan_id':pid, 'budget':p['amount'], 'offers':OFFERS, 'status':status, 'reserve_at':reserve.isoformat(), 'due':due.isoformat()})
        return {'receipt':bid, 'birthday_id':bid, 'at':now().isoformat(), 'amount':p['amount'], 'name':p['name'], 'balance':self.available_balance(), 'summary':('生日预算已预留，尚未消费。' if status == 'reserved' else '生日预约已授权，尚未预留或消费，到期仍需余额充足。') + '固定模拟礼物合计600元；可在「一键体验」取消。无真实下单或寄送。'}

    def cancel_birthday(self, session, bid, confirmed=False):
        if confirmed is not True:
            raise BankError('请明确确认取消生日预约。')
        with self.lock, self.db:
            row = self.db.execute('SELECT * FROM birthdays WHERE id=? AND session=?', (bid,session)).fetchone()
            if not row:
                raise BankError('生日预约不存在或不属于当前会话。')
            if row['status'] == 'completed':
                raise BankError('模拟消费已记账，不能通过取消预约撤销。')
            if row['status'] != 'cancelled':
                self.db.execute("UPDATE birthdays SET status='cancelled',reason='用户确认取消' WHERE id=?", (bid,))
                self.audit('BIRTHDAY_CANCELLED', {'birthday_id':bid, 'released':row['budget'] if row['status']=='reserved' else 0})
            return {'message':'生日预约已取消；预留资金已释放，未发生新的消费。','clear_plan':True}

    def tick(self):
        with self.lock, self.db:
            at = now()
            rows = self.db.execute("SELECT * FROM birthdays WHERE status IN ('waiting','reserved') AND reserve_at<=? ORDER BY due,id", (at.isoformat(),)).fetchall()
            for row in rows:
                reason = None
                if self.account()['locked']:
                    reason = '账户安全锁定；停止执行，请取消后重新授权。'
                elif at > datetime.fromisoformat(row['due']) + timedelta(hours=24):
                    reason = '超过下单时间24小时；授权过期，需重新规划。'
                elif row['status'] == 'waiting' and row['budget'] > self.available_balance():
                    reason = '到期可用余额不足，未预留、未消费；需重新授权。'
                if reason:
                    status = 'expired' if '过期' in reason else 'blocked'
                    self.db.execute('UPDATE birthdays SET status=?,reason=? WHERE id=?', (status, reason, row['id']))
                    self.audit('BIRTHDAY_STOPPED', {'birthday_id':row['id'], 'status':status, 'reason':reason})
                    continue
                if row['status'] == 'waiting':
                    self.db.execute("UPDATE birthdays SET status='reserved' WHERE id=?", (row['id'],))
                    self.audit('BIRTHDAY_RESERVED', {'birthday_id':row['id'], 'amount':row['budget']})
                if row['due'] > at.isoformat():
                    continue
                # Fail closed on any fixture change: authorization binds exact SKUs/prices.
                if merchant_quote() != OFFERS:
                    self.db.execute("UPDATE birthdays SET status='blocked',reason='模拟商品不可用或价格变化；未消费，预留释放，需重新授权。' WHERE id=?", (row['id'],))
                    self.audit('BIRTHDAY_STOPPED', {'birthday_id':row['id'], 'reason':'quote_changed'})
                    continue
                receipts = []
                for sku, name, price in OFFERS:
                    receipt = row['id'] + '-' + sku
                    self.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)', (receipt, at.isoformat(), 'expense', name, '礼物', -price, receipt))
                    receipts.append({'receipt':receipt, 'name':name, 'amount':price, 'status':'simulated_only'})
                spent = sum(x[2] for x in OFFERS)
                self.db.execute('UPDATE account SET balance=balance-? WHERE id=1', (spent,))
                result = {'orders':receipts, 'spent':spent, 'released':row['budget']-spent, 'at':at.isoformat(), 'note':'仅模拟记账，不代表真实商户订单或配送。'}
                self.db.execute("UPDATE birthdays SET status='completed',result=? WHERE id=?", (dumps(result),row['id']))
                self.audit('BIRTHDAY_COMPLETED', {'birthday_id':row['id'], **result})
        super().tick()

    def snapshot(self, session=None):
        with self.lock:
            r = super().snapshot(session)
            r['account']['available'] = self.available_balance()
            r['account']['reserved'] = self.reserved_balance()
            r['birthdays'] = [{**dict(x), 'result':json.loads(x['result']) if x['result'] else None} for x in self.db.execute('SELECT * FROM birthdays WHERE session=? ORDER BY due DESC', (session,))]
            return r

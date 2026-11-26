import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from bank_p1 import ProductBank, ProductAgent
from banking import BankError, TZ
from birthday import dates
from planner import rule_tool, validate_nodes


class BirthdayTests(unittest.TestCase):
    def setUp(self):
        self.clock=patch('birthday.now',return_value=datetime(2026,10,10,12,tzinfo=TZ))
        self.clock.start()
        self.bank=ProductBank(':memory:')
        self.before=self.bank.account()['balance']
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=ProductAgent(self.bank)

    def tearDown(self):
        self.bank.db.close()
        self.clock.stop()

    def proposal(self, birthday='2026-10-20', amount=100000):
        return self.bank.new_plan('alice',{'kind':'birthday_plan','target':'c3','name':'王芳','amount':amount,'birthday':birthday})['plan']

    def authorize(self, birthday='2026-10-20', amount=100000):
        plan=self.proposal(birthday,amount)
        code=self.bank.challenge('alice',plan['id'])['demo_code']
        result=self.bank.confirm('alice',plan['id'],True,code)
        return result['plan']['result']['birthday_id'],plan

    def task(self):
        return self.bank.snapshot('alice')['birthdays'][0]

    def tick(self, at='2026-10-18T09:00:00+08:00'):
        with patch('birthday.now',return_value=datetime.fromisoformat(at)):
            self.bank.tick()

    def test_requires_red_confirmation_and_task_bound_code(self):
        p=self.proposal()
        self.assertEqual(p['level'],'red')
        self.bank.confirm('alice',p['id'],True)
        self.assertEqual(self.bank.reserved_balance(),0)
        self.assertEqual(self.bank.account()['balance'],self.before)
        self.assertIn('600元',p['details'])

    def test_reservation_preserves_ledger_and_reduces_available(self):
        self.authorize()
        self.assertEqual(self.bank.available_balance(),self.before-100000)
        self.assertEqual(self.bank.account()['balance'],self.before)
        self.assertEqual(self.bank.db.execute('SELECT SUM(amount) FROM ledger').fetchone()[0],self.before)
        self.assertEqual(self.bank.snapshot('alice')['account']['reserved'],100000)
        self.assertIn('账面余额',self.bank.chat('alice','查余额')['message'])

    def test_transfer_and_invest_cannot_spend_reserved_budget(self):
        self.authorize()
        for kind,target,name in [('transfer','c1','张三'),('invest','p1','安心现金')]:
            self.assertIn('余额不足',self.bank.validate_operation({'kind':kind,'target':target,'name':name,'amount':self.before}))

    def test_scheduler_transfer_cannot_spend_reserved_budget(self):
        self.authorize()
        future=datetime.now(TZ)+timedelta(hours=1)
        p={'kind':'schedule_transfer','target':'c1','name':'张三','amount':self.before,'due':future.isoformat()}
        self.assertIn('余额不足',self.bank.validate_operation(p))

    def test_cancel_is_scoped_explicit_idempotent(self):
        bid,_=self.authorize()
        for sid,confirm in [('bob',True),('alice',False)]:
            with self.assertRaises(BankError):self.bank.cancel_birthday(sid,bid,confirm)
        self.bank.cancel_birthday('alice',bid,True)
        self.bank.cancel_birthday('alice',bid,True)
        self.tick()
        self.assertEqual(self.task()['status'],'cancelled')
        self.assertEqual(self.bank.available_balance(),self.before)
        self.assertEqual(len(self.bank.snapshot('bob')['birthdays']),0)

    def test_preexisting_scheduled_transfer_respects_later_reservation(self):
        future=datetime.now(TZ)+timedelta(hours=1)
        p=self.bank.new_plan('alice',{'kind':'schedule_transfer','target':'c1','name':'张三','amount':self.before-50000,'due':future.isoformat()})['plan']
        self.bank.confirm('alice',p['id'],True,self.bank.challenge('alice',p['id'])['demo_code'])
        self.authorize()
        with patch('bank_v2.now',return_value=future+timedelta(seconds=1)):self.bank.tick()
        self.assertEqual(self.bank.db.execute('SELECT status FROM jobs').fetchone()[0],'blocked')
        self.assertEqual(self.bank.account()['balance'],self.before)

    def test_combined_reservations_cannot_overdraw(self):
        self.authorize(amount=self.before-100000)
        r=self.bank.new_plan('bob',{'kind':'birthday_plan','target':'c1','name':'张三','birthday':'2026-10-21','amount':200000})
        self.assertNotIn('plan',r)
        self.assertEqual(self.bank.available_balance(),100000)

    def test_purchase_exactly_once_and_releases_remainder(self):
        bid,p=self.authorize()
        self.tick()
        self.tick()
        self.bank.confirm('alice',p['id'],True)
        self.assertEqual(self.task()['status'],'completed')
        self.assertEqual(self.task()['result']['released'],40000)
        self.assertEqual(len(self.task()['result']['orders']),2)
        self.assertEqual(self.bank.available_balance(),self.before-60000)
        self.assertEqual(self.bank.reserved_balance(),0)
        self.assertEqual(self.bank.db.execute('SELECT SUM(amount) FROM ledger').fetchone()[0],self.bank.account()['balance'])
        with self.assertRaises(BankError):self.bank.cancel_birthday('alice',bid,True)

    def test_concurrent_ticks_do_not_double_spend(self):
        self.authorize()
        with patch('birthday.now',return_value=datetime(2026,10,18,9,tzinfo=TZ)):
            with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(lambda _:self.bank.tick(),range(8)))
        self.assertEqual(self.bank.account()['balance'],self.before-60000)

    def test_future_month_reserves_only_when_due(self):
        self.authorize('2026-11-20')
        self.assertEqual(self.task()['status'],'waiting')
        self.assertEqual(self.bank.reserved_balance(),0)
        self.tick('2026-11-01T00:00:00+08:00')
        self.assertEqual(self.task()['status'],'reserved')
        self.assertEqual(self.bank.reserved_balance(),100000)

    def test_first_day_birthday_reserves_before_month_start(self):
        _,reserve,due=dates('2026-11-01')
        self.assertEqual(reserve,due)
        self.assertEqual(due.day,30)
        self.assertEqual(due.month,10)

    def test_future_shortfall_stops_without_debit(self):
        self.authorize('2026-11-20')
        with self.bank.db:self.bank.db.execute('UPDATE account SET balance=100 WHERE id=1')
        self.tick('2026-11-01T00:00:00+08:00')
        self.assertEqual(self.task()['status'],'blocked')
        self.assertEqual(self.bank.reserved_balance(),0)
        self.assertEqual(self.bank.account()['balance'],100)

    def test_lock_releases_budget_and_never_auto_resumes(self):
        self.authorize()
        with self.bank.db:self.bank.db.execute('UPDATE account SET locked=1 WHERE id=1')
        self.tick()
        with self.bank.db:self.bank.db.execute('UPDATE account SET locked=0 WHERE id=1')
        self.tick()
        self.assertEqual(self.task()['status'],'blocked')
        self.assertEqual(self.bank.available_balance(),self.before)

    def test_expired_authorization_releases_without_late_purchase(self):
        self.authorize()
        self.tick('2026-10-19T09:00:01+08:00')
        self.assertEqual(self.task()['status'],'expired')
        self.assertEqual(self.bank.available_balance(),self.before)

    def test_changed_or_unavailable_offer_requires_new_authorization(self):
        self.authorize()
        with patch('birthday.merchant_quote',return_value=None):self.tick()
        self.assertEqual(self.task()['status'],'blocked')
        self.assertEqual(self.bank.available_balance(),self.before)
        self.tick()
        self.assertEqual(self.bank.account()['balance'],self.before)

    def test_sql_failure_rolls_back_both_orders(self):
        self.authorize()
        self.bank.db.execute("CREATE TRIGGER fail_cake BEFORE INSERT ON ledger WHEN NEW.name='模拟蛋糕' BEGIN SELECT RAISE(ABORT,'test failure'); END")
        with self.assertRaises(Exception):self.tick()
        self.assertEqual(self.task()['status'],'reserved')
        self.assertEqual(self.bank.account()['balance'],self.before)
        self.assertEqual(self.bank.db.execute("SELECT COUNT(*) FROM ledger WHERE name='模拟鲜花'").fetchone()[0],0)
        self.bank.db.execute('DROP TRIGGER fail_cake')
        self.tick()
        self.assertEqual(self.bank.account()['balance'],self.before-60000)

    def test_invalid_dates_budgets_and_duplicate_prevented(self):
        for day,amount in [('2026-10-11',100000),('2026-02-30',100000),('2028-10-20',100000),('2026-10-20',59999),('2026-10-20',True)]:
            result=self.bank.new_plan('alice',{'kind':'birthday_plan','target':'c3','name':'王芳','amount':amount,'birthday':day})
            self.assertNotIn('plan',result)
        self.authorize()
        self.assertIn('已有生日任务',self.bank.validate_operation({'kind':'birthday_plan','target':'c3','name':'王芳','birthday':'2026-10-20','amount':100000}))

    def test_agent_produces_real_gated_workflow(self):
        r=self.agent.chat('alice','预约王芳生日2026-10-20，预算1000元，订购鲜花和蛋糕')
        self.assertEqual(r['plan']['kind'],'birthday_plan')
        self.assertEqual(r['plan']['name'],'王芳')
        self.assertEqual(self.bank.reserved_balance(),0)
        code=self.bank.challenge('alice',r['plan']['id'])['demo_code']
        self.agent.confirm('alice',r['plan']['id'],True,code)
        self.assertEqual(self.task()['status'],'reserved')
        self.assertTrue(self.bank.audit_log()['valid'])

    def test_missing_details_or_ambiguous_contacts_do_not_plan(self):
        for text in ['我爱人生日','预约王芳生日，预算1000元','预约王芳和张三生日2026-10-20，预算1000元','预约王芳生日2026-10-20，预算1000.999元','预约王芳生日2026-10-20，预算-1000元','预约王芳生日2026-10-20，预算1000元或2000元']:
            parsed=rule_tool(text)
            self.assertTrue(parsed is None or parsed[1]['amount'] is None)

    def test_schema_rejects_model_auth_or_malformed_date_type(self):
        args={'target':'c3','amount':100000,'birthday':False}
        with self.assertRaises(BankError):validate_nodes([{'id':'n1','tool':'birthday_plan','args':args,'depends_on':[]}])
        args.update(birthday='2026-10-20',level='green')
        with self.assertRaises(BankError):validate_nodes([{'id':'n1','tool':'birthday_plan','args':args,'depends_on':[]}])

    def test_restart_recovers_reserved_task(self):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'bank.sqlite3')
            b=ProductBank(path)
            p=b.new_plan('alice',{'kind':'birthday_plan','target':'c3','name':'王芳','birthday':'2026-10-20','amount':100000})['plan']
            b.confirm('alice',p['id'],True,b.challenge('alice',p['id'])['demo_code'])
            b.db.close()
            b=ProductBank(path)
            with patch('birthday.now',return_value=datetime(2026,10,18,9,tzinfo=TZ)):b.tick()
            self.assertEqual(b.snapshot('alice')['birthdays'][0]['status'],'completed')
            b.db.close()


if __name__=='__main__':unittest.main()

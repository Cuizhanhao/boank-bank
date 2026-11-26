import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from banking import BankError,now,dumps
from bank_p1 import ProductBank,ProductAgent
from merchant_controls import propose,check,insights,merchant,charge_check


class MerchantControlsTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)
        self.b.db.execute('DELETE FROM ledger')
        self.b.db.execute("UPDATE subscriptions SET amount=1800 WHERE id='sub1'")
        self.add_charge('old',1500,now().replace(day=1)-timedelta(days=2))
        self.add_charge('new',1800,now()-timedelta(seconds=3))

    def add_charge(self,ident,amount,at,sid='sub1',bound=True):
        self.b.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',(ident,at.isoformat(),'expense','同名不能证明协议','订阅',-amount))
        if bound:self.b.db.execute('INSERT INTO subscription_charge_links VALUES(?,?,?)',(ident,sid,merchant(self.b,sid)['id']))

    def query(self,session='s'):
        p=self.a.chat(session,'规则：查询订阅')['plan']
        return self.a.confirm(session,p['id'],True)['subscription_query']['plan_id']

    def propose(self,action,qid=None,session='s',sid='sub1'):
        return propose(self.b,self.a,session,{'query_plan_id':qid or self.query(session),'subscription_id':sid,'action':action})

    def confirm(self,result,session='s'):
        p=result['plan'];code=self.b.challenge(session,p['id'])['demo_code']
        return self.a.confirm(session,p['id'],True,code)

    def test_price_change_has_bound_amount_dates_and_no_mutation(self):
        before=self.b.available_balance();facts=insights(self.b,'sub1')
        self.assertEqual(facts['change']['delta_fen'],300);self.assertEqual(facts['change']['percent'],20)
        self.assertEqual(facts['history'][0]['amount_fen'],1800)
        self.assertIn('增加',facts['warnings'][0]);self.assertEqual(self.b.available_balance(),before)

    def test_unknown_same_name_and_future_rows_never_fabricate_history(self):
        self.add_charge('unbound',99999,now(),bound=False)
        self.add_charge('future',90000,now()+timedelta(days=1))
        self.assertEqual(insights(self.b,'sub1')['history_count'],2)
        f=insights(self.b,'sub2');self.assertIsNone(f['change']);self.assertEqual(f['warnings'],[])
        self.assertIn('缺少',f['notice'])

    def test_frequency_warning_is_not_a_fraud_or_duplicate_verdict(self):
        self.add_charge('extra',1800,now()-timedelta(seconds=1))
        f=insights(self.b,'sub1');self.assertEqual(f['frequency']['current_count'],2)
        self.assertTrue(any('暂不判定' in w for w in f['warnings']))

    def test_block_requires_otp_and_preserves_subscription_balance_and_ledger(self):
        before=self.b.available_balance();count=self.b.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0]
        qid=self.query();r=self.propose('block',qid);self.assertEqual(r['plan']['level'],'red')
        self.a.confirm('s',r['plan']['id'],True)
        self.assertFalse(merchant(self.b,'sub1')['blocked'])
        done=self.confirm(r);self.assertTrue(merchant(self.b,'sub1')['blocked'])
        self.assertEqual(self.b.db.execute("SELECT status FROM subscriptions WHERE id='sub1'").fetchone()[0],'active')
        self.assertEqual(self.b.available_balance(),before);self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0],count)
        again=self.a.confirm('s',r['plan']['id'],True)
        self.assertEqual(done['plan']['result']['receipt'],again['plan']['result']['receipt'])
        result=check(self.b,'s',{'query_plan_id':qid,'subscription_id':'sub1'})
        self.assertFalse(result['merchant_check']['would_allow'])

    def test_unblock_does_not_reactivate_cancelled_protocol(self):
        self.confirm(self.propose('block'))
        self.b.db.execute("UPDATE subscriptions SET status='cancelled' WHERE id='sub1'")
        self.confirm(self.propose('unblock'))
        self.assertFalse(merchant(self.b,'sub1')['blocked']);self.assertFalse(charge_check(self.b,'sub1')['would_allow'])

    def test_actual_demo_charge_is_authorized_once_and_binds_ledger_evidence(self):
        before=self.b.available_balance();r=self.propose('charge')
        self.a.confirm('s',r['plan']['id'],True,'incorrect')
        self.assertEqual(self.b.available_balance(),before)
        self.confirm(r);self.a.confirm('s',r['plan']['id'],True)
        self.assertEqual(self.b.available_balance(),before-1800)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM ledger WHERE plan_id=?',(r['plan']['id'],)).fetchone()[0],1)
        self.assertEqual(insights(self.b,'sub1')['history_count'],3)

    def test_prepared_charge_rechecks_control_and_aba_revision(self):
        r=self.propose('charge',session='payer');before=self.b.available_balance()
        self.confirm(self.propose('block',session='owner'),session='owner')
        self.assertFalse(charge_check(self.b,'sub1')['would_allow'])
        self.confirm(self.propose('unblock',session='owner'),session='owner')
        done=self.confirm(r,session='payer')
        self.assertIn('状态已变化',done['message']);self.assertEqual(self.b.available_balance(),before)

    def test_query_ownership_expiry_scope_and_pending_business_are_enforced(self):
        qid=self.query()
        with self.assertRaises(BankError):self.propose('block',qid,session='other')
        p=self.a.chat('s','规则：申请银行卡')['plan']
        with self.assertRaises(BankError):self.propose('block',qid)
        self.assertEqual(self.b.get_pending('s',p['id'])['status'],'pending');self.a.cancel('s',p['id'])
        self.b.db.execute("UPDATE plans SET created='2000-01-01T00:00:00+08:00' WHERE id=?",(qid,))
        with self.assertRaises(BankError):self.propose('block',qid)

    def test_query_is_confirmation_gated_and_stale_price_rejected(self):
        p=self.a.chat('s','规则：查询订阅')['plan']
        with self.assertRaises(BankError):self.propose('block',p['id'])
        self.a.confirm('s',p['id'],True)
        self.b.db.execute("UPDATE subscriptions SET amount=2000 WHERE id='sub1'")
        with self.assertRaises(BankError):self.propose('block',p['id'])

    def test_same_name_is_not_merged_but_explicit_shared_merchant_is_enforced(self):
        self.b.db.execute("UPDATE subscriptions SET name='同名' WHERE id IN ('sub1','sub2')")
        self.confirm(self.propose('block'))
        self.assertTrue(charge_check(self.b,'sub2')['would_allow'])
        self.b.db.execute("UPDATE subscription_merchants SET merchant_id='merchant-sub1' WHERE subscription_id='sub2'")
        self.assertFalse(charge_check(self.b,'sub2')['would_allow'])

    def test_shared_merchant_cannot_expand_a_limited_query_to_other_protocols(self):
        self.b.db.execute("UPDATE subscription_merchants SET merchant_id='merchant-sub1' WHERE subscription_id='sub2'")
        qid=self.query()
        scope={'start':'2026-10-01','end':'2026-10-30','categories':[],'confirmed_merchant_names':['云盘会员']}
        self.b.db.execute('INSERT INTO savings_subscription_scopes VALUES(?,?,?)',(qid,'s',dumps(scope)))
        with self.assertRaisesRegex(BankError,'范围之外'):self.propose('block',qid)
        self.assertFalse(merchant(self.b,'sub1')['blocked'])

    def test_direct_model_tool_without_query_and_snapshot_tampering_are_rejected(self):
        with self.assertRaises(BankError):self.a.tool('s','merchant_block',{'target':'sub1','query_plan_id':'fake'})
        r=self.propose('block');row=self.b.get_pending('s',r['plan']['id']);p=json.loads(row['payload'])
        p.pop('merchant_snapshot');self.assertIsNotNone(self.b.validate_operation(p))

    def test_entry_is_read_query_and_never_supersedes_pending_business(self):
        r=self.a.chat('s','订阅费用变化');self.assertEqual(r['plan']['kind'],'subscription_list')
        self.assertNotIn('charge_insights',r)
        same=self.a.chat('s','商户扣款控制');self.assertEqual(same['plan']['id'],r['plan']['id'])
        self.assertFalse(merchant(self.b,'sub1')['blocked'])

    def test_entry_reminder_is_count_only_without_new_authorization(self):
        before=self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0]
        reminder=self.b.snapshot('s')['entry_reminders'];self.assertEqual(reminder['fee_change_count'],1)
        self.assertNotIn('history',reminder);self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],before)

    def test_blocked_charge_cannot_even_create_a_payable_proposal(self):
        self.confirm(self.propose('block'));before=self.b.available_balance()
        qid=self.query();count=self.b.db.execute('SELECT COUNT(*) FROM workflows').fetchone()[0]
        with self.assertRaisesRegex(BankError,'已阻止'):self.propose('charge',qid)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM workflows').fetchone()[0],count)
        self.assertEqual(self.b.available_balance(),before)

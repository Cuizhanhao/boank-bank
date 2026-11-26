import json
import unittest
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent
from banking import BankError,dumps
from subscription_dialogue import propose_cancel


class SubscriptionDialogueTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)
        self.b.db.execute('DELETE FROM subscriptions')
        self.b.db.executemany('INSERT INTO subscriptions VALUES(?,?,?,?,?)',[('a','同名会员',3000,'2026-11-01','active'),('b','同名会员',4500,'2026-11-02','active')])
        p=self.a.chat('s','规则：查询订阅')['plan'];self.qid=p['id']
        self.query=self.a.confirm('s',self.qid,True)

    def choose(self,target='b',session='s'):
        return propose_cancel(self.b,self.a,session,{'query_plan_id':self.qid,'subscription_id':target})

    def status(self,target):return self.b.db.execute('SELECT status FROM subscriptions WHERE id=?',(target,)).fetchone()[0]

    def test_query_selection_and_confirmation_are_separate_and_use_exact_id(self):
        self.assertEqual(self.query['subscription_query']['plan_id'],self.qid)
        self.assertEqual(len(self.query['subscription_query']['subscriptions']),2)
        balance=self.b.available_balance();ledger=self.b.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0]
        r=self.choose();plan=r['plan'];self.assertEqual((plan['target'],plan['level'],plan['status']),('b','yellow','pending'))
        self.assertEqual(plan['subscription_snapshot']['amount'],4500);self.assertEqual(self.status('b'),'active')
        self.a.confirm('s',plan['id'],False);self.assertEqual(self.status('b'),'active')
        same=self.choose();self.assertEqual(same['plan']['id'],plan['id'])
        done=self.a.confirm('s',plan['id'],True)
        self.assertEqual(done['subscription_update'],{'id':'b','status':'cancelled'})
        self.assertEqual((self.status('a'),self.status('b')),('active','cancelled'))
        again=self.a.confirm('s',plan['id'],True);self.assertEqual(again['plan']['result']['receipt'],done['plan']['result']['receipt'])
        self.assertEqual(self.b.available_balance(),balance);self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0],ledger)

    def test_unconfirmed_foreign_unknown_and_expired_query_cannot_propose(self):
        with self.assertRaises(BankError):self.choose(session='other')
        with self.assertRaises(BankError):self.choose('missing')
        p=self.a.chat('other','规则：查询订阅')['plan']
        with self.assertRaises(BankError):propose_cancel(self.b,self.a,'other',{'query_plan_id':p['id'],'subscription_id':'a'})
        self.b.db.execute("UPDATE plans SET created='2000-01-01T00:00:00+08:00' WHERE id=?",(self.qid,))
        with self.assertRaisesRegex(BankError,'过期'):self.choose()

    def test_changed_query_snapshot_and_changed_pending_proposal_are_rejected(self):
        self.b.db.execute("UPDATE subscriptions SET amount=5000 WHERE id='b'")
        with self.assertRaisesRegex(BankError,'信息已变化'):self.choose()
        self.b.db.execute("UPDATE subscriptions SET amount=4500 WHERE id='b'")
        p=self.choose()['plan'];self.b.db.execute("UPDATE subscriptions SET next_due='2026-11-04' WHERE id='b'")
        result=self.a.confirm('s',p['id'],True)
        self.assertIn('信息已变化',result['message']);self.assertEqual(self.status('b'),'active')

    def test_pending_business_is_preserved_and_locked_account_cannot_propose(self):
        pending=self.a.chat('s','规则：申请银行卡')['plan']
        with self.assertRaisesRegex(BankError,'原方案已保留'):self.choose()
        self.assertEqual(self.b.get_pending('s',pending['id'])['status'],'pending')
        self.a.cancel('s',pending['id'])
        self.b.db.execute('UPDATE account SET locked=1')
        with self.assertRaisesRegex(BankError,'锁定'):self.choose()

    def test_scoped_query_does_not_allow_other_protocols(self):
        scope={'start':'2026-10-01','end':'2026-10-27','confirmed_merchant_names':['其他商户']}
        self.b.db.execute('INSERT INTO savings_subscription_scopes VALUES(?,?,?)',(self.qid,'s',dumps(scope)))
        with self.assertRaisesRegex(BankError,'范围'):self.choose()
        self.assertEqual(self.status('b'),'active')

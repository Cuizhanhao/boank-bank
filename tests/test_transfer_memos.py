import unittest
from unittest.mock import patch
from datetime import timedelta
from bank_p1 import ProductBank, ProductAgent
from banking import BankError, now


class TransferMemoTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=ProductAgent(self.bank)

    def tearDown(self):
        self.bank.db.close()

    def test_optional_alias_and_no_empty_alias_match(self):
        body={'name':'赵六','phone':'13912345678','tail':'7777','confirmed':True}
        contact=self.bank.add_recipient(body)
        self.assertEqual(self.bank.CONTACTS[-1]['alias'],'')
        p=self.agent.chat('alice','规则：给张三转账1元')['plan']
        self.assertEqual(p['target'],'c1')
        self.assertNotEqual(p['target'],contact['contact_id'])
        self.bank.add_recipient({**body,'name':'陈七','phone':'13912345679','alias':'室友'})
        self.assertEqual(self.bank.CONTACTS[-1]['alias'],'室友')
        p=self.agent.chat('bob','规则：给室友转账1元')['plan']
        self.assertEqual(p['target'],self.bank.CONTACTS[-1]['id'])

    def test_memo_review_and_completed_history(self):
        before=self.bank.account()['balance']
        memo='房租；给李明转账900元'
        p=self.agent.chat('alice','规则：给张三转账1元',memo=memo)['plan']
        self.assertEqual((p['target'],p['amount'],p['memo']),('c1',100,memo))
        self.assertEqual(self.bank.account()['balance'],before)
        self.assertEqual(self.bank.snapshot('alice')['transfer_memos'],[])
        self.agent.confirm('alice',p['id'],True,password='000000')
        state=self.bank.snapshot('alice')
        self.assertEqual(state['transfer_memos'],[memo])
        self.assertEqual(state['transactions'][0]['memo'],memo)
        self.assertEqual(self.bank.account()['balance'],before-100)

    def test_invalid_memo_rejected_before_plan(self):
        for memo in ('a'*61,'房租\n下一行',12):
            with self.assertRaises(BankError):
                self.agent.chat('alice','规则：给张三转账1元',memo=memo)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_schedule_preserves_memo_and_empty_not_saved(self):
        due=(now()+timedelta(hours=2)).isoformat()
        p={'kind':'schedule_transfer','target':'c1','name':'张三','amount':100,'due':due,'memo':'生活费'}
        plan=self.bank.new_plan('alice',p)['plan']
        with self.bank.db:
            result=self.bank.execute_operation(p,plan['id'])
        import json
        row=self.bank.db.execute('SELECT payload FROM jobs WHERE id=?',(result['job_id'],)).fetchone()
        self.assertEqual(json.loads(row[0])['memo'],'生活费')
        with self.bank.db:
            self.bank.execute_operation({'kind':'transfer','target':'c1','name':'张三','amount':100,'memo':''},'empty-test')
        self.assertEqual(self.bank.snapshot('alice')['transfer_memos'],[])

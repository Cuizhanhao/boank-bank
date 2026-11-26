import unittest
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent
from banking import BankError

class TransferPasswordTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=ProductAgent(self.bank)

    def test_missing_and_wrong_password_never_debit(self):
        p=self.agent.chat('a','给张三转账100元')['plan'];before=self.bank.available_balance()
        for password in (None,'0000','999999'):
            with self.assertRaises(BankError):self.agent.confirm('a',p['id'],True,password=password)
        self.assertEqual(self.bank.available_balance(),before)
        self.agent.confirm('a',p['id'],True,password='000000')
        self.agent.confirm('a',p['id'],True,password='000000')
        self.assertEqual(self.bank.available_balance(),before-10000)

    def test_strong_auth_still_required(self):
        p=self.agent.chat('a','给张三转账2000元')['plan'];before=self.bank.available_balance()
        self.agent.confirm('a',p['id'],True,password='000000')
        self.assertEqual(self.bank.available_balance(),before)
        code=self.bank.challenge('a',p['id'])['demo_code']
        self.agent.confirm('a',p['id'],True,code)
        self.assertEqual(self.bank.available_balance(),before-200000)

    def test_supplied_code_does_not_bypass_password_for_yellow_transfer(self):
        p=self.agent.chat('a','给张三转账100元')['plan']
        with self.assertRaises(BankError):self.agent.confirm('a',p['id'],True,'123456')
        self.assertEqual(self.bank.daily(),0)

    def test_invalid_red_code_never_debits_without_password(self):
        p=self.agent.chat('a','给张三转账2000元')['plan'];before=self.bank.available_balance()
        self.bank.challenge('a',p['id'])
        self.agent.confirm('a',p['id'],True,'invalid')
        self.assertEqual(self.bank.available_balance(),before)

    def test_wrong_password_lockout_and_no_plaintext_audit(self):
        p=self.agent.chat('a','给张三转账100元')['plan'];before=self.bank.available_balance()
        for _ in range(3):
            with self.assertRaises(BankError):self.agent.confirm('a',p['id'],True,password='928371')
        with self.assertRaises(BankError):self.agent.confirm('a',p['id'],True,password='000000')
        self.assertEqual(self.bank.available_balance(),before)
        self.assertNotIn('928371',str([tuple(r) for r in self.bank.db.execute('SELECT * FROM audit')]))

    def test_false_confirmation_and_other_session_rejected(self):
        p=self.agent.chat('a','给张三转账100元')['plan']
        with self.assertRaises(BankError):self.agent.confirm('a',p['id'],False,password='000000')
        with self.assertRaises(BankError):self.agent.confirm('b',p['id'],True,password='000000')

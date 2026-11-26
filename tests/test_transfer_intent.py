import unittest
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent


class TransferIntentTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=ProductAgent(self.bank)
        self.addCleanup(self.bank.db.close)

    def test_familiar_and_large_are_independent(self):
        small=self.agent.chat('a','给张三转账1000元')['plan']
        self.assertEqual(small['transfer_review']['intent']['relationship'],'familiar')
        self.assertFalse(small['transfer_review']['intent']['large'])
        large=self.agent.chat('b','给张三转账1000.01元')['plan']
        self.assertTrue(large['transfer_review']['intent']['large'])
        self.assertEqual(large['level'],'red')

    def test_new_recipient_requires_strong_verification_even_small(self):
        self.bank.add_recipient({'name':'赵六','phone':'13900000009','tail':'1234','confirmed':True})
        before=self.bank.account()['balance']
        plan=self.agent.chat('a','规则：给赵六转账10元')['plan']
        self.assertEqual(plan['level'],'red')
        self.assertEqual(plan['transfer_review']['intent']['relationship'],'stranger')
        self.agent.confirm('a',plan['id'],True,password='000000')
        self.assertEqual(self.bank.account()['balance'],before)

    def test_generic_intents_clarify_without_execution(self):
        for text,relation in [('本人互转','self'),('我要给自己转账','self'),('我要转给熟人','familiar'),('转给陌生人','stranger'),('我要大额转账','unspecified')]:
            result=self.agent.chat('a',text)
            self.assertEqual(result['transfer_intent']['relationship'],relation)
            self.assertNotIn('plan',result)
        self.assertEqual(self.bank.daily(),0)

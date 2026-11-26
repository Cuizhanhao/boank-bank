import unittest
from datetime import timedelta
from unittest.mock import patch
from banking import Bank, now
from bank_p1 import ProductBank
from agent import Agent


class TransferReviewTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=Agent(self.bank)
        self.addCleanup(self.bank.db.close)

    def plan(self,text,session='a'):
        return self.agent.chat(session,text)['plan']

    def test_name_phone_and_contact_alias_resolve_same_recipient(self):
        for i,name in enumerate(('张三','房东','13800000001')):
            p=self.plan('给'+name+'转账100元',str(i))
            self.assertEqual(p['target'],'c1')
            self.assertEqual(p['transfer_review']['payee']['phone'],'138****0001')

    def test_preview_is_not_debit_and_contains_fen_exactly(self):
        before=self.bank.account()['balance']
        p=self.plan('给张三转账0.01元')
        review=p['transfer_review']
        self.assertEqual(review['after_transfer'],before-1)
        self.assertEqual(review['daily_after'],1)
        self.assertEqual(review['fee'],0)
        self.assertEqual(self.bank.account()['balance'],before)
        self.assertEqual(self.bank.daily(),0)

    def test_threshold_and_live_dag_upgrade(self):
        p=self.plan('给张三转账1000元')
        self.assertEqual(p['level'],'yellow')
        q=self.plan('给李明转账0.01元','b')
        self.agent.confirm('b',q['id'],True)
        upgraded=self.bank.public_plan(self.bank.get_pending('a',p['id']))
        self.assertEqual(upgraded['level'],'red')
        self.assertIn('验证码',upgraded['dag'][3]['label'])
        self.assertEqual(upgraded['transfer_review']['daily_after'],100001)
        result=self.agent.confirm('a',p['id'],True)
        self.assertIn('验证码',result['message'])
        self.assertEqual(self.bank.daily(),1)

    def test_duplicate_warning_only_for_same_payee_amount_recent_committed(self):
        p=self.plan('给张三转账100元')
        completed=self.agent.confirm('a',p['id'],True)['plan']
        q=self.plan('给张三转账100元')
        self.assertEqual(q['transfer_review']['duplicate_matches'][0]['id'],completed['result']['receipt'])
        self.assertEqual(self.bank.daily(),10000)
        different=self.plan('给李明转账100元','b')
        self.assertEqual(different['transfer_review']['duplicate_matches'],[])
        different_amount=self.plan('给张三转账200元','c')
        self.assertEqual(different_amount['transfer_review']['duplicate_matches'],[])
        with patch('bank_v2.now',return_value=now()+timedelta(minutes=11)):
            old=self.bank.public_plan(self.bank.get_pending('a',q['id']))
        self.assertEqual(old['transfer_review']['duplicate_matches'],[])

    def test_schedule_distinguishes_authorization_from_settlement(self):
        p=self.plan('明天9点给张三转账100元')
        self.assertEqual(p['level'],'red')
        self.assertTrue(p['transfer_review']['scheduled'])
        self.assertIsNone(p['transfer_review']['after_transfer'])
        self.assertIn('不冻结',p['transfer_review']['note'])
        code=self.bank.challenge('a',p['id'])['demo_code']
        done=self.agent.confirm('a',p['id'],True,code)['plan']
        self.assertIn('尚未转账',done['outcome_label'])
        self.assertEqual(self.bank.daily(),0)

    def test_confirmation_replay_keeps_one_receipt(self):
        p=self.plan('给张三转账100元')
        a=self.agent.confirm('a',p['id'],True)['plan']
        b=self.agent.confirm('a',p['id'],True)['plan']
        self.assertEqual(a['result']['receipt'],b['result']['receipt'])
        self.assertEqual(self.bank.daily(),10000)
        self.assertEqual(b['transfer_review']['duplicate_matches'],[])
        self.assertIsNone(b['transfer_review']['after_transfer'])

    def test_bad_thousands_separator_never_infers_different_amount(self):
        for text in ('给张三转账1,2元','给张三转账10,00元','给张三转账1,,000元'):
            self.assertIsNone(Bank.parse_amount(text))
        self.assertEqual(Bank.parse_amount('给张三转账1,000.01元'),100001)

    def test_missing_recipient_or_ambiguous_amount_does_not_plan(self):
        for i,text in enumerate(('转账500元','给陌生人转账500元','给张三和李明转账500元','给张三转账500或600元','给张三转账1,2元')):
            self.assertNotIn('plan',self.agent.chat(str(i),text))
        self.assertEqual(self.bank.daily(),0)


import json
import unittest
from unittest.mock import patch
from agent import Agent
from bank_p1 import ProductBank
from dialogue_focus import normalize_amendment, focus_from_turns


class DialogueFocusTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=Agent(self.bank)

    def test_natural_amendments_revoke_old_challenge_without_payment(self):
        for text in ['金额改成200元','那就改成200元吧','请把这笔转账的金额调整到200元','收款人换成李明']:
            with self.subTest(text=text):
                session=text
                p=self.agent.chat(session,'给张三转账2000元')['plan']
                self.bank.challenge(session,p['id'])
                result=self.agent.chat(session,text)
                old=self.bank.get_pending(session,p['id'])
                self.assertNotEqual(result['plan']['id'],p['id'])
                self.assertIsNone(old['otp_hash'])
                self.assertEqual(result['plan']['status'],'pending')
                self.assertEqual(result['plan']['amount'],200000 if '李明' in text else 20000)
                self.assertEqual(result['plan']['target'],'c2' if '李明' in text else 'c1')
                self.assertEqual(self.bank.daily(),0)

    def test_ambiguous_or_conditional_edits_not_normalized(self):
        for text in ['不要改成200元','如果有钱改成200元','金额可以改成200元吗','先查余额然后改成200元','转200元']:
            self.assertIsNone(normalize_amendment(text))

    def test_unknown_payee_does_not_silently_keep_old_payee(self):
        p=self.agent.chat('a','给张三转账100元')['plan']
        result=self.agent.chat('a','收款人换成未知的人200元')
        self.assertEqual(result['plan']['id'],p['id'])
        self.assertEqual(result['plan']['amount'],10000)

    def test_only_unresolved_questions_form_focus(self):
        a={'user':'给房东转账','dialogue_kind':'clarify','question':'多少钱？','recipient_refs':['c1']}
        b={'user':'500元','dialogue_kind':'clarify','question':'请核实对象'}
        self.assertEqual(focus_from_turns([a,b])['user_inputs'],['给房东转账','500元'])
        self.assertFalse(focus_from_turns([a,{'user':'查询余额'}])['inherit_slots'])
        self.assertFalse(focus_from_turns([a,{'user':'怎么使用','dialogue_kind':'explain'}])['inherit_slots'])

    def test_empty_model_reply_retains_followup_in_semantic_memory(self):
        with patch.object(self.agent.planner,'plan',return_value=(None,'model')):
            result=self.agent.chat('a','给房东转钱')
        self.assertEqual(result['dialogue'],'clarify')
        with patch.object(self.agent.planner,'plan',return_value=(None,'model')) as planner:
            self.agent.chat('a','500元')
        context=planner.call_args.args[2][0]
        facts=json.loads(context.split('：',1)[1])
        self.assertEqual(facts['current_dialogue_focus']['state'],'awaiting_details')
        self.assertIn('给房东转钱',facts['current_dialogue_focus']['user_inputs'])
        self.assertEqual(self.bank.daily(),0)

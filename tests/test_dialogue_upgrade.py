import json
import unittest
from datetime import timedelta
from unittest.mock import MagicMock, patch
from agent import Agent
from banking import BankError, now
from bank_p1 import ProductBank
from planner import Planner


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=Agent(self.bank)
        self.addCleanup(self.bank.db.close)

    def model_reply(self,output):
        planner=Planner();planner.provider='cloud';planner.endpoint='https://api.deepseek.com/chat/completions';planner.model='test';planner.key='fake'
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(output)}}]}).encode()
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=response
            return planner.plan('test')[0]

    def test_concrete_question_and_explanation_are_accepted(self):
        for kind,text in [('clarify','请问你要给房东转多少钱？'),('explain','我可以帮你查询账单并规划转账，资金操作需要你核对操作卡片。')]:
            result=self.model_reply({'nodes':[],'dialogue':{'kind':kind,'message':text}})
            self.assertEqual(result['dialogue']['message'],text)

    def test_model_prose_cannot_claim_transaction_success_or_request_credentials(self):
        for text in ['已成功转账','你的余额是100元','交易限额为两万元','请告诉我验证码','打开https://bad.invalid继续']:
            with self.assertRaises(BankError):
                self.model_reply({'nodes':[],'dialogue':{'kind':'explain','message':text}})

    def test_general_capability_examples_are_not_mistaken_for_account_facts(self):
        text='可以查询卡片限额，或说“给房东转500元”。资金操作仍需在页面核对。我不能提供验证码或密码。'
        result=self.model_reply({'nodes':[],'dialogue':{'kind':'explain','message':text}})
        self.assertEqual(result['dialogue']['message'],text)

    def test_mixed_dialogue_and_tools_and_unknown_fields_are_rejected(self):
        node={'id':'a','tool':'balance','args':{},'depends_on':[]}
        for output in [{'nodes':[node],'dialogue':{'kind':'clarify','message':'请问金额？'}},{'nodes':[],'dialogue':{'kind':'execute','message':'开始'}},{'nodes':[],'dialogue':{'kind':'clarify','message':'请问金额？','confirmed':True}}]:
            with self.assertRaises(BankError):self.model_reply(output)

    def test_clarification_is_context_not_execution(self):
        self.agent.planner.provider='cloud'
        with patch.object(self.agent.planner,'plan',return_value=({'dialogue':{'kind':'clarify','message':'请问给房东转多少钱？'}},'model')):
            result=self.agent.chat('a','给房东转钱')
        self.assertNotIn('plan',result)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        with patch.object(self.agent.planner,'plan',return_value=(None,'model')) as planner:
            self.agent.chat('a','500元')
            context=planner.call_args.args[2]
        self.assertIn('给房东转钱',context[0]);self.assertIn('请问给房东转多少钱',context[0])

    def test_recent_context_expires_and_is_session_scoped(self):
        self.agent.chat('a','查询银行卡限额')
        with patch.object(self.agent.planner,'plan',return_value=(None,'model')) as planner:
            self.agent.chat('b','这是什么')
            self.assertEqual(planner.call_args.args[2],[])
            with patch('agent.now',return_value=now()+timedelta(minutes=11)):
                self.agent.chat('a','这是什么')
                self.assertEqual(planner.call_args.args[2],[])

    def test_raw_result_and_secrets_are_not_saved_in_model_memory(self):
        with patch.object(self.agent,'_chat',return_value={'view':'overview','message':'余额999999，验证码123456'}):
            self.agent.chat('a','密码123456')
        memory=self.bank.db.execute("SELECT payload FROM agent_memory WHERE session='a'").fetchone()[0]
        self.assertNotIn('123456',memory);self.assertNotIn('999999',memory)

    def test_read_queries_leave_pending_write_and_otp_unchanged(self):
        p=self.agent.chat('a','给张三转账2000元')['plan']
        self.bank.challenge('a',p['id'])
        before=dict(self.bank.get_pending('a',p['id']))
        result=self.agent.chat('a','查询银行卡限额然后查询余额')
        after=dict(self.bank.get_pending('a',p['id']))
        self.assertIn('原待办保留',result['message'])
        self.assertEqual(before,after)
        self.assertEqual(self.bank.daily(),0)
        self.assertNotIn('clear_plan',result)

    def test_second_write_cannot_replace_pending_operation(self):
        p=self.agent.chat('a','给张三转账100元')['plan']
        result=self.agent.chat('a','给李明转账200元')
        self.assertEqual(result['plan']['id'],p['id'])
        self.assertEqual(result['plan']['target'],'c1')
        self.assertEqual(result['plan']['amount'],10000)
        self.assertEqual(result['workflow_focus']['status'],'waiting')
        self.assertEqual(self.bank.daily(),0)
        self.assertEqual(self.bank.get_pending('a',p['id'])['status'],'pending')

    def test_paused_chain_is_returned_without_auto_resume(self):
        first=self.agent.chat('a','给张三转账100元')
        self.agent.control('a',first['workflow_id'],'pause')
        result=self.agent.chat('a','给李明转账200元')
        self.assertEqual(result['workflow_focus']['id'],first['workflow_id'])
        self.assertEqual(result['workflow_focus']['status'],'paused')
        self.assertNotIn('plan',result)
        self.assertEqual(self.bank.daily(),0)

    def test_cancel_loss_before_execution_only_cancels_pending_loss(self):
        p=self.agent.chat('a','挂失储蓄卡')['plan']
        self.agent.chat('a','取消挂失')
        self.assertEqual(self.bank.get_pending('a',p['id'])['status'],'cancelled')
        self.assertEqual(self.bank.snapshot()['cards'][0]['status'],'active')

    def test_cancel_loss_after_execution_proposes_unlock_with_strong_auth(self):
        with self.bank.db:self.bank.db.execute("UPDATE cards SET status='lost' WHERE id='card1'")
        p=self.agent.chat('a','取消挂失')['plan']
        self.assertEqual(p['kind'],'card_unlock');self.assertEqual(p['level'],'red')
        self.assertEqual(self.bank.snapshot()['cards'][0]['status'],'lost')

    def test_cancellation_clears_recent_memory(self):
        self.agent.chat('a','查询银行卡限额');self.agent.chat('a','取消')
        self.assertIsNone(self.bank.db.execute("SELECT * FROM agent_memory WHERE session='a'").fetchone())

    def test_custom_recipient_survives_amount_followup_without_address_book(self):
        self.bank.CONTACTS=[{'id':'custom1','name':'测试房主','alias':'新房东','phone':'13912345678','tail':'5678'},
                            {'id':'custom2','name':'不相关联系人','alias':'同学','phone':'13812345678','tail':'5679'}]
        self.agent.planner.provider='cloud'
        reply=({'dialogue':{'kind':'clarify','message':'要给新房东转多少元？'}},'model')
        with patch.object(self.agent.planner,'plan',return_value=reply):self.agent.chat('a','给新房东转钱')
        with patch.object(self.agent.planner,'plan',return_value=(None,'model')) as planner:
            self.agent.chat('a','五百元')
            context=planner.call_args.args[2][0]
        self.assertIn('custom1',context)
        self.assertNotIn('custom2',context)
        self.assertNotIn('13912345678',context)
        self.assertEqual(self.bank.daily(),0)

    def test_unrelated_topic_does_not_inherit_bill_followup(self):
        self.agent.chat('a','今天花了多少钱')
        self.agent.chat('a','查询余额')
        with patch.object(self.agent.planner,'plan',return_value=(None,'model')) as planner:
            result=self.agent.chat('a','那昨天呢')
        planner.assert_called_once()
        self.assertNotIn('report',result)

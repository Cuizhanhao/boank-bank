import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent
from banking import now
from dialogue_focus import contextual_scope_reply


class AnalysisFollowupTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=ProductAgent(self.bank)
        self.agent.planner.provider='cloud'

    def ask(self, session='a'):
        response={'dialogue':{'kind':'clarify','message':'你想先看消费还是订阅？'}}
        with patch.object(self.agent.planner,'plan',return_value=(response,'model')):
            self.agent.chat(session,'看看哪里能省钱')

    def test_consumption_is_answer_to_question_not_a_new_rule_query(self):
        self.ask()
        response={'dialogue':{'kind':'clarify','message':'想分析本月还是近三个月的消费，寻找可调整的支出？'}}
        with patch.object(self.agent.planner,'plan',return_value=(response,'model')) as planner:
            result=self.agent.chat('a','消费')
        planner.assert_called_once()
        self.assertIn('寻找可调整',result['message'])
        facts=json.loads(planner.call_args.args[2][0].split('：',1)[1])
        self.assertIn('看看哪里能省钱',facts['current_dialogue_focus']['user_inputs'])
        self.assertEqual(facts['followup_resolution']['reply'],'消费')
        self.assertEqual(facts['followup_resolution']['authorization'],'none')
        self.assertNotIn('plan',result)

    def test_time_answer_keeps_saving_goal_and_analysis_observes_real_bills(self):
        self.ask()
        with patch.object(self.agent.planner,'plan',return_value=({'dialogue':{'kind':'clarify','message':'分析哪段时间的消费？'}},'model')):
            self.agent.chat('a','消费')
        today=now().date();args={'start':today.replace(day=1).isoformat(),'end':today.isoformat()}
        observe={'observe':[{'id':'n1','tool':'bills','args':args,'depends_on':[]}]}
        answer={'dialogue':{'kind':'explain','message':'可以先核对餐饮和购物里可调整的支出，必要支出不建议机械削减。'}}
        with patch.object(self.agent.planner,'plan',return_value=(observe,'model')) as planner,patch.object(self.agent.planner,'model_plan',return_value=answer) as continuation:
            result=self.agent.chat('a','本月')
        planner.assert_called_once();continuation.assert_called_once()
        self.assertIn('看看哪里能省钱',str(planner.call_args.args[2]))
        facts=continuation.call_args.kwargs['observations'][0]['facts']
        self.assertEqual(facts['expense'],self.bank.report(**args)['report']['expense'])
        self.assertEqual(facts['start'],args['start'])
        self.assertIn('可调整',result['message'])
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_subscription_answer_is_context_not_cancellation_or_confirmation(self):
        self.ask()
        before=[tuple(r) for r in self.bank.db.execute('SELECT * FROM subscriptions')]
        nodes=[{'id':'n1','tool':'subscription_list','args':{},'depends_on':[]}]
        with patch.object(self.agent.planner,'plan',return_value=(nodes,'model')) as planner:
            result=self.agent.chat('a','先看订阅')
        planner.assert_called_once()
        self.assertEqual(result['plan']['kind'],'subscription_list')
        self.assertEqual(result['plan']['status'],'pending')
        self.assertEqual([tuple(r) for r in self.bank.db.execute('SELECT * FROM subscriptions')],before)

    def test_explicit_new_query_and_standalone_consumption_keep_existing_behavior(self):
        self.ask()
        with patch.object(self.agent.planner,'plan') as planner:
            result=self.agent.chat('a','查询本月消费')
            planner.assert_not_called()
        self.assertIn('report',result)
        with patch.object(self.agent.planner,'plan') as planner:
            result=self.agent.chat('a','消费')
            planner.assert_not_called()
        self.assertIn('哪段时间',result['message'])

    def test_scoped_to_session_and_memory_expiration(self):
        self.ask()
        with patch.object(self.agent.planner,'plan') as planner:
            self.assertIn('哪段时间',self.agent.chat('b','消费')['message'])
            with patch('agent.now',return_value=now()+timedelta(minutes=11)):
                self.assertIn('哪段时间',self.agent.chat('a','消费')['message'])
            planner.assert_not_called()

    def test_rule_prefix_is_respected(self):
        self.ask()
        with patch.object(self.agent.planner,'plan') as planner:
            result=self.agent.chat('a','规则：消费')
            planner.assert_not_called()
        self.assertIn('哪段时间',result['message'])

    def test_analysis_preserves_pending_transfer_and_its_challenge(self):
        self.agent.planner.provider='rules'
        plan=self.agent.chat('a','给张三转账2000元')['plan']
        self.bank.challenge('a',plan['id'])
        before=dict(self.bank.get_pending('a',plan['id']))
        self.agent.planner.provider='cloud';self.ask()
        with patch.object(self.agent.planner,'plan',return_value=({'dialogue':{'kind':'clarify','message':'可以先分析本月消费，寻找可调整的支出。'}},'model')):
            self.agent.chat('a','消费')
        self.assertEqual(dict(self.bank.get_pending('a',plan['id'])),before)
        self.assertEqual(self.bank.daily(),0)

    def test_scope_helper_never_treats_write_commands_as_short_answers(self):
        turns=[{'user':'哪里能省钱','dialogue_kind':'clarify','question':'先看消费还是订阅？'}]
        for text in ('消费','先看消费','订阅','先看订阅','本月','近三个月'):
            self.assertTrue(contextual_scope_reply(text,turns),text)
        for text in ('查询本月消费','消费然后转账100元','确认','取消订阅','验证码123456','规则：消费','看看余额'):
            self.assertFalse(contextual_scope_reply(text,turns),text)
        self.assertFalse(contextual_scope_reply('消费',turns+[{'user':'查余额','query_topic':'balance'}]))

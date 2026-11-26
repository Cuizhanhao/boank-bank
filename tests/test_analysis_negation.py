import json
import unittest
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent
from banking import BankError, now
from intent_conditions import readonly_analysis_request


class AnalysisNegationTests(unittest.TestCase):
    prompt='分析本月消费，找出两项可能调整的支出，说明依据，不要把必要开支直接当成浪费。'

    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=ProductAgent(self.bank)
        self.agent.planner.provider='cloud'

    def bills(self):
        end=now().date()
        return [{'id':'n1','tool':'bills','args':{'start':end.replace(day=1).isoformat(),'end':end.isoformat()},'depends_on':[]}]

    def test_constraints_on_analysis_are_not_cancellation(self):
        for text in [self.prompt,'看看本月消费，不要乱猜原因','分析流水，先别把必要支出当浪费','只分析本月消费，不要取消订阅','查询本月消费，不想机械削减房租']:
            self.assertTrue(readonly_analysis_request(text),text)
        for text in ['不要分析本月消费','我不想让你分析本月消费','先别查询消费','暂不查看流水','不要转账','不取消订阅','分析本月消费，不要浪费，然后转给房东100元','如果有钱就调整限额，不要查询消费']:
            self.assertFalse(readonly_analysis_request(text),text)

    def test_exact_prompt_queries_facts_then_gets_model_suggestions(self):
        answer={'dialogue':{'kind':'explain','message':'可先核对餐饮与购物中的可选支出；必要支出不应机械削减。'}}
        with patch.object(self.agent.planner,'plan',return_value=(self.bills(),'model')) as plan,patch.object(self.agent.planner,'model_plan',return_value=answer) as explain:
            result=self.agent.chat('a',self.prompt)
        plan.assert_called_once();explain.assert_called_once()
        self.assertIn('可选支出',result['message'])
        self.assertEqual(result['display_message'],answer['dialogue']['message'])
        self.assertEqual(result['response_style'],'model-concise')
        self.assertNotIn('2026-',result['display_message'])
        self.assertEqual(result['grounding_details'][0]['tool'],'bills')
        self.assertIn('消费',result['grounding_details'][0]['message'])
        observed=explain.call_args.kwargs['observations'][0]['facts']
        self.assertIn('categories',observed);self.assertIn('expense',observed)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        memory=json.loads(self.bank.db.execute("SELECT payload FROM agent_memory WHERE session='a'").fetchone()[0])
        self.assertEqual(memory[-1]['user'],self.prompt)

    def test_actual_negation_still_does_not_call_model(self):
        with patch.object(self.agent.planner,'plan') as planner:
            result=self.agent.chat('a','不要分析本月消费')
        planner.assert_not_called();self.assertIn('否定或暂缓',result['message'])

    def test_readonly_analysis_rejects_model_write_before_or_after_observation(self):
        write=[{'id':'n1','tool':'subscription_cancel','args':{'target':'sub1'},'depends_on':[]}]
        for first,second in [(write,None),(self.bills(),write)]:
            with patch.object(self.agent.planner,'plan',return_value=(first,'model')),patch.object(self.agent.planner,'model_plan',return_value=second):
                with self.assertRaisesRegex(BankError,'只读查询范围'):self.agent.chat('a',self.prompt)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_existing_transfer_challenge_is_preserved(self):
        self.agent.planner.provider='rules'
        p=self.agent.chat('a','给张三转账2000元')['plan'];self.bank.challenge('a',p['id'])
        before=dict(self.bank.get_pending('a',p['id']));self.agent.planner.provider='cloud'
        with patch.object(self.agent.planner,'plan',return_value=(self.bills(),'model')),patch.object(self.agent.planner,'model_plan',return_value={'dialogue':{'kind':'explain','message':'先核对可调整支出，不自动改变任何业务。'}}):
            self.agent.chat('a',self.prompt)
        self.assertEqual(dict(self.bank.get_pending('a',p['id'])),before)
        self.assertEqual(self.bank.daily(),0)

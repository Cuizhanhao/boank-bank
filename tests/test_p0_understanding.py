import json
import unittest
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent
from banking import now, BankError


class UnderstandingTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=ProductAgent(self.bank)
        self.agent.planner.provider='cloud'

    def analysis(self,text):
        today=now().date().isoformat()
        nodes=[{'id':'n1','tool':'bills','args':{'start':today[:8]+'01','end':today},'depends_on':[]}]
        answer={'dialogue':{'kind':'explain','message':'依据已记录消费，先核对购物中的可选支出；不能据分类判断必要性。'}}
        with patch.object(self.agent.planner,'plan',return_value=(nodes,'model')) as initial,patch.object(self.agent.planner,'model_plan',return_value=answer) as continuation:
            result=self.agent.chat('p0',text)
        return result,initial,continuation

    def test_completed_analysis_keeps_goal_and_constraints_over_repeated_refinements(self):
        self.analysis('分析本月消费，看看哪里能省钱')
        for text in ['只看本月，不要把房租当成浪费','只看餐饮','那购物呢','先看本周','只看今天']:
            result,initial,continuation=self.analysis(text)
            initial.assert_called_once();continuation.assert_called_once()
            context=initial.call_args.args[2][0]
            self.assertIn('哪里能省钱',context)
            self.assertNotIn('plan',result)
        memory=json.loads(self.bank.db.execute("SELECT payload FROM agent_memory WHERE session='p0'").fetchone()[0])
        self.assertIn('房租',str(memory[-1]['analysis_context']))

    def test_analysis_followup_cannot_create_write_even_if_model_proposes_it(self):
        self.analysis('分析本月消费，看看哪里能省钱')
        nodes=[{'id':'n1','tool':'transfer','args':{'target':'c1','amount':10000},'depends_on':[]}]
        with patch.object(self.agent.planner,'plan',return_value=(nodes,'model')):
            with self.assertRaises(BankError):self.agent.chat('p0','只看本月')
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_complex_keyword_query_reaches_model(self):
        explanation={'dialogue':{'kind':'clarify','message':'请明确希望了解的内容。'}}
        for text in ['解释一下我的风险测评等级意味着什么','为什么查询卡号要输入密码','黄金和短债有什么区别']:
            with patch.object(self.agent.planner,'plan',return_value=(explanation,'model')) as model:
                result=self.agent.chat('new',text)
            model.assert_called_once();self.assertNotIn('ui_action',result)

    def test_tool_observation_contains_bounded_evidence_and_product_terms(self):
        today=now().date().isoformat()
        facts=self.agent.planning_facts('bills',{'start':today[:8]+'01','end':today})
        self.assertLessEqual(len(facts['expense_samples']),20)
        self.assertIn('scope',facts)
        products=self.agent.planning_facts('products',{})['products']
        self.assertIn('name',products[0]);self.assertIn('holding_days',products[0])

    def test_operation_questions_cannot_become_writes(self):
        nodes=[{'id':'n1','tool':'transfer','args':{'target':'c1','amount':10000},'depends_on':[]}]
        for text in ['取消订阅有什么影响','怎么取消云盘订阅','黄金和短债有什么区别']:
            with patch.object(self.agent.planner,'plan',return_value=(nodes,'model')):
                with self.assertRaises(BankError):self.agent.chat('consult',text)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_clarification_options_are_grounded_not_authorization(self):
        from dialogue_focus import clarification_options
        self.assertEqual(clarification_options('看本月还是近三个月？',[]),['本月','近三个月'])
        self.assertEqual(clarification_options('确认转账还是跳过验证？',[]),[])
        self.assertEqual(clarification_options('要转给哪位收款人：周宁还是陈越？',[{'name':'周宁'},{'name':'陈越'},{'name':'林悦'}]),['周宁','陈越'])

    def test_model_failure_keeps_goal_for_explicit_retry_without_writes(self):
        with patch.object(self.agent.planner,'plan',side_effect=BankError('模型调用失败，未创建任务')):
            with self.assertRaises(BankError):self.agent.chat('retry','分析本月消费，找两处省钱空间')
        memory=self.bank.db.execute("SELECT payload FROM dialogue_context WHERE session='retry'").fetchone()[0]
        self.assertIn('省钱',memory)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

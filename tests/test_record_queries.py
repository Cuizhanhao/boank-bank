import json
import unittest
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent
from record_queries import query_intent, query_records
from planner import validate_nodes, READ_TOOLS


class RecordQueryTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=ProductAgent(self.bank)

    def test_queries_need_no_model_and_never_create_payment(self):
        for text in ['查看我的持仓','我的理财什么时候能赎回','查看最近转账记录','查询预约状态','查看收款人列表']:
            with self.subTest(text=text),patch.object(self.agent.planner,'plan',side_effect=AssertionError('model not needed')):
                result=self.agent.chat('a',text)
                self.assertIn('query_topic',result)
                self.assertNotIn('plan',result)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_holdings_and_unlock_come_from_records(self):
        self.bank.db.execute("INSERT OR REPLACE INTO holdings VALUES('p2',12345)")
        self.bank.db.execute("INSERT OR REPLACE INTO position_unlock VALUES('p2','2099-01-01T00:00:00+08:00')")
        result=self.agent.chat('a','查看我的持仓')
        self.assertIn('123.45',result['message'])
        self.assertIn('2099-01-01',result['message'])
        follow=self.agent.chat('a','什么时候能赎回')
        self.assertEqual(follow['query_topic'],'holdings_query')

    def test_transfer_pending_not_reported_as_success_or_leaked(self):
        plan=self.agent.chat('a','给张三转账2000元')['plan']
        before=dict(self.bank.get_pending('a',plan['id']))
        result=self.agent.chat('a','查看最近转账记录')
        self.assertIn('待确认',result['message'])
        self.assertNotIn('已在本地模拟账本记账',result['message'])
        self.assertEqual(dict(self.bank.get_pending('a',plan['id'])),before)
        other=self.agent.chat('b','查看最近转账记录')
        self.assertIn('没有转账办理记录',other['message'])
        self.assertNotIn('2,000.00',other['message'])

    def test_query_does_not_hide_last_business(self):
        self.agent.chat('a','给张三转账200元')
        self.agent.chat('a','查看我的风险测评等级')
        result=self.agent.chat('a','刚才转账成功了吗')
        self.assertIn('尚未执行',result['message'])

    def test_holdings_observable_without_private_answers(self):
        nodes=[{'id':'n1','tool':'holdings_query','args':{},'depends_on':[]}]
        validate_nodes(nodes)
        self.assertIn('holdings_query',READ_TOOLS)
        facts,_=self.agent.observe_for_plan('a',nodes)
        self.assertIn('holdings',facts[0]['facts'])

    def test_no_swallowing_writes_or_compounds(self):
        for text in ['查看持仓然后赎回100元','帮我赎回持仓','赎回持仓100元','不要查询转账记录','查看持仓并且转给张三100元']:
            self.assertIsNone(query_intent(text),text)

    def test_subscriptions_still_require_confirmation(self):
        result=self.agent.chat('a','查询订阅')
        self.assertEqual(result['plan']['status'],'pending')
        self.assertNotIn('subscription_list',READ_TOOLS)

    def test_read_tasks_do_not_appear_as_business(self):
        self.agent.chat('a','查看我的持仓')
        result=query_records(self.bank,'a','task_status')
        self.assertIn('暂无业务办理',result['message'])

    def test_followup_is_session_scoped(self):
        self.agent.chat('a','查看最近转账记录')
        with patch.object(self.agent.planner,'plan',return_value=(None,'model')) as plan:
            self.agent.chat('b','现在怎么样了')
        plan.assert_called_once()

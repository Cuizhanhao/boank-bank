import json
import unittest
from unittest.mock import patch
from agent import Agent
from bank_p1 import ProductBank
from planner import validate_nodes, READ_TOOLS
from risk_fixtures import risk_answers


class AssessmentQueryTests(unittest.TestCase):
    def setUp(self):
        self.bank = ProductBank(':memory:')
        self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ', {'BANK_MODEL_PROVIDER': 'rules'}):
            self.agent = Agent(self.bank)

    def test_unassessed_does_not_invent_level(self):
        result = self.agent.chat('a', '查看我的风险测评等级')
        self.assertIn('尚未查询到', result['message'])
        self.assertNotIn('C3', result['message'])
        self.assertEqual(result['suggested_actions'], ['重新风险测评'])

    def test_valid_and_followup_without_model(self):
        self.bank.assess(risk_answers())
        with patch.object(self.agent.planner, 'plan', side_effect=AssertionError('unneeded model')):
            result = self.agent.chat('a', '查看我的风险测评等级')
            self.assertIn('当前测评等级', result['message'])
            self.assertIn('有效期至', result['message'])
            self.assertIn('暂不需要', self.agent.chat('a', '需要重测吗')['message'])

    def test_expired_record_is_not_current(self):
        self.bank.assess(risk_answers())
        self.bank.db.execute("UPDATE risk_assessment SET expires_at='2020-01-01T00:00:00+00:00'")
        result = self.agent.chat('a', '查看我的风险测评等级')
        self.assertIn('上次测评等级', result['message'])
        self.assertIn('需要重新测评', result['message'])

    def test_pending_payment_preserved(self):
        plan = self.agent.chat('a', '给张三转账2000元')['plan']
        self.bank.challenge('a', plan['id'])
        before = dict(self.bank.get_pending('a', plan['id']))
        result = self.agent.chat('a', '查看我的风险测评等级')
        self.assertIn('原待办保留', result['message'])
        self.assertEqual(dict(self.bank.get_pending('a', plan['id'])), before)
        self.assertEqual(self.bank.daily(), 0)

    def test_tool_available_to_model_observation_without_answers(self):
        self.bank.assess(risk_answers())
        nodes = [{'id': 'n1', 'tool': 'assessment_status', 'args': {}, 'depends_on': []}]
        self.assertIn('assessment_status', READ_TOOLS)
        validate_nodes(nodes)
        facts, _ = self.agent.observe_for_plan('a', nodes)
        self.assertTrue(facts[0]['facts']['valid'])
        self.assertNotIn('choices', json.dumps(facts))
        self.assertNotIn('answers', json.dumps(facts))

    def test_followup_does_not_cross_session(self):
        self.agent.chat('a', '查看我的风险测评等级')
        with patch.object(self.agent.planner, 'plan', return_value=(None, 'model')) as model:
            self.agent.chat('b', '需要重测吗')
        model.assert_called_once()

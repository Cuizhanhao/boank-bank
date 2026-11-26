import unittest
from unittest.mock import Mock
from agent import Agent
from bank_v2 import ServiceBank
from intent_conditions import balance_threshold


class ConditionalIntentTests(unittest.TestCase):
    def test_conditions_never_become_unconditional_proposals(self):
        for text in [
            '先查询可用余额，若超过一千万元才给房东转100元；条件不满足则结束',
            '先查可用余额，只有可用余额超过一千万元才转给房东100元，否则不要转账',
            '如果可用余额超过100元才给房东转100元，否则不要转账',
            '如果余额不超过100元，给房东转100元',
            '如果余额超过100元或者明天发工资，给房东转100元']:
            with self.subTest(text=text):
                bank=ServiceBank(':memory:')
                try:
                    planner=Mock(provider='cloud');agent=Agent(bank,planner)
                    before=bank.available_balance();r=agent.chat('test',text)
                    self.assertTrue(r['condition_check']['write_blocked'])
                    if '一千万' in text:self.assertIs(r['condition_check']['satisfied'],False)
                    self.assertNotIn('plan',r);planner.plan.assert_not_called()
                    self.assertEqual(bank.available_balance(),before)
                    self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
                finally:bank.db.close()

    def test_full_condition_threshold_only(self):
        self.assertEqual(balance_threshold('先查询可用余额，若超过一千万元才给房东转100元；条件不满足则结束'),1000000000)
        self.assertIsNone(balance_threshold('如果余额不超过100元就转账'))

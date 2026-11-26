from risk_fixtures import risk_answers
import unittest
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent
from planner import rule_tool

class GoldTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}): self.agent=ProductAgent(self.bank)
    def tearDown(self): self.bank.db.close()
    def test_gold_discovery_and_rules(self):
        self.assertEqual(self.agent.chat('a','我要买黄金')['ui_action'],'gold')
        self.assertEqual(rule_tool('买黄金100元'),('invest',{'target':'p4','amount':10000}))
        self.assertEqual(rule_tool('赎回黄金100元'),('redeem',{'target':'p4','amount':10000}))
        self.assertIn('不支持',self.agent.chat('a','买黄金10克')['message'])
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
    def test_gold_risk_minimum_strong_auth_and_redemption(self):
        payload={'kind':'invest','target':'p4','name':'黄金配置','amount':10000}
        self.assertIn('风险测评',self.bank.new_plan('a',payload)['message'])
        self.bank.assess(risk_answers(2))
        self.assertIn('高于',self.bank.new_plan('a',payload)['message'])
        self.bank.assess(risk_answers(3))
        self.assertIn('起购',self.bank.new_plan('a',{**payload,'amount':100})['message'])
        p=self.agent.chat('a','规则：买黄金100元')['plan'];self.assertEqual(p['level'],'red')
        before=self.bank.account()['balance'];self.agent.confirm('a',p['id'],True)
        self.assertEqual(self.bank.account()['balance'],before)
        code=self.bank.challenge('a',p['id'])['demo_code'];self.agent.confirm('a',p['id'],True,code)
        self.assertEqual(self.bank.db.execute("SELECT amount FROM holdings WHERE product='p4'").fetchone()[0],10000)
        p=self.agent.chat('a','规则：赎回黄金100元')['plan'];self.assertEqual(p['level'],'red')
        code=self.bank.challenge('a',p['id'])['demo_code'];self.agent.confirm('a',p['id'],True,code)
        self.assertEqual(self.bank.account()['balance'],before-10000)
        self.assertEqual(self.bank.snapshot('a')['jobs'][0]['status'],'scheduled')

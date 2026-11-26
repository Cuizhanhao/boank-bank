import unittest
from bank_p1 import ProductBank
from planner import rule_tool
from risk_fixtures import risk_answers


class WealthExpansionTests(unittest.TestCase):
    def test_catalog_and_rules(self):
        self.assertEqual(len(ProductBank.PRODUCTS),7)
        for p in ProductBank.PRODUCTS:
            self.assertIn('category',p)
            self.assertGreaterEqual(p['holding_days'],0)
            self.assertEqual(p['settlement_days'],1)
            self.assertEqual(rule_tool('申购'+p['name']+'1000元'),('invest',{'target':p['id'],'amount':100000}))

    def test_new_product_review_and_holding_lock(self):
        bank=ProductBank(':memory:');self.addCleanup(bank.db.close)
        bank.assess(risk_answers(3))
        payload={'kind':'invest','target':'p5','name':'短债优选','amount':10000}
        p=bank.new_plan('a',payload)['plan']
        self.assertEqual(p['level'],'red')
        self.assertIn('最低持有 7 天',p['details'])
        self.assertIn('预计可用',p['details'])
        before=bank.account()['balance']
        code=bank.challenge('a',p['id'])['demo_code']
        bank.confirm('a',p['id'],True,code)
        self.assertEqual(bank.account()['balance'],before-10000)
        self.assertIn('持有期',bank.validate_operation({**payload,'kind':'redeem'}))

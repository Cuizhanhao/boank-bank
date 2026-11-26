import unittest
from banking import BankError
from bank_p1 import ProductBank
from risk_assessment import evaluate, questionnaire, VERSION, ITEMS
from risk_fixtures import risk_answers


class RiskQuestionnaireTests(unittest.TestCase):
    def test_broker_reference_band_boundaries_and_dimension_totals(self):
        paths={0:[]}
        for i,item in enumerate(ITEMS):
            options=[3] if i==14 else [1] if i==16 else range(4)
            paths={total+item[3][choice]:answers+[choice] for total,answers in paths.items() for choice in options}
        for score,level in [(19,1),(20,2),(36,2),(37,3),(53,3),(54,4),(82,4),(83,5)]:
            result=evaluate({'version':VERSION,'choices':paths[score],'capacity':True,'truthful':True})
            self.assertEqual(result['base_level'],level)
            self.assertEqual(sum(d['score'] for d in result['dimensions'].values()),score)
            self.assertEqual(sum(d['maximum'] for d in result['dimensions'].values()),100)

    def test_v1_results_not_silently_reused(self):
        import json
        bank=ProductBank(':memory:');self.addCleanup(bank.db.close)
        bank.assess(risk_answers())
        row=bank.db.execute('SELECT result FROM risk_assessment_result').fetchone()
        result=json.loads(row[0]);result['version']='boan-sac-reference-2026-v1'
        bank.db.execute('UPDATE risk_assessment_result SET result=?',(json.dumps(result),))
        self.assertFalse(bank.account()['assessment']['valid'])
        self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM risk_assessment_result').fetchone()[0],1)

    def test_schema_and_levels(self):
        self.assertEqual(len(questionnaire()['questions']), 20)
        self.assertEqual(evaluate(risk_answers(1))['level'], 1)
        self.assertEqual(evaluate(risk_answers(2))['level'], 2)
        self.assertGreaterEqual(evaluate(risk_answers(3))['level'], 3)

    def test_lowest_overrides_high_score_and_blocks_purchase(self):
        bank=ProductBank(':memory:');self.addCleanup(bank.db.close)
        answers=risk_answers(3);answers['choices'][14]=0
        result=bank.assess(answers)['assessment']
        self.assertTrue(result['lowest']);self.assertEqual(result['level'],1)
        self.assertIn('最低风险',bank.validate_operation({'kind':'invest','target':'p1','name':'安心现金','amount':10000}))

    def test_capacity_and_minor_protection(self):
        answers=risk_answers(3);answers['capacity']=False
        self.assertTrue(evaluate(answers)['lowest'])
        self.assertFalse(evaluate(answers)['eligible'])
        answers=risk_answers(3);answers['choices'][16]=0
        self.assertFalse(evaluate(answers)['eligible'])

    def test_invalid_and_old_payloads_rejected(self):
        for bad in ([3,3,3],{},dict(risk_answers(),version='old'),dict(risk_answers(),truthful=False),dict(risk_answers(),choices=[True]*20),dict(risk_answers(),choices=[4]*20)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):evaluate(bad)

    def test_low_loss_tolerance_caps_rating(self):
        answers=risk_answers(3);answers['choices'][14]=1
        self.assertEqual(evaluate(answers)['level'],2)

    def test_unversioned_assessment_requires_reassessment(self):
        bank=ProductBank(':memory:');self.addCleanup(bank.db.close)
        bank.assess(risk_answers())
        with bank.db:bank.db.execute('DELETE FROM risk_assessment_result')
        self.assertFalse(bank.account()['assessment']['valid'])

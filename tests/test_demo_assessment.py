import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from bank_p1 import ProductBank
from banking import TZ
from assessment_query import assessment_result
from risk_fixtures import risk_answers


class DemoAssessmentTests(unittest.TestCase):
    def setUp(self):
        self.bank = ProductBank(':memory:')
        self.addCleanup(self.bank.db.close)

    def test_highest_fixture_is_explicit_and_does_not_move_money(self):
        before = self.bank.account()
        result = self.bank.assess_demo()['assessment']
        self.assertEqual((result['level'], result['score']), (5, 100))
        self.assertTrue(result['valid'])
        self.assertTrue(result['eligible'])
        self.assertTrue(result['demo'])
        self.assertEqual(result['source'], 'judge-demo')
        self.assertFalse(result['lowest'])
        self.assertEqual(self.bank.account()['balance'], before['balance'])
        event = self.bank.audit_log()['entries'][0]
        self.assertEqual(event['event'], 'DEMO_RISK_QUICK_ASSESSED')
        self.assertFalse(event['detail']['answers']['user_attestation'])
        self.assertIn('演示一键演示', assessment_result(self.bank)['message'])

    def test_lock_is_not_bypassed(self):
        with self.bank.db:
            self.bank.db.execute('UPDATE account SET locked=1 WHERE id=1')
        self.assertIn('安全锁定', self.bank.assess_demo()['message'])
        self.assertFalse(self.bank.account()['assessment']['valid'])

    def test_normal_questionnaire_overwrites_demo_without_changing_scoring(self):
        self.bank.assess_demo()
        result = self.bank.assess(risk_answers(1))['assessment']
        self.assertEqual(result['level'], 1)
        self.assertFalse(result.get('demo', False))

    def test_demo_keeps_one_year_expiration(self):
        at = datetime(2028, 2, 29, 12, tzinfo=TZ)
        with patch('banking.now', return_value=at):
            result = self.bank.assess_demo()['assessment']
        self.assertTrue(result['expires_at'].startswith('2029-02-28'))
        with patch('banking.now', return_value=at + timedelta(days=366)):
            self.assertFalse(self.bank.account()['assessment']['valid'])

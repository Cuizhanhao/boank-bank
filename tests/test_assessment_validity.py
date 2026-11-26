from risk_fixtures import risk_answers
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from banking import TZ
from bank_p1 import ProductBank


class AssessmentValidityTests(unittest.TestCase):
    payload = {'kind': 'invest', 'target': 'p4', 'name': '黄金配置', 'amount': 10000}

    def test_legacy_score_requires_new_assessment(self):
        bank = ProductBank(':memory:')
        self.addCleanup(bank.db.close)
        with bank.db:
            bank.db.execute('UPDATE account SET risk=3')
        self.assertFalse(bank.account()['assessment']['valid'])
        self.assertIn('风险测评', bank.validate_operation(self.payload))

    def test_calendar_year_boundary_and_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + '/test.sqlite3'
            bank = ProductBank(path)
            at = datetime(2028, 2, 29, 12, tzinfo=TZ)
            with patch('banking.now', return_value=at):
                bank.assess(risk_answers(3))
            bank.db.close()
            bank = ProductBank(path)
            try:
                expiry = datetime(2029, 2, 28, 12, tzinfo=TZ)
                with patch('banking.now', return_value=expiry-timedelta(microseconds=1)):
                    self.assertTrue(bank.account()['assessment']['valid'])
                    self.assertIsNone(bank.validate_operation(self.payload))
                with patch('banking.now', return_value=expiry):
                    self.assertFalse(bank.account()['assessment']['valid'])
                    self.assertIn('已过期', bank.validate_operation(self.payload))
                    bank.assess(risk_answers(1))
                    self.assertIn('高于', bank.validate_operation(self.payload))
            finally:
                bank.db.close()

    def test_expired_between_proposal_and_confirmation_cannot_debit(self):
        bank = ProductBank(':memory:')
        self.addCleanup(bank.db.close)
        bank.assess(risk_answers(3))
        plan = bank.new_plan('a', self.payload)['plan']
        code = bank.challenge('a', plan['id'])['demo_code']
        before = bank.account()['balance']
        with bank.db:
            bank.db.execute("UPDATE risk_assessment SET assessed_at='2020-01-01T00:00:00+08:00', expires_at='2021-01-01T00:00:00+08:00'")
        result = bank.confirm('a', plan['id'], True, code)
        self.assertIn('风险测评', result['message'])
        self.assertEqual(bank.account()['balance'], before)
        self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM holdings').fetchone()[0], 0)

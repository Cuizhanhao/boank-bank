import tempfile
import unittest
from pathlib import Path
from datetime import datetime
from banking import TZ
from bank_p1 import ProductBank
from prepare_judge_demo import prepare


class JudgeDataTest(unittest.TestCase):
    def test_fresh_dataset_is_balanced_and_unapproved(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'judge.sqlite3'
            summary=prepare(path,datetime(2026,10,25,12,tzinfo=TZ))
            self.assertEqual(summary['balance_yuan'],1000000)
            bank=ProductBank(str(path))
            self.assertEqual(len(bank.CONTACTS),4)
            self.assertEqual(bank.db.execute('SELECT SUM(amount) FROM ledger').fetchone()[0],100000000)
            self.assertEqual(bank.db.execute('SELECT SUM(amount) FROM holdings').fetchone()[0],7000000)
            self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM risk_assessment').fetchone()[0],0)
            self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM audit').fetchone()[0],1)
            from merchant_controls import insights
            with __import__('unittest.mock',fromlist=['patch']).patch('merchant_controls.now',return_value=datetime(2026,10,25,12,tzinfo=TZ)):
                price=insights(bank,'sub1')
            self.assertEqual(price['change']['previous_fen'],1500)
            self.assertEqual(price['change']['latest_fen'],1800)
            self.assertEqual(price['change']['percent'],20)
            bank.db.close()
            with self.assertRaises(ValueError):prepare(path)

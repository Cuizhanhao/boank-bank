import unittest
from datetime import date
from bank_p1 import ProductBank
from add_demo_expenses import append_history,sample_rows


class DemoExpenseTests(unittest.TestCase):
    def test_three_complete_months_and_year_boundary(self):
        rows=list(sample_rows(date(2026,1,15)))
        self.assertEqual(len(rows),60)
        self.assertEqual({r[1][:7] for r in rows},{'2025-10','2025-11','2025-12'})
        self.assertTrue(all(r[2]=='expense' and r[5]<0 for r in rows))

    def test_preserves_balance_ledger_and_idempotency(self):
        bank=ProductBank(':memory:');self.addCleanup(bank.db.close)
        balance=bank.account()['balance'];total=bank.db.execute('SELECT SUM(amount) FROM ledger').fetchone()[0]
        count=bank.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0]
        append_history(bank,date(2026,10,24))
        self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0],count)
        result=append_history(bank,date(2026,10,24),True)
        self.assertEqual(result['new_expenses'],60)
        self.assertEqual(bank.account()['balance'],balance)
        self.assertEqual(bank.db.execute('SELECT SUM(amount) FROM ledger').fetchone()[0],total)
        self.assertEqual(append_history(bank,date(2026,10,24),True)['new_expenses'],0)
        self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0],count+63)

import unittest
from datetime import timedelta
from bank_p1 import ProductBank
from banking import now


class EntryReminderTests(unittest.TestCase):
    def test_due_window_and_cancelled_subscriptions(self):
        bank=ProductBank(':memory:')
        try:
            bank.db.execute('DELETE FROM subscriptions')
            for sid,days,status in [('today',0,'active'),('soon',3,'active'),('late',4,'active'),('past',-1,'active'),('cancelled',1,'cancelled')]:
                bank.db.execute('INSERT INTO subscriptions VALUES(?,?,?,?,?)',(sid,sid,100,(now().date()+timedelta(days=days)).isoformat(),status))
            bank.db.commit()
            before=bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0]
            reminder=bank.snapshot('test')['entry_reminders']
            self.assertEqual(reminder['subscription_count'],2)
            self.assertEqual(reminder['end'],now().date().isoformat())
            self.assertNotIn('subscriptions',reminder)
            self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],before)
        finally:
            bank.db.close()

    def test_bill_count_uses_full_ledger_and_only_expenses_in_window(self):
        bank=ProductBank(':memory:')
        try:
            bank.db.execute('DELETE FROM ledger')
            for ident,days,amount,kind in [('yes',0,-300000,'expense'),('boundary',29,-400000,'expense'),('old',30,-400000,'expense'),('small',1,-299999,'expense'),('transfer',0,-500000,'transfer')]:
                bank.db.execute('INSERT INTO ledger(id,at,kind,name,amount,category) VALUES(?,?,?,?,?,?)',(ident,(now()-timedelta(days=days)).isoformat(),kind,'test',amount,'test'))
            bank.db.commit()
            self.assertEqual(bank.snapshot('test')['entry_reminders']['bill_count'],2)
        finally:
            bank.db.close()

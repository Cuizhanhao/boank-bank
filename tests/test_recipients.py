import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent
from banking import BankError


class RecipientTests(unittest.TestCase):
    def test_persistence_isolation_and_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            path=str(Path(directory)/'bank.db')
            bank=ProductBank(path)
            other=ProductBank(':memory:')
            with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
                agent=ProductAgent(bank)
            body={'name':'赵六','phone':'13900000009','tail':'1234','confirmed':True}
            with self.assertRaises(BankError):
                bank.add_recipient({**body,'confirmed':False})
            before=bank.account()['balance']
            result=bank.add_recipient(body)
            self.assertEqual(bank.account()['balance'],before)
            self.assertEqual(len(other.CONTACTS),3)
            plan=agent.chat('test','规则：给赵六转账20元')['plan']
            self.assertEqual(plan['target'],result['contact_id'])
            self.assertEqual(plan['status'],'pending')
            self.assertEqual(bank.account()['balance'],before)
            with self.assertRaises(BankError):
                bank.add_recipient(body)
            bank.db.close()
            bank=ProductBank(path)
            self.assertEqual(len(bank.CONTACTS),4)
            self.assertEqual(bank.snapshot()['contacts'][-1]['phone'],'139****0009')
            bank.db.close()
            other.db.close()

    def test_invalid_details_rejected(self):
        bank=ProductBank(':memory:')
        for changes in ({'name':'<script>'},{'phone':'123'},{'tail':'12345'},{'name':'张三'}):
            with self.assertRaises(BankError):
                bank.add_recipient({'name':'赵六','phone':'13900000009','tail':'1234','confirmed':True,**changes})
        self.assertEqual(len(bank.CONTACTS),3)
        bank.db.close()

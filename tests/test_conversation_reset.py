import unittest
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent


class ConversationResetTests(unittest.TestCase):
    def test_reset_only_removes_selected_conversation_not_business(self):
        bank=ProductBank(':memory:')
        self.addCleanup(bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):agent=ProductAgent(bank)
        p=agent.chat('a','给张三转账100元')['plan']
        bank.remember('a','user','第一段');bank.remember('b','user','另一段')
        before={table:bank.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in ('plans','workflows','ledger','audit')}
        bank.clear_conversation('a')
        self.assertEqual(bank.history('a'),[]);self.assertEqual(len(bank.history('b')),1)
        self.assertIsNone(bank.db.execute("SELECT * FROM agent_memory WHERE session='a'").fetchone())
        self.assertEqual(bank.get_pending('a',p['id'])['status'],'pending')
        for table,count in before.items():self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],count)
        bank.clear_conversation()
        self.assertEqual(bank.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0],0)

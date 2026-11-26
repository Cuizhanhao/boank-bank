import unittest
from unittest.mock import patch
from agent import Agent
from bank_v2 import ServiceBank

class WorkflowWordingTests(unittest.TestCase):
    def test_plain_language_controls_preserve_authorization(self):
        bank=ServiceBank(':memory:');self.addCleanup(bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):agent=Agent(bank)
        before=bank.available_balance()
        result=agent.chat('a','给张三转账100元');wid=result['workflow_id']
        agent.chat('a','暂停办理')
        self.assertEqual(agent._row('a',wid)['status'],'paused')
        result=agent.chat('a','继续办理')
        self.assertEqual(result['plan']['status'],'pending')
        agent.chat('a','取消办理')
        self.assertEqual(agent._row('a',wid)['status'],'cancelled')
        self.assertEqual(bank.available_balance(),before)

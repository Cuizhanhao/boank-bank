import json
import unittest
from unittest.mock import patch, MagicMock
from agent import Agent
from bank_p1 import ProductBank
from banking import BankError
from planner import Planner


class AgentRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=Agent(self.bank)

    def test_repair_preserves_done_step_and_requires_resume_and_confirmation(self):
        before=self.bank.account()['balance']
        result=self.agent.chat('a','先查余额然后给张三转账999999元')
        wid=result['workflow_id'];self.assertEqual(result['execution_trace']['status'],'failed')
        old=json.loads(self.agent._row('a',wid)['nodes'])
        repaired=self.agent.chat('a','将失败步骤改为100元')
        self.assertEqual(repaired['execution_trace']['status'],'paused')
        nodes=json.loads(self.agent._row('a',wid)['nodes'])
        self.assertEqual(nodes[0],old[0]);self.assertEqual(nodes[1]['args']['amount'],10000)
        self.assertEqual(self.bank.account()['balance'],before)
        resumed=self.agent.chat('a','恢复任务');p=resumed['plan']
        self.assertEqual(p['status'],'pending');self.assertEqual(self.bank.account()['balance'],before)
        self.assertEqual(json.loads(self.agent._row('a',wid)['nodes'])[0],old[0])
        self.agent.confirm('a',p['id'],True)
        self.assertEqual(self.bank.account()['balance'],before-10000)
        self.assertEqual(self.agent._row('a',wid)['status'],'completed')

    def test_wrong_session_and_different_tool_cannot_repair(self):
        r=self.agent.chat('a','给张三转账999999元');wid=r['workflow_id']
        before=dict(self.agent._row('a',wid))
        with self.assertRaises(BankError):self.agent.repair_failed('b',wid,'100元')
        with self.assertRaises(BankError):self.agent.chat('a','将失败步骤改为查询余额')
        self.assertEqual(dict(self.agent._row('a',wid)),before)

    def test_resume_waiting_retains_plan_and_otp_without_execution(self):
        p=self.agent.chat('a','给张三转账2000元')['plan'];self.bank.challenge('a',p['id'])
        old=dict(self.bank.get_pending('a',p['id']))
        r=self.agent.chat('a','恢复任务')
        self.assertEqual(r['plan']['id'],p['id']);self.assertEqual(r['execution_trace']['status'],'waiting')
        self.assertEqual(dict(self.bank.get_pending('a',p['id'])),old)
        self.assertEqual(self.bank.daily(),0)

    def test_trace_source_and_no_secret_material(self):
        r=self.agent.chat('a','查询余额')
        self.assertEqual(r['execution_trace']['planner_source'],'rules')
        self.assertEqual(r['execution_trace']['status'],'completed')
        self.assertNotIn('balance',json.dumps(r['execution_trace']).replace('"tool": "balance"',''))
        self.assertNotIn('otp',json.dumps(r['execution_trace']))

    def test_model_receives_only_current_contact_mentions(self):
        p=Planner();p.provider='cloud';p.endpoint='https://api.deepseek.com/chat/completions';p.model='test';p.key='fake'
        p.contacts=[{'id':'custom1','name':'测试甲','alias':'房主','phone':'13900000000'},{'id':'custom2','name':'不相关乙','phone':'13800000000'}]
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps({'nodes':[{'id':'n1','tool':'transfer','args':{'target':'custom1','amount':10000},'depends_on':[]}]})}}]}).encode()
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=response
            p.plan('给房主转账100元')
            body=json.loads(opener.return_value.open.call_args.args[0].data)
        system=body['messages'][0]['content']
        self.assertIn('custom1',system);self.assertNotIn('custom2',system)
        self.assertNotIn('13900000000',system);self.assertNotIn('不相关乙',system)

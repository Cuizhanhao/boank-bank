"""One-click navigation is ordered execution, never financial authorization."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent
from banking import BankError
from workflow_navigation import guided,proceed,attach


class WorkflowNavigationTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=ProductAgent(self.bank)

    def chat(self,text='查询余额然后查询银行卡限额然后查询余额',session='s'):
        with guided():return attach(self.agent,session,self.agent.chat(session,text))

    def body(self,result):
        route=result['workflow_navigation'];n=route['next']
        return {'id':route['id'],'node_id':n['id'],'token':n['token']}

    def test_reads_stop_after_first_and_each_click_executes_exactly_one(self):
        with patch.object(self.agent,'tool',wraps=self.agent.tool) as tool:
            first=self.chat();self.assertEqual(tool.call_count,1)
            self.assertEqual(first['workflow_navigation']['completed'],1)
            self.assertEqual(first['workflow_navigation']['next']['name'],'查询银行卡限额')
            second=proceed(self.agent,'s',self.body(first));self.assertEqual(tool.call_count,2)
            self.assertEqual(second['workflow_navigation']['completed'],2)
            final=proceed(self.agent,'s',self.body(second));self.assertEqual(tool.call_count,3)
        self.assertEqual(final['workflow_navigation']['status'],'completed')
        self.assertIsNone(final['workflow_navigation']['next'])
        self.assertEqual(final['workflow_navigation']['completed'],3)
        self.assertIn('下一步',first['execution_trace']['next_action'])

    def test_next_creates_proposal_only_confirmation_then_offers_following_read(self):
        first=self.chat('查询余额然后给张三转账100元然后查询银行卡限额')
        before=self.bank.account()['balance']
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        waiting=proceed(self.agent,'s',self.body(first));p=waiting['plan']
        self.assertEqual(waiting['workflow_navigation']['status'],'waiting')
        self.assertIsNone(waiting['workflow_navigation']['next'])
        self.assertEqual(p['status'],'pending');self.assertEqual(self.bank.account()['balance'],before)
        with self.assertRaises(BankError):self.agent.confirm('s',p['id'],True)
        done=attach(self.agent,'s',self.agent.confirm('s',p['id'],True,password='000000'))
        self.assertEqual(self.bank.account()['balance'],before-10000)
        self.assertEqual(done['workflow_navigation']['completed'],2)
        self.assertEqual(done['workflow_navigation']['next']['name'],'查询银行卡限额')
        self.assertEqual(done['workflow_navigation']['steps'][2]['status'],'pending')

    def test_red_step_requires_bound_challenge_and_navigation_cannot_confirm(self):
        first=self.chat('查询余额然后给张三转账2000元然后查询银行卡限额')
        waiting=proceed(self.agent,'s',self.body(first));p=waiting['plan']
        self.assertEqual(p['level'],'red');self.assertEqual(self.bank.daily(),0)
        unchanged=self.agent.confirm('s',p['id'],True,password='000000')
        self.assertEqual(unchanged['plan']['status'],'pending');self.assertEqual(self.bank.daily(),0)
        otp=self.bank.challenge('s',p['id'])['demo_code']
        result=attach(self.agent,'s',self.agent.confirm('s',p['id'],True,otp))
        self.assertEqual(self.bank.daily(),200000)
        self.assertEqual(result['workflow_navigation']['steps'][2]['status'],'pending')

    def test_double_click_and_previous_step_tokens_cannot_execute_again(self):
        first=self.chat();old=self.body(first);second=proceed(self.agent,'s',old)
        with patch.object(self.agent,'tool',wraps=self.agent.tool) as tool:
            with self.assertRaises(BankError):proceed(self.agent,'s',old)
            self.assertEqual(tool.call_count,0)
        self.assertNotEqual(old['token'],self.body(second)['token'])

    def test_cross_session_tampered_token_node_and_extra_fields_rejected(self):
        first=self.chat();body=self.body(first)
        for session,payload in [('other',body),('s',{**body,'node_id':'n3'}),('s',{**body,'token':'fake'}),('s',{**body,'confirmed':True})]:
            with self.subTest(session=session,payload=payload),self.assertRaises(BankError):proceed(self.agent,session,payload)
        self.assertEqual(self.agent.state('s')['workflow_navigation'][0]['completed'],1)

    def test_pause_resume_replaces_token_and_cancel_blocks_next(self):
        first=self.chat();old=self.body(first);wid=old['id']
        self.agent.control('s',wid,'pause')
        with self.assertRaises(BankError):proceed(self.agent,'s',old)
        resumed=attach(self.agent,'s',self.agent.control('s',wid,'resume'))
        self.assertEqual(resumed['workflow_navigation']['completed'],1)
        self.assertNotEqual(self.body(resumed)['token'],old['token'])
        self.agent.control('s',wid,'cancel')
        with self.assertRaises(BankError):proceed(self.agent,'s',self.body(resumed))
        self.assertEqual(self.agent.state('s')['workflow_navigation'],[])

    def test_changed_persisted_arguments_invalidate_offer(self):
        first=self.chat();body=self.body(first)
        nodes=json.loads(self.agent._row('s',body['id'])['nodes']);nodes[-1]['depends_on']=['n1']
        self.bank.db.execute('UPDATE workflows SET nodes=? WHERE id=?',(json.dumps(nodes),body['id']))
        with self.assertRaises(BankError):proceed(self.agent,'s',body)

    def test_independent_pending_plan_prevents_navigation_without_consuming_token(self):
        first=self.chat();body=self.body(first)
        with self.bank.db:plan=self.bank.new_plan('s',{'kind':'subscription_list','amount':0,'name':'查询订阅'})['plan']
        with self.assertRaises(BankError):proceed(self.agent,'s',body)
        self.bank.cancel('s',plan['id'])
        self.assertEqual(proceed(self.agent,'s',body)['workflow_navigation']['completed'],2)

    def test_state_restores_route_across_agent_and_database_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'bank.db';bank=ProductBank(str(path))
            try:
                with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):agent=ProductAgent(bank)
                with guided():first=agent.chat('s','查询余额然后查询银行卡限额')
            finally:bank.db.close()
            bank=ProductBank(str(path))
            try:
                with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):agent=ProductAgent(bank)
                route=agent.state('s')['workflow_navigation'][0]
                self.assertEqual(route['next']['token'],first['workflow_navigation']['next']['token'])
                self.assertEqual(agent.state('other')['workflow_navigation'],[])
                final=proceed(agent,'s',self.body({'workflow_navigation':route}))
                self.assertEqual(final['workflow_navigation']['status'],'completed')
            finally:bank.db.close()

    def test_single_read_and_legacy_direct_multi_read_remain_automatic(self):
        self.assertNotIn('workflow_navigation',self.chat('查询余额'))
        old=self.agent.chat('legacy','查询余额然后查询银行卡限额')
        self.assertEqual(self.agent._row('legacy',old['workflow_id'])['status'],'completed')

    def test_missing_transfer_details_offer_named_entry_without_plan_or_debit(self):
        result=self.chat('查询余额然后转账');route=result['workflow_navigation']
        self.assertTrue(result['defer_transfer_entry']);self.assertEqual(route['next']['name'],'智能转账')
        self.assertEqual(route['kind'],'transfer_entry');self.assertNotIn('plan',result)
        self.assertEqual(self.bank.daily(),0)

    def test_failed_step_keeps_completed_results_and_blocks_following_steps(self):
        first=self.chat('查询余额然后给张三转账100元然后查询银行卡限额')
        original=self.agent.tool
        def fail(session,name,args):
            if name=='transfer':raise BankError('模拟执行条件未满足')
            return original(session,name,args)
        with patch.object(self.agent,'tool',side_effect=fail) as tool:
            result=proceed(self.agent,'s',self.body(first));self.assertEqual(tool.call_count,1)
        route=result['workflow_navigation'];self.assertEqual(route['status'],'failed')
        self.assertEqual([s['status'] for s in route['steps']],['done','failed','pending'])
        self.assertIsNone(route['next']);self.assertEqual(self.bank.daily(),0)

    def test_model_generated_dag_uses_same_order_and_confirm_gate(self):
        self.agent.planner.provider='cloud'
        nodes=[{'id':'a','tool':'balance','args':{},'depends_on':[]},
               {'id':'b','tool':'transfer','args':{'target':'c1','amount':10000},'depends_on':['a']},
               {'id':'c','tool':'cards','args':{},'depends_on':['b']}]
        with patch.object(self.agent.planner,'plan',return_value=(nodes,'model')):
            first=self.chat('先看我有多少钱，再付一百元房租，最后看看卡片限额')
        self.assertEqual(first['workflow_navigation']['completed'],1)
        second=proceed(self.agent,'s',self.body(first))
        self.assertEqual(second['plan']['target'],'c1');self.assertEqual(second['plan']['status'],'pending')
        self.assertEqual(self.bank.daily(),0)

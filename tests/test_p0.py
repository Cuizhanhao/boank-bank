import concurrent.futures
import json
import unittest
from datetime import timedelta
from unittest.mock import patch

from agent import Agent
from bank_v2 import ServiceBank
from banking import BankError, now
from planner import Planner


class P0Tests(unittest.TestCase):
    def setUp(self):
        self.bank=ServiceBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=Agent(self.bank)

    def tearDown(self):
        self.bank.db.close()

    def plan(self,text='给张三转账500元',session='alice'):
        return self.agent.chat(session,text)['plan']

    def test_multiturn_then_amend(self):
        self.assertNotIn('plan',self.agent.chat('alice','给房东转钱'))
        p=self.plan('500元')
        q=self.plan('改成300元')
        self.assertEqual((q['target'],q['amount']),('c1',30000))
        self.assertNotEqual(p['id'],q['id'])
        self.assertEqual(self.bank.get_pending('alice',p['id'])['status'],'superseded')
        before=self.bank.account()['balance']
        self.agent.confirm('alice',p['id'],True)
        self.assertEqual(self.bank.account()['balance'],before)

    def test_negative_expression_clears_unresolved_draft(self):
        self.agent.chat('alice','给房东转钱')
        self.agent.chat('alice','先别转')
        self.assertNotIn('plan',self.agent.chat('alice','500元'))
        self.assertEqual(self.bank.daily(),0)

    def test_amend_revokes_challenge_and_rechecks_policy(self):
        p=self.plan('给张三转账2000元')
        code=self.bank.challenge('alice',p['id'])['demo_code']
        q=self.agent.amend('alice',p['id'],{'amount':300000,'target':'c2'})['plan']
        self.assertIsNone(self.bank.get_pending('alice',p['id'])['otp_hash'])
        before=self.bank.account()['balance']
        self.agent.confirm('alice',q['id'],True,code)
        self.assertEqual(before,self.bank.account()['balance'])
        self.assertEqual(q['level'],'red')
        self.assertIn('3,000.00',q['policy_reason'])
        q=self.agent.amend('alice',q['id'],{'amount':10000})['plan']
        self.assertEqual(q['level'],'yellow')
        self.assertEqual(q['name'],'李明')

    def test_workflow_amend_keeps_completed_steps_and_continues(self):
        p=self.plan('先查余额，然后给张三转账100元，然后分析本月账单')
        q=self.agent.amend('alice',p['id'],{'amount':20000})['plan']
        self.agent.confirm('alice',q['id'],True)
        w=self.bank.snapshot('alice')['workflows'][0]
        self.assertEqual(w['status'],'completed')
        self.assertEqual(w['nodes'][1]['args']['amount'],20000)
        self.assertEqual(self.bank.daily(),20000)
        self.assertEqual(len([e for e in self.bank.audit_log()['entries'] if e['event']=='TOOL_RESULT' and e['detail'].get('tool')=='balance.read']),1)

    def test_reject_foreign_session_and_invalid_fields(self):
        p=self.plan()
        for session,changes in [('bob',{'amount':100}),('alice',{'level':'green'}),('alice',{'amount':True}),('alice',{'target':'unknown'}),('alice',{'amount':-1}),('alice',{'amount':999999999}),('alice',{})]:
            with self.subTest(session=session,changes=changes),self.assertRaises(BankError):
                self.agent.amend(session,p['id'],changes)
        self.assertEqual(self.bank.get_pending('alice',p['id'])['status'],'pending')

    def test_ambiguous_edit_does_not_retain_old_recipient_silently(self):
        p=self.plan()
        for text in ['改给陌生人300元','改给张三和李明300元','改成-300元','改成明天9点','改成300元然后转给李明']:
            r=self.agent.chat('alice',text)
            self.assertEqual(r['plan']['id'],p['id'])
            self.assertEqual(r['plan']['amount'],50000)
        self.assertEqual(self.bank.daily(),0)

    def test_expired_and_executed_cannot_be_amended(self):
        p=self.plan()
        with patch('agent.now',return_value=now()+timedelta(minutes=11)),self.assertRaises(BankError):
            self.agent.amend('alice',p['id'],{'amount':100})
        self.agent.confirm('alice',p['id'],True)
        with self.assertRaises(BankError):
            self.agent.amend('alice',p['id'],{'amount':100})

    def test_amend_and_confirm_race_never_executes_both(self):
        p=self.plan()
        def amend():
            try:
                return self.agent.amend('alice',p['id'],{'amount':30000})
            except BankError:
                return None
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            a=pool.submit(amend)
            b=pool.submit(self.agent.confirm,'alice',p['id'],True)
            replacement=a.result()
            b.result()
        if replacement:
            self.agent.confirm('alice',replacement['plan']['id'],True)
        self.assertIn(self.bank.daily(),(30000,50000))
        self.assertEqual(self.bank.db.execute("SELECT COUNT(*) FROM ledger WHERE kind='transfer'").fetchone()[0],1)

    def test_schedule_amend_and_outcomes(self):
        p=self.plan('明天9点给张三转账100元')
        due=(now()+timedelta(days=2)).isoformat()
        q=self.agent.amend('alice',p['id'],{'due':due,'target':'c3'})['plan']
        code=self.bank.challenge('alice',q['id'])['demo_code']
        r=self.agent.confirm('alice',q['id'],True,code)['plan']
        self.assertEqual(r['outcome_label'],'预约已创建，尚未转账')
        self.assertEqual(self.bank.daily(),0)
        self.bank.cancel_job('alice',r['result']['job_id'])
        self.assertEqual(self.bank.public_plan(self.bank.get_pending('alice',q['id']))['outcome_label'],'后续任务已取消')

    def test_aa_is_receivable_not_deposit(self):
        p=self.plan('张三和李明AA收款100元')
        before=self.bank.account()['balance']
        r=self.agent.confirm('alice',p['id'],True)['plan']
        self.assertEqual(r['outcome_label'],'收款单已创建，等待付款')
        self.assertEqual(before,self.bank.account()['balance'])

    def test_policy_reason_cross_session_recheck(self):
        p=self.plan('给张三转账600元')
        q=self.plan('给李明转账500元','bob')
        self.agent.confirm('alice',p['id'],True)
        r=self.agent.confirm('bob',q['id'],True)['plan']
        self.assertEqual(r['level'],'red')
        for amount in ['600.00','500.00','1,100.00']:
            self.assertIn(amount,r['policy_reason'])
        self.assertEqual(self.bank.daily(),60000)

    def test_otp_expiry_and_repeated_confirmation(self):
        p=self.plan('给张三转账2000元')
        code=self.bank.challenge('alice',p['id'])['demo_code']
        with patch('banking.now',return_value=now()+timedelta(minutes=3)):
            self.agent.confirm('alice',p['id'],True,code)
        self.assertEqual(self.bank.daily(),0)
        code=self.bank.challenge('alice',p['id'])['demo_code']
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            results=list(pool.map(lambda _:self.agent.confirm('alice',p['id'],True,code),range(8)))
        self.assertEqual(self.bank.daily(),200000)
        self.assertEqual(len({r['plan']['result']['receipt'] for r in results}),1)

    def test_cloud_clarification_context_is_bounded_and_cleared(self):
        self.agent.planner.provider='cloud'
        seen=[]
        def plan(text,force,history):
            seen.append(history)
            return (None,'model') if text!='500元' else ([{'id':'n1','tool':'transfer','args':{'target':'c1','amount':50000},'depends_on':[]}],'model')
        self.agent.planner.plan=plan
        self.agent.chat('alice','给房东转钱')
        p=self.plan('500元')
        self.assertEqual(seen[-1][1:],['给房东转钱'])
        self.assertIn('"state":"awaiting_details"',seen[-1][0])
        self.assertLessEqual(len(seen[-1]),4)
        self.assertEqual(p['target'],'c1')
        self.assertIsNone(self.bank.db.execute('SELECT * FROM dialogue_context WHERE session=?',('alice',)).fetchone())

    def test_cloud_context_expiry_cancel_and_owner(self):
        self.agent.planner.provider='cloud'
        histories=[]
        self.agent.planner.plan=lambda text,force,history:(histories.append(history) or None,'model')
        self.agent.chat('alice','给房东转钱')
        self.agent.chat('bob','500元')
        self.assertEqual(histories[-1],[])
        self.agent.chat('alice','取消')
        self.agent.chat('alice','500元')
        self.assertEqual(histories[-1],[])
        with patch('agent.now',return_value=now()+timedelta(minutes=11)):
            self.agent.chat('alice','300元')
        self.assertEqual(histories[-1],[])

    def test_model_receives_only_unresolved_user_context(self):
        p=Planner();p.provider='cloud';p.endpoint='https://example.invalid/chat';p.model='test';p.key='fake-test-only'
        with patch('planner.build_opener') as factory:
            response=factory.return_value.open.return_value.__enter__.return_value
            response.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':'{"nodes":[]}'}}]}).encode()
            p.plan('500元',False,['给房东转钱'])
            body=json.loads(factory.return_value.open.call_args.args[0].data)
            self.assertEqual(body['messages'][-2:],[{'role':'user','content':'给房东转钱'},{'role':'user','content':'500元'}])
            self.assertNotIn('otp',json.dumps(body))


if __name__=='__main__':
    unittest.main()

import json
import unittest
from unittest.mock import patch
from datetime import timedelta
from banking import BankError, now, dumps
from bank_v2 import ServiceBank
from agent import Agent
from formula_sandbox import calculate
from workflow_rollback import rollback


class SecurityUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.bank=ServiceBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=Agent(self.bank)

    def test_verification_bound_to_payload(self):
        p=self.agent.chat('a','给张三转账2000元')['plan']
        code=self.bank.challenge('a',p['id'])['demo_code'];before=self.bank.available_balance()
        row=self.bank.get_pending('a',p['id']);payload=json.loads(row['payload']);payload['amount']+=100
        self.bank.db.execute('UPDATE plans SET payload=? WHERE id=?',(dumps(payload),p['id']))
        result=self.agent.confirm('a',p['id'],True,code)
        self.assertIn('不正确',result['message']);self.assertEqual(self.bank.available_balance(),before)

    def test_challenge_rotation_and_expiry(self):
        p=self.agent.chat('a','给张三转账2000元')['plan']
        with patch('banking.secrets.randbelow',side_effect=[123456,654321]):
            first=self.bank.challenge('a',p['id']);second=self.bank.challenge('a',p['id'])
        self.assertFalse(second['verification']['real_mfa'])
        self.assertIn('不正确',self.agent.confirm('a',p['id'],True,first['demo_code'])['message'])
        self.bank.db.execute('UPDATE plans SET otp_expires=? WHERE id=?',((now()-timedelta(seconds=1)).isoformat(),p['id']))
        self.assertIn('有效',self.agent.confirm('a',p['id'],True,second['demo_code'])['message'])

    def seed_workflow(self):
        p=self.bank.new_plan('a',{'kind':'schedule_transfer','target':'c1','name':'张三','amount':10000,'due':(now()+timedelta(days=1)).isoformat()})['plan']
        code=self.bank.challenge('a',p['id'])['demo_code'];self.bank.confirm('a',p['id'],True,code)
        nodes=[{'id':'n1','tool':'schedule_transfer','args':{},'depends_on':[],'status':'done','plan_id':p['id'],'result':{}}]
        self.bank.db.execute('INSERT INTO workflows VALUES(?,?,?,?,?,?)',('wf','a','completed',dumps(nodes),now().isoformat(),'rules'))
        return p

    def test_rollback_preview_confirmation_and_idempotency(self):
        self.seed_workflow();before=self.bank.available_balance()
        result=rollback(self.agent,'a','wf');token=result['rollback_preview']['token']
        self.assertEqual(self.bank.db.execute('SELECT status FROM jobs').fetchone()[0],'scheduled')
        with self.assertRaises(BankError):rollback(self.agent,'b','wf')
        rollback(self.agent,'a','wf',True,token)
        self.assertEqual(self.bank.db.execute('SELECT status FROM jobs').fetchone()[0],'cancelled')
        self.assertEqual(self.bank.available_balance(),before)
        latest=rollback(self.agent,'a','wf')['rollback_preview']['token']
        rollback(self.agent,'a','wf',True,latest)
        self.assertEqual(self.bank.available_balance(),before)

    def test_rollback_stale_preview_and_transaction_failure(self):
        self.seed_workflow();token=rollback(self.agent,'a','wf')['rollback_preview']['token']
        self.bank.db.execute("UPDATE jobs SET status='blocked'")
        self.bank.db.commit()
        with self.assertRaisesRegex(BankError,'状态已变化'):rollback(self.agent,'a','wf',True,token)
        token=rollback(self.agent,'a','wf')['rollback_preview']['token']
        with patch.object(self.bank,'audit',side_effect=RuntimeError('storage failure')):
            with self.assertRaises(RuntimeError):rollback(self.agent,'a','wf',True,token)
        self.assertEqual(self.bank.db.execute('SELECT status FROM jobs').fetchone()[0],'blocked')

    def test_formula_resource_worker(self):
        self.assertEqual(calculate('(10+5)/3'),'5')
        for expression in ('__import__("os")','2**999999','open(".env")','1/0'):
            with self.assertRaises(BankError):calculate(expression)

    def test_formula_timeout_fails_closed(self):
        import subprocess
        with patch('formula_sandbox.subprocess.run',side_effect=subprocess.TimeoutExpired('worker',2)):
            with self.assertRaises(BankError):calculate('1+2')

    def test_redeem_compensation_restores_once(self):
        from risk_fixtures import risk_answers
        self.bank.assess(risk_answers(1))
        for text in ('申购安心现金100元','赎回安心现金50元'):
            response=self.agent.chat('a',text);p=response['plan']
            self.agent.confirm('a',p['id'],True,self.bank.challenge('a',p['id'])['demo_code'])
        wid=response['workflow_id'];before=self.bank.available_balance()
        self.assertEqual(self.bank.snapshot()['holdings'][0]['amount'],5000)
        for _ in range(2):
            token=rollback(self.agent,'a',wid)['rollback_preview']['token']
            rollback(self.agent,'a',wid,True,token)
        self.assertEqual(self.bank.snapshot()['holdings'][0]['amount'],10000)
        self.assertEqual(self.bank.available_balance(),before)

    def test_posted_transfer_is_never_reversed(self):
        response=self.agent.chat('a','给张三转账100元')
        self.agent.confirm('a',response['plan']['id'],True)
        before=self.bank.available_balance();count=self.bank.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0]
        token=rollback(self.agent,'a',response['workflow_id'])['rollback_preview']['token']
        rollback(self.agent,'a',response['workflow_id'],True,token)
        self.assertEqual(self.bank.available_balance(),before)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0],count)

    def test_birthday_reserved_funds_released(self):
        from bank_p1 import ProductBank
        bank=ProductBank(':memory:');self.addCleanup(bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):agent=Agent(bank)
        due=(now()+timedelta(days=3)).date().isoformat()
        p=bank.new_plan('a',{'kind':'birthday_plan','target':'c3','name':'王芳','amount':100000,'birthday':due})['plan']
        bank.confirm('a',p['id'],True,bank.challenge('a',p['id'])['demo_code'])
        bank.db.execute("UPDATE birthdays SET status='reserved'")
        nodes=[{'id':'n1','tool':'birthday_plan','args':{},'depends_on':[],'status':'done','plan_id':p['id']}]
        bank.db.execute('INSERT INTO workflows VALUES(?,?,?,?,?,?)',('wf','a','completed',dumps(nodes),now().isoformat(),'rules'))
        balance=bank.account()['balance']
        self.assertEqual(bank.reserved_balance(),100000)
        token=rollback(agent,'a','wf')['rollback_preview']['token'];rollback(agent,'a','wf',True,token)
        self.assertEqual(bank.reserved_balance(),0);self.assertEqual(bank.account()['balance'],balance)

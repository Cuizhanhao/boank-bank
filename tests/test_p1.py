import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from accounts import Accounts
from audit_verify import verify
from bank_p1 import ProductBank, ProductAgent
from banking import BankError, dumps, now
from package_submission import sources


class P1Tests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=ProductAgent(self.bank)

    def tearDown(self):
        self.bank.db.close()

    def test_history_is_session_scoped_and_persistent(self):
        with tempfile.TemporaryDirectory() as directory:
            path=str(Path(directory)/'bank.sqlite3')
            bank=ProductBank(path)
            bank.remember('alice','user','给张三转账100元')
            bank.remember('bob','assistant','另一会话')
            bank.db.close()
            bank=ProductBank(path)
            self.assertEqual([m['body'] for m in bank.history('alice')],['给张三转账100元'])
            bank.db.close()

    def test_report_explains_missing_prior_data(self):
        month=now().strftime('%Y-%m')
        r=self.bank.report(month+'-01',month+'-28')['report']
        self.assertFalse(r['comparison']['has_records'])
        self.assertIsNone(r['comparison']['percent'])
        for item in r['insights']:
            self.assertEqual(item['amount'],-sum(t['amount'] for t in item['evidence']))
        self.assertTrue(r['anomaly_details'])

    def test_report_contributions_include_disappearing_categories(self):
        with self.bank.db:
            self.bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',('prior','2025-01-05T10:00:00+08:00','expense','旧消费','旅行',-12000))
            self.bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',('current','2025-01-20T10:00:00+08:00','expense','新消费','餐饮',-3000))
        r=self.bank.report('2025-01-16','2025-01-30')['report']
        self.assertEqual(r['comparison']['change'],-9000)
        self.assertEqual(sum(i['change'] for i in r['insights']),-9000)
        prior=next(i for i in r['insights'] if i['category']=='旅行')
        self.assertEqual(prior['amount'],0)
        self.assertEqual(prior['previous_evidence'][0]['id'],'prior')

    def test_support_operator_cannot_execute_funds_and_resume_reauthorizes(self):
        p=self.agent.chat('alice','先查余额，然后给张三转账100元，然后分析账单')['plan']
        before=self.bank.account()['balance']
        self.agent.chat('alice','人工接管')
        t=self.bank.snapshot('alice')['tickets'][0]
        self.assertEqual(self.bank.get_pending('alice',p['id'])['status'],'cancelled')
        self.bank.review_ticket(t['id'],'已核对，请自行确认收款对象。')
        self.assertEqual(self.bank.account()['balance'],before)
        with self.assertRaises(BankError):
            self.agent.resume_ticket('bob',t['id'])
        r=self.agent.resume_ticket('alice',t['id'])
        self.assertNotEqual(r['plan']['id'],p['id'])
        self.assertEqual(r['plan']['status'],'pending')
        self.assertEqual(self.bank.account()['balance'],before)
        with self.assertRaises(BankError):
            self.agent.resume_ticket('alice',t['id'])

    def test_support_does_not_unlock(self):
        self.agent.chat('alice','人工接管')
        t=self.bank.snapshot('alice')['tickets'][0]
        self.bank.review_ticket(t['id'],'请联系安全管理员。')
        with self.bank.db:
            self.bank.db.execute('UPDATE account SET locked=1')
        with self.assertRaises(BankError):
            self.agent.resume_ticket('alice',t['id'])
        self.assertEqual(self.bank.account()['locked'],1)

    def test_support_resume_does_not_replace_another_active_task(self):
        self.agent.chat('alice','给张三转账100元')
        self.agent.chat('alice','人工接管')
        ticket=self.bank.snapshot('alice')['tickets'][0]
        self.bank.review_ticket(ticket['id'],'请核对后继续。')
        other=self.agent.chat('alice','给李明转账200元')['plan']
        with self.assertRaisesRegex(BankError,'其他未完成任务'):
            self.agent.resume_ticket('alice',ticket['id'])
        self.assertEqual(self.bank.get_pending('alice',other['id'])['status'],'pending')

    def test_audit_verifier_detects_tampering_truncation_and_rewrite(self):
        log=self.bank.audit_log()
        anchor={'format':'bank-audit-checkpoint-v1','seq':log['entries'][0]['seq'],'hash':log['entries'][0]['hash']}
        self.assertTrue(verify(log,anchor))
        corrupt=copy.deepcopy(log);corrupt['entries'][0]['detail']['balance']=0
        self.assertFalse(verify(corrupt,anchor))
        self.assertFalse(verify({'entries':[]},anchor))
        prev='0'*64
        for row in sorted(corrupt['entries'],key=lambda r:r['seq']):
            row['previous']=prev
            row['hash']=hashlib.sha256(dumps([row['at'],row['event'],dumps(row['detail']),prev]).encode()).hexdigest()
            prev=row['hash']
        self.assertTrue(verify(corrupt))
        self.assertFalse(verify(corrupt,anchor))

    def test_package_excludes_private_files(self):
        files=sources()
        self.assertTrue(any(p.name=='server.py' for p in files))
        self.assertFalse(any(p.name=='.env' or 'data' in p.relative_to(Path(__file__).resolve().parents[1]).parts or p.suffix in ('.sqlite3','.zip','.jpg') for p in files))


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'legacy.sqlite3'
        self.bank=ProductBank(str(self.path))
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.accounts=Accounts(self.path,self.bank,ProductAgent(self.bank))

    def tearDown(self):
        self.accounts.close();self.temp.cleanup()

    def test_single_account_keeps_sessions_separate(self):
        ba,aa,sa,identity=self.accounts.resolve('tokenA')
        bb,ab,sb,other=self.accounts.resolve('tokenB')
        self.assertIs(ba,bb);self.assertEqual(identity,other)
        self.assertEqual(identity['mode'],'single-demo')
        self.assertEqual((sa,sb),('tokenA','tokenB'))
        p=aa.chat(sa,'给张三转账100元')['plan']
        with self.assertRaises(BankError):ab.confirm(sb,p['id'],True,password='000000')
        aa.confirm(sa,p['id'],True,password='000000')
        self.assertEqual(bb.daily(),10000)
        ba.remember(sa,'user','测试会话内容')
        self.assertEqual(bb.history(sb),[])

    def test_no_identity_store_or_authentication_methods(self):
        self.assertEqual(self.accounts.banks(),[self.bank])
        self.assertFalse(self.path.with_suffix('.identity.sqlite3').exists())
        self.assertFalse((self.path.parent/(self.path.stem+'-accounts')).exists())
        self.assertFalse(hasattr(self.accounts,'authenticate'))
        self.assertTrue(self.bank.profile_shared)

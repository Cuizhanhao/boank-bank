import hashlib
import unittest
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent
from banking import BankError, now


class CommonServiceTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}): self.agent=ProductAgent(self.bank)
        self.initial_credential=tuple(self.bank.db.execute('SELECT * FROM payment_credential').fetchone())

    def tearDown(self): self.bank.db.close()

    def test_account_queries_and_print_intent(self):
        for text in ['卡号查询','查询银行卡号','开户行查询','帮我查询开户行']:
            result=self.agent.chat('alice',text)
            self.assertEqual(result['ui_action'],'account_details')
            self.assertIn('模拟',result['message'])
        self.assertEqual(self.agent.chat('alice','打印流水')['ui_action'],'statement')
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_password_requires_confirmation_and_otp_then_stores_only_salted_hash(self):
        p=self.agent.chat('alice','修改支付密码')['plan']
        self.assertEqual(p['kind'],'payment_password');self.assertEqual(p['level'],'red')
        body={'plan_id':p['id'],'password':'849271','repeat':'849271','confirmed':True}
        self.bank.change_payment_password(self.agent,'alice',body)
        self.assertEqual(tuple(self.bank.db.execute('SELECT * FROM payment_credential').fetchone()),self.initial_credential)
        code=self.bank.challenge('alice',p['id'])['demo_code']
        with self.assertRaises(BankError):self.agent.confirm('alice',p['id'],True,code)
        self.bank.change_payment_password(self.agent,'alice',{**body,'code':code,'confirmed':False})
        self.assertEqual(tuple(self.bank.db.execute('SELECT * FROM payment_credential').fetchone()),self.initial_credential)
        result=self.bank.change_payment_password(self.agent,'alice',{**body,'code':code})
        self.assertEqual(result['plan']['status'],'executed')
        row=self.bank.db.execute('SELECT * FROM payment_credential').fetchone()
        self.assertEqual(row['digest'],hashlib.pbkdf2_hmac('sha256',b'849271',bytes.fromhex(row['salt']),200000).hex())
        self.assertIsNone(self.bank._password_change)
        for table in ['audit','plans','workflows','messages','requests']:
            self.assertNotIn('849271',str([tuple(r) for r in self.bank.db.execute('SELECT * FROM '+table)]))

    def test_bad_password_wrong_session_and_wrong_code_do_not_change_credential(self):
        p=self.agent.chat('alice','修改支付密码')['plan']
        body={'plan_id':p['id'],'password':'849271','repeat':'849271','confirmed':True}
        for change in [{'password':'abc'},{'repeat':'123456'}]:
            with self.assertRaises(BankError): self.bank.change_payment_password(self.agent,'alice',{**body,**change})
        with self.assertRaises(BankError):self.bank.change_payment_password(self.agent,'bob',body)
        self.bank.challenge('alice',p['id'])
        self.bank.change_payment_password(self.agent,'alice',{**body,'code':'invalid'})
        self.assertEqual(tuple(self.bank.db.execute('SELECT * FROM payment_credential').fetchone()),self.initial_credential)

    def test_statement_all_rows_and_validated_range(self):
        day=now().date().isoformat()
        with self.bank.db:
            for i in range(60):self.bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',(f'test-{i}',day+'T12:00:00+08:00','transfer','模拟对象','转账',-100,None))
        code=self.bank.statement_challenge('alice',day,day)['demo_code']
        r=self.bank.statement(day,day,'alice',True,code)
        self.assertGreaterEqual(len(r['transactions']),60)
        for start,end in [('bad',day),(day,'2000-01-01'),('2020-01-01',day),(None,day)]:
            with self.assertRaises(BankError):self.bank.statement(start,end)

    def test_statement_direction_filter_and_bound_authorization(self):
        day='2026-01-15'
        with self.bank.db:
            for key,amount in [('incoming',10000),('outgoing',-20000)]:
                self.bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',(key,day+'T12:00:00+08:00','transfer','测试','转账',amount,None))
        for direction,expected in [('income',['incoming']),('expense',['outgoing']),('all',['incoming','outgoing'])]:
            code=self.bank.statement_challenge('alice',day,day,direction)['demo_code']
            result=self.bank.statement(day,day,'alice',True,code,direction)
            self.assertEqual(sorted(t['id'] for t in result['transactions']),expected)
        code=self.bank.statement_challenge('alice',day,day,'income')['demo_code']
        with self.assertRaises(BankError):self.bank.statement(day,day,'alice',True,code,'all')
        with self.assertRaises(BankError):self.bank.statement_challenge('alice',day,day,'invalid')
        self.assertEqual(self.agent.chat('alice','帮我打印流水')['ui_action'],'statement')

    def test_default_query_password_and_lockout(self):
        with self.assertRaises(BankError): self.bank.account_details()
        self.assertEqual(self.bank.account_details('000000')['card_number'],'SIM-0000-0000-0826')
        for i in range(3):
            with self.assertRaises(BankError): self.bank.account_details('999999')
        with self.assertRaises(BankError): self.bank.account_details('000000')
        self.assertEqual(self.bank.db.execute('SELECT failures FROM account_query_guard').fetchone()[0],3)
        # Random digest/timestamp substrings are not leaked credentials; inspect actual payloads.
        self.assertNotIn('9999',str([r[0] for r in self.bank.db.execute('SELECT detail FROM audit')]))

    def test_statement_strong_auth_bound_to_session_dates_and_single_use(self):
        day=now().date().isoformat()
        with self.assertRaises(BankError):self.bank.statement(day,day)
        code=self.bank.statement_challenge('alice',day,day)['demo_code']
        for args in [('alice',False,code),('bob',True,code),('alice',True,'invalid')]:
            with self.assertRaises(BankError):self.bank.statement(day,day,*args)
        with self.assertRaises(BankError):self.bank.statement('2026-01-01',day,'alice',True,code)
        self.assertIn('transactions',self.bank.statement(day,day,'alice',True,code))
        with self.assertRaises(BankError):self.bank.statement(day,day,'alice',True,code)
        new=self.bank.statement_challenge('alice',day,day)['demo_code']
        with self.bank.db:self.bank.db.execute("UPDATE statement_challenges SET expires='2000-01-01'")
        with self.assertRaises(BankError):self.bank.statement(day,day,'alice',True,new)

    def test_statement_wrong_codes_lock_account(self):
        day=now().date().isoformat()
        code=self.bank.statement_challenge('alice',day,day)['demo_code']
        for _ in range(3):
            with self.assertRaises(BankError):self.bank.statement(day,day,'alice',True,'invalid')
        self.assertTrue(self.bank.account()['locked'])
        with self.assertRaises(BankError):self.bank.statement(day,day,'alice',True,code)

    def test_password_expired_challenge_cannot_modify(self):
        p=self.agent.chat('alice','修改支付密码')['plan']
        code=self.bank.challenge('alice',p['id'])['demo_code']
        with self.bank.db:self.bank.db.execute("UPDATE plans SET otp_expires='2000-01-01' WHERE id=?",(p['id'],))
        self.bank.change_payment_password(self.agent,'alice',{'plan_id':p['id'],'password':'849271','repeat':'849271','confirmed':True,'code':code})
        self.assertEqual(tuple(self.bank.db.execute('SELECT * FROM payment_credential').fetchone()),self.initial_credential)

    def test_new_password_replaces_default_and_persists(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'bank.sqlite3');bank=ProductBank(path)
            with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):agent=ProductAgent(bank)
            p=agent.chat('alice','修改支付密码')['plan'];code=bank.challenge('alice',p['id'])['demo_code']
            bank.change_payment_password(agent,'alice',{'plan_id':p['id'],'password':'849271','repeat':'849271','code':code,'confirmed':True})
            bank.db.close();bank=ProductBank(path)
            with self.assertRaises(BankError):bank.account_details('0000')
            self.assertIn('branch',bank.account_details('849271'));bank.db.close()

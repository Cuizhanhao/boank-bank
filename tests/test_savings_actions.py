import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent
from banking import BankError
from savings_actions import create_context, transactions, subscriptions, save_reminder, reminder_status, disable_reminder


class SavingsFlowTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)
        self.b.db.execute('DELETE FROM ledger')
        for tid,day,name,category,amount in [('a','2026-10-03','咖啡','餐饮',-5000),('b','2026-09-03','咖啡','餐饮',-5000),('c','2026-10-04','云盘会员','订阅',-3000),('d','2026-09-04','云盘会员','订阅',-3000),('e','2026-09-05','无关商户','购物',-8000),('f','2026-08-05','无关商户','购物',-8000),('g','2026-10-10','必要大件','购物',-350000)]:
            self.b.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',(tid,day+'T12:00:00+08:00','expense',name,category,amount,None))
        self.report=self.b.report('2026-10-01','2026-10-27')['report']
        self.c=create_context(self.b,'s',self.report,'分析本月消费，看看哪里能省钱')

    def test_scope_is_bound_to_session_period_and_selected_records(self):
        data=transactions(self.b,'s',self.c['id'])['savings_transactions']
        self.assertEqual({r['id'] for r in data['rows']},{'a','c','g'})
        self.assertEqual(data['start'],'2026-10-01')
        with self.assertRaises(BankError):transactions(self.b,'other',self.c['id'])
        c=create_context(self.b,'s',self.report,'省钱，只看餐饮')
        self.assertEqual([r['id'] for r in transactions(self.b,'s',c['id'])['savings_transactions']['rows']],['a'])
        self.b.db.execute('DELETE FROM ledger WHERE id=?',('a',))
        self.assertEqual(transactions(self.b,'s',c['id'])['savings_transactions']['rows'],[])
        self.b.clear_conversation('s')
        with self.assertRaises(BankError):transactions(self.b,'s',self.c['id'])

    def test_subscription_read_requires_confirmation_and_cancel_requires_another(self):
        r=subscriptions(self.b,self.a,'s',self.c['id']);p=r['plan']
        self.assertEqual(p['kind'],'subscription_list');self.assertEqual(p['level'],'yellow')
        self.assertIn('2026-10-01',p['details']);self.assertIn('此前两个月',p['details'])
        self.assertNotIn('savings_subscriptions',r)
        unconfirmed=self.a.confirm('s',p['id'],False)
        self.assertNotIn('savings_subscriptions',unconfirmed)
        self.assertEqual(self.b.get_pending('s',p['id'])['status'],'pending')
        r=self.a.confirm('s',p['id'],True);data=r['savings_subscriptions']
        self.assertEqual({c['name'] for c in data['candidates']},{'云盘会员'})
        self.assertEqual([c['name'] for c in data['subscriptions']],['云盘会员'])
        refreshed=self.b.public_plan(self.b.get_pending('s',p['id']))
        self.assertEqual([c['name'] for c in refreshed['result']['subscriptions']],['云盘会员'])
        self.assertEqual(self.b.db.execute("SELECT status FROM subscriptions WHERE id='sub1'").fetchone()[0],'active')
        cancel=self.a.chat('s','规则：取消云盘会员订阅')['plan']
        self.assertEqual(cancel['kind'],'subscription_cancel');self.assertEqual(cancel['status'],'pending')
        self.assertEqual(self.b.db.execute("SELECT status FROM subscriptions WHERE id='sub1'").fetchone()[0],'active')

    def test_reminder_is_confirmed_scoped_deduplicated_and_rechecks_new_rows(self):
        body={'context_id':self.c['id'],'category':'餐饮','limit_fen':6000,'confirmed':True}
        with self.assertRaises(BankError):save_reminder(self.b,'s',{**body,'confirmed':False})
        r=save_reminder(self.b,'s',body)['spending_reminder'];self.assertFalse(r['triggered'])
        self.assertEqual(save_reminder(self.b,'s',body)['spending_reminder']['id'],r['id'])
        self.b.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',('new','2026-10-20T12:00:00+08:00','expense','午餐','餐饮',-1000,None))
        self.assertTrue(reminder_status(self.b,'s')[0]['triggered'])
        self.assertEqual(reminder_status(self.b,'other'),[])
        self.b.clear_conversation('s');self.assertEqual(len(reminder_status(self.b,'s')),1)
        with self.assertRaises(BankError):disable_reminder(self.b,'other',{'id':r['id'],'confirmed':True})
        disable_reminder(self.b,'s',{'id':r['id'],'confirmed':True});self.assertEqual(reminder_status(self.b,'s'),[])

    def test_model_analysis_exposes_exact_action_scope_without_financial_changes(self):
        self.a.planner.provider='cloud';before=self.b.available_balance()
        nodes=[{'id':'n1','tool':'bills','args':{'start':'2026-10-01','end':'2026-10-27'},'depends_on':[]}]
        answer={'dialogue':{'kind':'explain','message':'先核对购物中的大额支出用途，再决定是否调整。'}}
        with patch.object(self.a.planner,'plan',return_value=({'observe':nodes},'model')),patch.object(self.a.planner,'model_plan',return_value=answer):
            r=self.a.chat('s','最近花得有点多，帮我看看怎么调整')
        self.assertEqual(r['savings_followup']['start'],'2026-10-01')
        self.assertEqual(r['savings_followup']['count'],3)
        self.assertEqual(self.b.available_balance(),before)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_rolling_reminder_recomputes_its_window_on_the_next_day(self):
        frozen=datetime.fromisoformat('2026-10-27T12:00:00+08:00')
        for tid,day,amount in [('old-edge','2026-10-01',-1000),('new-edge','2026-10-28',-2000)]:
            self.b.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',(tid,day+'T12:00:00+08:00','expense','餐饮','餐饮',amount,None))
        with patch('savings_actions.now',return_value=frozen):
            c=create_context(self.b,'s',self.report,'看看哪里能省钱')
            r=save_reminder(self.b,'s',{'context_id':c['id'],'category':'餐饮','limit_fen':100000,'mode':'rolling','confirmed':True})['spending_reminder']
            self.assertEqual(r['total_fen'],6000)
        with patch('savings_actions.now',return_value=frozen+timedelta(days=1)):
            r=reminder_status(self.b,'s')[0]
            self.assertEqual(r['start'],'2026-10-02');self.assertEqual(r['end'],'2026-10-28')
            self.assertEqual(r['total_fen'],7000)

    def test_saving_motive_does_not_capture_explicit_cancellation(self):
        from savings_actions import is_savings_request
        self.assertFalse(is_savings_request('帮我取消云盘订阅，省点钱'))
        self.assertFalse(is_savings_request('取消云盘订阅，帮我省钱'))
        self.assertTrue(is_savings_request('分析消费看看哪里能省钱，不要取消订阅'))

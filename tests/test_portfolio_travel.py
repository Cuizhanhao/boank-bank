import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent
from banking import BankError,now,dumps
from portfolio_travel import portfolio,travel,entry,trip_patch,read_trip

class PortfolioTravelTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)
        self.b.db.execute('UPDATE account SET balance=1000000')
        self.b.db.execute('DELETE FROM holdings');self.b.db.execute('DELETE FROM position_unlock')
        self.b.db.executemany('INSERT INTO holdings VALUES(?,?)',[('p1',2000000),('p2',5000000)])
        self.b.db.executemany('INSERT INTO position_unlock VALUES(?,?)',[('p1',(now()-timedelta(days=2)).isoformat()),('p2',(now()+timedelta(days=30)).isoformat())])

    def trip(self,**patch):return travel(self.b,'s',{'patch':{'budget_fen':800000,'reserve_fen':500000,'departure':(now()+timedelta(days=20)).date().isoformat(),**patch}})['travel_budget']

    def job(self,session='s',amount=100000,days=3,kind='schedule_transfer'):
        self.b.db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,NULL,?)',('job-'+session,session,kind,dumps({'amount':amount,'name':'预约'}),(now()+timedelta(days=days)).isoformat(),'scheduled','source-'+session))

    def test_portfolio_structure_is_principal_not_market_value_or_profit(self):
        before=self.b.available_balance();r=portfolio(self.b,'s')['portfolio_analysis']
        self.assertEqual(r['principal_fen'],7000000);self.assertEqual(r['redeemable_now_fen'],2000000)
        self.assertEqual(sum(x['amount_fen'] for x in r['risk_distribution']),7000000)
        self.assertEqual(r['largest_position']['share_bps'],7143);self.assertNotIn('profit_fen',r)
        self.assertEqual(self.b.available_balance(),before)

    def test_deadline_counts_arrival_wait_and_only_owned_commitments(self):
        self.job();self.job('other',900000)
        today=now().date().isoformat()
        same=portfolio(self.b,'s',{'need_fen':5000000,'by_date':today})['portfolio_analysis']['funding']
        self.assertEqual(same['eligible_redemption_fen'],0)
        future=portfolio(self.b,'s',{'need_fen':5000000,'by_date':(now()+timedelta(days=20)).date().isoformat()})['portfolio_analysis']['funding']
        self.assertEqual(future['scheduled_outflow_fen'],100000);self.assertEqual(future['eligible_redemption_fen'],2000000)
        self.assertEqual(future['remaining_shortfall_fen'],2100000)

    def test_unknown_unlock_empty_and_locked_are_not_available_cash(self):
        self.b.db.execute("DELETE FROM position_unlock WHERE product='p2'")
        r=portfolio(self.b,'s')['portfolio_analysis'];self.assertEqual(r['unknown_unlock_fen'],5000000)
        self.b.db.execute('UPDATE account SET locked=1')
        r=portfolio(self.b,'s',{'need_fen':999999,'by_date':(now()+timedelta(days=100)).date().isoformat()})['portfolio_analysis']
        self.assertEqual(r['redeemable_now_fen'],0);self.assertEqual(r['funding']['eligible_redemption_fen'],0)
        self.b.db.execute('DELETE FROM holdings');r=portfolio(self.b,'s')['portfolio_analysis'];self.assertIsNone(r['largest_position'])

    def test_pending_redemption_is_session_scoped_and_not_counted_as_cash(self):
        self.job(kind='redeem');self.job('other',kind='redeem')
        r=portfolio(self.b,'s')['portfolio_analysis'];self.assertEqual(len(r['pending']),1)
        self.assertEqual(r['pending'][0]['amount_fen'],100000)

    def test_portfolio_params_and_natural_entries(self):
        for body in ({'need_fen':100},{'by_date':'2099-01-01'},{'need_fen':True,'by_date':now().date().isoformat()},{'execute':True}):
            with self.subTest(body=body),self.assertRaises(BankError):portfolio(self.b,'s',body)
        for text in ('持仓分析','分析我的持仓','帮我看看我的持仓分布'):
            self.assertIn('portfolio_analysis',self.a.chat('s',text))
        self.assertIsNone(entry(self.b,'s','查看我的持仓'))
        self.assertIsNone(entry(self.b,'s','分析持仓然后给房东转账100元'))

    def test_travel_asks_only_missing_field_and_retains_followups(self):
        a=self.a.chat('s','旅行预算')['travel_budget'];self.assertEqual(a['question'],'budget_fen')
        b=self.a.chat('s','预算8000元，生活费留5000元')['travel_budget'];self.assertEqual(b['question'],'departure')
        c=self.a.chat('s','下个月20号')['travel_budget'];self.assertIsNone(c['question'])
        d=self.a.chat('s','预算改为6000元')['travel_budget'];self.assertEqual(d['preferences']['reserve_fen'],500000)
        self.assertEqual(d['preferences']['departure'],c['preferences']['departure']);self.assertEqual(d['preferences']['budget_fen'],600000)

    def test_budget_money_rounds_to_exact_sum_and_never_invents_quotes_or_income(self):
        self.job();self.job('other',999999)
        before=self.b.available_balance();r=self.trip(budget_fen=12345,reserve_fen=100000)
        self.assertEqual(sum(v['amount_fen'] for v in r['allocation']),12345)
        self.assertEqual(r['funding']['remaining_fen'],787655)
        self.assertIn('不是实时报价',r['notice']);self.assertEqual(self.b.available_balance(),before)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_travel_reports_shortfall_and_does_not_use_investment_balance(self):
        r=self.trip();self.assertEqual(r['funding']['shortfall_fen'],300000)
        self.assertEqual(r['funding']['available_fen'],1000000)
        self.assertNotIn('income_fen',r['funding'])

    def test_custom_allocation_and_invalid_values(self):
        r=self.trip(split_percent={'交通':20,'住宿':40,'餐饮':20,'游玩':15,'机动':5})
        self.assertEqual(r['allocation'][0]['amount_fen'],160000)
        for value in (True,-1,100000001):
            with self.assertRaises(BankError):self.trip(budget_fen=value)
        for values in ({'交通':100},{'交通':20,'住宿':40,'餐饮':20,'游玩':15,'机动':True}):
            with self.assertRaises(BankError):self.trip(split_percent=values)
        with self.assertRaises(BankError):travel(self.b,'s',{'patch':{'days':91}})
        with self.assertRaises(BankError):travel(self.b,'s',{'patch':{'mode':'pay'}})

    def test_travel_session_expiry_reset_and_topic_switch(self):
        self.trip();self.assertIsNone(read_trip(self.b,'other'))
        self.a.chat('s','查询余额');self.assertIsNone(entry(self.b,'s','预算6000元'))
        later=now()+timedelta(minutes=31)
        with patch('portfolio_travel.now',return_value=later):self.assertIsNone(read_trip(self.b,'s'))
        self.b.clear_conversation('s');self.assertIsNone(read_trip(self.b,'s'))

    def test_dates_and_negations_never_start_payment(self):
        self.assertIsNone(entry(self.b,'s','不要做旅行预算'))
        self.assertIsNone(entry(self.b,'s','旅行预算8000元并付款'))
        self.assertEqual(trip_patch('去成都玩5天，预算8000元，留5000元')['days'],5)
        with self.assertRaises(BankError):trip_patch('预算-100元')
        with self.assertRaises(BankError):trip_patch('预算1.234元')


import json
import unittest
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent
from record_queries import redemption_entry,redemption_view


class RedemptionEntryTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)
        self.b.db.execute('DELETE FROM holdings')
        self.b.db.executemany('INSERT INTO holdings VALUES(?,?)',[('p1',120000),('p2',330000)])
        self.b.db.executemany('INSERT OR REPLACE INTO position_unlock VALUES(?,?)',[('p1','2000-01-01T00:00:00+08:00'),('p2','2099-01-01T00:00:00+08:00')])

    def test_generic_requests_query_real_holdings_without_model_or_redemption_proposal(self):
        self.a.planner.provider='cloud';before=self.b.available_balance()
        for text in ['申请赎回','我要赎回','我想申请赎回我的理财产品','帮我办理基金赎回','赎回申请','我要赎回一部分理财','申请赎回'+self.b.PRODUCTS[0]['name']]:
            with self.subTest(text=text),patch.object(self.a.planner,'plan',side_effect=AssertionError('unambiguous read entry')):
                r=self.a.chat('s',text)
                self.assertNotIn('plan',r);self.assertEqual(r['query_topic'],'holdings_query')
                rows={h['product']:h for h in r['redemption_holdings']['holdings']}
                self.assertEqual(rows['p1']['available_fen'],120000);self.assertTrue(rows['p1']['can_apply_redeem'])
                self.assertEqual(rows['p2']['available_fen'],0);self.assertFalse(rows['p2']['can_apply_redeem'])
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0);self.assertEqual(self.b.available_balance(),before)

    def test_entry_does_not_swallow_priced_orders_negations_consultations_or_compounds(self):
        for text in ['赎回安心现金500元','帮我赎回一千元','不要申请赎回','取消赎回申请','申请赎回需要哪些条件','赎回后多久到账','查看余额然后申请赎回','如果收益为负就赎回','赎回后转给房东']:
            self.assertFalse(redemption_entry(text,self.b.PRODUCTS),text)

    def test_empty_positions_pending_settlement_and_account_lock_are_distinct(self):
        for sid,name in [('s','自己的待结算'),('other','其他会话待结算')]:
            self.b.db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,NULL,?)',('job-'+sid,sid,'redeem',json.dumps({'name':name,'amount':8800}),'2099-01-01T00:00:00+08:00','scheduled','source-'+sid))
        self.b.db.execute('UPDATE account SET locked=1')
        locked=redemption_view(self.b,'s');self.assertTrue(locked['account_locked']);self.assertTrue(all(not h['can_apply_redeem'] for h in locked['holdings']))
        self.b.db.execute('DELETE FROM holdings')
        r=self.a.chat('s','申请赎回')['redemption_holdings'];self.assertEqual(r['holdings'],[])
        self.assertEqual([j['name'] for j in r['pending']],['自己的待结算'])
        self.assertEqual(r['pending'][0]['amount_fen'],8800)

    def test_existing_pending_business_is_preserved_while_showing_holdings(self):
        p=self.a.chat('s','规则：申请银行卡')['plan']
        r=self.a.chat('s','申请赎回')
        self.assertIn('redemption_holdings',r);self.assertNotIn('plan',r)
        self.assertEqual(self.b.get_pending('s',p['id'])['status'],'pending')
        self.assertEqual(self.b.db.execute("SELECT COUNT(*) FROM plans WHERE status='pending'").fetchone()[0],1)

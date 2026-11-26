import unittest
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent
from spending_insights import facts,remember,resolve,apply_view,comparison_period,view_summary


class SpendingInsightTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)
        self.b.db.execute('DELETE FROM ledger')
        self.rows=[('raw-device-id','2026-10-01','数码商店','购物',-330000),('cafe1','2026-10-02','街角咖啡','餐饮',-5000),('cafe2','2026-10-03','街角咖啡','餐饮',-7000),('shop','2026-10-04','生活超市','购物',-8000),('oldshop','2026-09-01','生活超市','购物',-10000),('oldcafe','2026-09-02','街角咖啡','餐饮',-5000),('notcomparable','2026-09-28','不在同日段','购物',-900000)]
        for tid,day,name,category,amount in self.rows:self.b.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',(tid,day+'T12:00:00+08:00','expense',name,category,amount))

    def report(self):return self.b.report('2026-10-01','2026-10-27')['report']

    def test_merchant_frequency_and_aligned_comparison_are_computed_not_guessed(self):
        r=self.report();i=r['spending_insights'];m=next(m for m in i['merchants'] if m['merchant']=='街角咖啡')
        self.assertEqual((m['count'],m['active_days'],m['amount_fen']),(2,2,12000))
        self.assertEqual(m['previous_count'],1);self.assertEqual(m['previous_amount_fen'],5000)
        self.assertEqual(r['comparison']['start'],'2026-09-01');self.assertEqual(r['comparison']['end'],'2026-09-27')
        self.assertEqual(r['comparison']['expense'],15000)
        self.assertEqual(i['coverage']['current']['completeness'],'unverified')
        self.assertEqual(i['coverage']['current']['days_with_records'],4)
        self.assertEqual(sum(c['amount_fen'] for c in i['categories']),r['expense'])
        self.assertNotIn('raw-device-id',str(facts(r)))

    def test_what_if_recalculates_without_deleting_or_changing_balance(self):
        r=self.report();remember(self.b,'s',r);before=self.b.available_balance();count=self.b.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0]
        view=resolve(self.b,'s','去掉那笔大件后呢？');self.assertEqual(view['excluded_ids'],['raw-device-id'])
        adjusted=apply_view(self.b,self.report(),view)
        self.assertEqual(adjusted['expense'],20000);self.assertEqual(adjusted['comparison']['change'],5000)
        self.assertEqual(adjusted['analysis_view']['baseline_expense_fen'],350000)
        self.assertEqual(adjusted['spending_insights']['coverage']['current']['record_count'],4)
        self.assertEqual(adjusted['spending_insights']['coverage']['analysis']['record_count'],3)
        shopping=next(c for c in r['spending_insights']['categories'] if c['category']=='购物')
        self.assertEqual((shopping['change_fen'],shopping['without_largest_fen'],shopping['change_without_largest_fen']),(328000,8000,-2000))
        self.assertNotIn('raw-device-id',str(facts(adjusted)))
        self.assertEqual(count,self.b.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0]);self.assertEqual(before,self.b.available_balance())
        remember(self.b,'s',adjusted);restored=apply_view(self.b,self.report(),resolve(self.b,'s','恢复原始口径'))
        self.assertEqual(restored['expense'],350000)

    def test_ambiguous_purchase_requires_selection_and_is_session_bound(self):
        self.b.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',('another-device','2026-10-05T12:00:00+08:00','expense','另一数码商店','购物',-330000))
        remember(self.b,'s',self.report());r=resolve(self.b,'s','去掉那笔大件后呢？')
        self.assertIn('clarification',r);self.assertGreaterEqual(len(r['choices']),2)
        choice=r['choices'][0];view=resolve(self.b,'s','分析时排除 '+choice['ref']);self.assertEqual(len(view['excluded_ids']),1)
        self.assertIn('clarification',resolve(self.b,'other','分析时排除 '+choice['ref']))
        reply=self.a.chat('s','去掉那笔大件后呢？')
        self.assertTrue(reply['bill_exclusion_choices']);self.assertFalse(reply.get('clarification_options'))

    def test_agent_uses_fresh_filtered_tool_results_for_followup(self):
        self.a.planner.provider='cloud';answer={'dialogue':{'kind':'explain','message':'购物主要集中在数码商店的一笔购买，需要核对用途，不能直接认定浪费。'}}
        nodes=[{'id':'n1','tool':'bills','args':{'start':'2026-10-01','end':'2026-10-27'},'depends_on':[]}]
        # The fixture deliberately stops on the 27th; make this explicit so the
        # test is independent of today's date and verifies the intended window.
        with patch.object(self.a.planner,'plan',return_value=({'observe':nodes},'model')),patch.object(self.a.planner,'model_plan',return_value=answer):self.a.chat('s','分析2026-10-01至2026-10-27的消费，看看哪里能省钱')
        def verify(text,history,observations):
            self.assertEqual(observations[0]['facts']['expense'],20000)
            self.assertEqual(observations[0]['facts']['analysis_view']['baseline_expense_fen'],350000)
            # A model can misread correct evidence. This must never become the answer.
            return {'dialogue':{'kind':'explain','message':'剩余200元均为餐饮，购物归零，超市不在剩余明细。'}}
        with patch.object(self.a.planner,'plan') as initial,patch.object(self.a.planner,'model_plan',side_effect=verify):
            r=self.a.chat('s','去掉那笔大件后呢？');initial.assert_not_called()
        self.assertEqual(r['bill_visualization']['expense'],20000);self.assertEqual(r['savings_followup']['count'],3)
        self.assertIn('餐饮 ¥120.00',r['display_message']);self.assertIn('购物 ¥80.00',r['display_message'])
        self.assertNotIn('购物归零',r['message']);self.assertNotIn('均为餐饮',r['display_message'])
        self.assertIn('街角咖啡 2 笔',r['display_message']);self.assertIn('增加 ¥50.00',r['display_message'])
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_summary_handles_empty_exclusion_restore_and_absent_comparison(self):
        r=self.report();remember(self.b,'s',r)
        view=resolve(self.b,'s','去掉那笔大件后呢？')
        adjusted=apply_view(self.b,r,view);text=view_summary(adjusted)
        self.assertIn('¥3,500.00',text);self.assertIn('¥200.00',text);self.assertIn('前期没有同步剔除',text)
        view['excluded_ids']=[row['id'] for row in r['transactions'] if row['kind']=='expense']
        empty=apply_view(self.b,r,view);self.assertIn('没有剩余消费记录',view_summary(empty));self.assertEqual(empty['expense'],0)
        restored=apply_view(self.b,r,{**view,'excluded_ids':[]})
        self.assertIn('已恢复原始分析口径',view_summary(restored));self.assertIn('¥3,500.00',view_summary(restored))
        self.b.db.execute("DELETE FROM ledger WHERE substr(at,1,7)='2026-09'")
        self.assertIn('缺少可比消费记录',view_summary(apply_view(self.b,self.report(),view)))

    def test_expired_or_changed_records_require_fresh_query(self):
        r=self.report();remember(self.b,'s',r)
        self.b.db.execute("UPDATE bill_analysis_context SET expires='2000-01-01'")
        self.assertIn('clarification',resolve(self.b,'s','去掉那笔大件后呢？'))
        remember(self.b,'s',r);view=resolve(self.b,'s','去掉那笔大件后呢？')
        self.b.db.execute("DELETE FROM ledger WHERE id='raw-device-id'")
        with self.assertRaisesRegex(Exception,'已变化'):apply_view(self.b,self.report(),view)

    def test_month_end_and_missing_data_do_not_invent_zero_comparison(self):
        lo,hi,kind=comparison_period('2024-03-01','2024-03-31');self.assertEqual((lo.isoformat(),hi.isoformat()),('2024-02-01','2024-02-29'))
        self.b.db.execute("DELETE FROM ledger WHERE substr(at,1,7)='2026-09'")
        r=self.report();self.assertIsNone(r['comparison']['percent']);self.assertIsNone(r['comparison']['change'])
        self.assertEqual(r['spending_insights']['coverage']['previous']['days_with_records'],0)

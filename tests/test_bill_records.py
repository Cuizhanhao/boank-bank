import unittest
from datetime import date,datetime
from unittest.mock import patch
from banking import TZ
from bank_p1 import ProductBank,ProductAgent
from bill_records import browse_request,recent_months

class BillRecordTests(unittest.TestCase):
    def test_calendar_month_default_and_explicit_dates(self):
        with patch('bill_records.now',return_value=datetime(2026,11,1,tzinfo=TZ)):
            for text in ['查看流水','查看账单','帮我看看最近三个月的流水','规则：查看账单']:
                self.assertEqual(browse_request(text),{'start':'2026-08-01','end':'2026-11-01','direction':'all'})
            self.assertEqual(browse_request('查看2026-09-02到2026-09-12的收入账单'),{'start':'2026-09-02','end':'2026-09-12','direction':'income'})
        self.assertEqual(recent_months(date(2026,5,31)),date(2026,2,28))
    def test_analysis_export_compound_and_unknown_time_are_not_browsing(self):
        for text in ['分析账单','分析本月账单','看看账单哪里能省钱','打印流水','帮我拉份流水','查看账单然后转账','查看上季度账单','不要查看账单','收入','支出','分析本月收入','看看支出怎么省钱','查看收入证明','查看模型输出','查看收入然后转账']:
            self.assertIsNone(browse_request(text),text)
    def test_standalone_income_and_outflow_queries_select_ledger_filter(self):
        with patch('bill_records.now',return_value=datetime(2026,11,1,tzinfo=TZ)):
            for text,direction in [('查看收入','income'),('查询收入','income'),('帮我看看收入','income'),('查看支出','outflow'),('查看输出','outflow'),('查看之处','outflow'),('看下收支','all')]:
                self.assertEqual(browse_request(text),{'start':'2026-08-01','end':'2026-11-01','direction':direction},text)
            self.assertEqual(browse_request('查看2026-09-02到2026-09-12的支出'),{'start':'2026-09-02','end':'2026-09-12','direction':'outflow'})
    def test_read_does_not_call_model_or_create_plan_and_retains_records(self):
        b=ProductBank(':memory:');self.addCleanup(b.db.close);a=ProductAgent(b)
        with b.db:
            b.db.execute('DELETE FROM ledger')
            b.db.executemany('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',[
                ('i','2026-10-02T10:00:00+08:00','income','工资','收入',100000),
                ('o','2026-10-03T10:00:00+08:00','expense','午餐','餐饮',-2000),
                ('t','2026-10-04T10:00:00+08:00','transfer','房东','转账',-30000)])
        before=b.account()['balance']
        with patch.object(a.planner,'plan',side_effect=AssertionError('browse must be tool-only')):
            result=a.chat('s','查看2026-10-01到2026-10-10的账单')
            income=a.chat('s','查看2026-10-01到2026-10-10的收入')
            outflow=a.chat('s','查看2026-10-01到2026-10-10的输出')
        self.assertEqual(income['bill_direction'],'income')
        self.assertEqual(outflow['bill_direction'],'outflow')
        self.assertEqual(result['bill_display'],'records');self.assertNotIn('bill_visualization',result)
        self.assertEqual(len(result['report']['transactions']),3);self.assertEqual(result['report']['expense'],2000)
        self.assertEqual(b.account()['balance'],before)
        self.assertEqual(b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
    def test_explicit_analysis_is_not_simple_query(self):
        from planner import simple_bill_query
        self.assertFalse(simple_bill_query('分析本月账单'))
        self.assertTrue(simple_bill_query('查询今天消费'))

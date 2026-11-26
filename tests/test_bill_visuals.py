import unittest
from bill_visuals import visualization


class BillVisualizationTests(unittest.TestCase):
    def report(self):
        def row(kind,amount,category,day):return dict(kind=kind,amount=amount,category=category,at='2026-10-'+day+'T12:00:00+08:00')
        return dict(start='2026-10-01',end='2026-10-27',categories={'餐饮':15000,'购物':320000},
                    transactions=[row('expense',-10000,'餐饮','01'),row('expense',-5000,'餐饮','02'),row('expense',-320000,'购物','20'),row('income',1000000,'工资','02'),row('transfer',-80000,'转账','03'),row('redeem',40000,'赎回','04')],
                    comparison={'start':'2026-09-04','end':'2026-09-30','expense':12000,'has_records':True})

    def test_income_and_consumption_exclude_transfers_and_redemption(self):
        d=visualization(self.report(),'本月收支对比')
        self.assertEqual(d['expense'],335000);self.assertEqual(d['income'],1000000)
        self.assertEqual(sum(p['amount'] for p in d['trend']),d['expense'])
        self.assertEqual(d['anomaly'],{'count':1,'amount':320000})

    def test_request_selects_chart_and_last_category_restriction_wins(self):
        for request,kind in [('消费占比','category'),('看看每周消费趋势','trend'),('比较前期消费','comparison'),('本月收入消费','cashflow'),('异常消费','anomaly')]:
            self.assertEqual(visualization(self.report(),request)['kind'],kind)
        d=visualization(self.report(),'只看餐饮购物 只看餐饮')
        self.assertEqual(d['expense'],15000);self.assertIsNone(d['comparison']);self.assertFalse(d['cashflow_available'])
        self.assertEqual(d['category_filter'],['餐饮'])

    def test_empty_category_and_missing_days_are_not_fabricated(self):
        d=visualization(self.report(),'只看医疗的每日趋势')
        self.assertEqual(d['expense'],0);self.assertEqual(d['trend'],[])
        self.assertEqual(d['category_filter'],['医疗'])
        self.assertEqual(visualization(self.report())['granularity'],'周')
        self.assertEqual(visualization(self.report(),'按天展示本月消费趋势')['granularity'],'日')
        self.assertEqual(visualization(self.report(),'每周趋势 改为按月')['granularity'],'月')

    def test_report_api_has_chart_and_no_extra_account_identifiers(self):
        from bank_p1 import ProductBank
        b=ProductBank(':memory:');self.addCleanup(b.db.close)
        d=b.report('2026-10-01','2026-10-27')['bill_visualization']
        self.assertNotIn('transactions',d);self.assertNotIn('account',d)
        self.assertEqual(sum(d['categories'].values()),d['expense'])

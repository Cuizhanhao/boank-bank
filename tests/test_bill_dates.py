import unittest
from datetime import datetime,timedelta
from unittest.mock import Mock,patch
from planner import period,simple_bill_query
from banking import TZ,now,dumps
from bank_p1 import ProductBank
from agent import Agent


class BillDateTests(unittest.TestCase):
    def test_relative_dates_cross_year_and_week(self):
        with patch('planner.now',return_value=datetime(2026,1,1,12,tzinfo=TZ)):
            for text,expected in [('今天',('2026-01-01','2026-01-01')),('昨天',('2025-12-31','2025-12-31')),('前天',('2025-12-30','2025-12-30')),('本周',('2025-12-29','2026-01-01')),('上周',('2025-12-22','2025-12-28'))]:
                self.assertEqual(period(text),dict(zip(('start','end'),expected)))

    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        self.planner=Mock(provider='cloud')
        self.planner.plan.side_effect=AssertionError('明确账单问题不应请求模型追问')
        self.agent=Agent(self.bank,self.planner)

    def test_today_uses_actual_ledger_and_excludes_transfers(self):
        with self.bank.db:
            self.bank.db.execute('DELETE FROM ledger')
            for id,day,kind,amount in [('a',now(),'expense',-1200),('b',now()-timedelta(days=1),'expense',-5500),('c',now(),'transfer',-9999)]:
                self.bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',(id,day.isoformat(),kind,'模拟记录','测试',amount))
        result=self.agent.chat('a','我今天花了多少钱')
        self.assertEqual(result['report']['expense'],1200)
        self.assertEqual(result['report']['start'],now().date().isoformat())
        self.assertIn('不含转账',result['message'])
        self.assertEqual(self.agent.chat('a','昨天')['report']['expense'],5500)
        self.assertEqual(self.agent.chat('a','前天')['report']['expense'],0)

    def test_missing_period_then_today(self):
        self.assertEqual(self.agent.chat('a','我花了多少钱')['dialogue'],'clarify')
        self.assertIn('report',self.agent.chat('a','今天'))
        self.planner.plan.assert_not_called()

    def test_colloquial_period_followups(self):
        self.agent.chat('a','我今天花了多少钱')
        for text,period_text in [('那昨天呢','昨天'),('那么上个月呢？','上个月'),('再看看本周','本周')]:
            result=self.agent.chat('a',text)
            self.assertEqual(result['report']['start'],period(period_text)['start'])
            self.assertEqual(result['report']['end'],period(period_text)['end'])
        self.planner.plan.assert_not_called()

    def test_existing_model_clarification_is_understood(self):
        with self.bank.db:
            self.bank.db.execute('INSERT INTO agent_memory VALUES(?,?,?)',('a',dumps([{'user':'我今天花了多少钱','question':'请问您想查询哪段时间的支出？'}]),(now()+timedelta(minutes=10)).isoformat()))
        self.assertIn('report',self.agent.chat('a','今天'))

    def test_no_cross_session_or_expired_context(self):
        self.agent.chat('a','我花了多少钱')
        self.planner.plan.side_effect=None;self.planner.plan.return_value=({'dialogue':{'kind':'clarify','message':'请说明要办理什么业务。'}},'model')
        self.assertNotIn('report',self.agent.chat('b','今天'))
        with self.bank.db:self.bank.db.execute("UPDATE agent_memory SET expires='2000-01-01'")
        self.assertNotIn('report',self.agent.chat('a','今天'))

    def test_mixed_intents_not_swallowed(self):
        for text in ['今天花了多少钱然后给房东转100元','取消今天的转账','不要查询今天消费','今天和昨天花了多少钱']:
            self.assertFalse(simple_bill_query(text))

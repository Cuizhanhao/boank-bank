import unittest
from unittest.mock import Mock
from datetime import timedelta
from agent import Agent
from bank_v2 import ServiceBank
from banking import now, dumps, BankError
from planner import validate_nodes, READ_TOOLS


def node(tool,args=None):
    return {'id':'n1','tool':tool,'args':args or {},'depends_on':[]}


class AgentLoopTests(unittest.TestCase):
    def setUp(self):
        self.bank=ServiceBank(':memory:')
        self.addCleanup(self.bank.db.close)
        self.planner=Mock(provider='cloud')
        self.agent=Agent(self.bank,self.planner)

    def test_cashflow_observe_clarify_preserves_evidence_without_trade(self):
        self.planner.plan.return_value=({'observe':[node('cashflow_query')]},'model')
        self.planner.model_plan.return_value={'dialogue':{'kind':'clarify','message':'这笔钱什么时候要用？'}}
        result=self.agent.chat('a','根据我的收支安排闲钱')
        self.assertEqual(result['execution_trace']['steps'][0]['tool'],'cashflow_query')
        self.assertIn('可用余额',result['message'])
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_goal_session_expiry_and_no_authorization(self):
        goal=dict(name='学费',due='2027-01-01',required_fen=10000,budget_fen=20000)
        self.bank.db.execute('INSERT INTO advisory_context VALUES(?,?,?)',('a',dumps(goal),(now()+timedelta(minutes=5)).isoformat()))
        facts,_=self.agent.observe_for_plan('a',[node('goal_context')])
        self.assertEqual(facts[0]['facts']['goal']['budget_fen'],20000)
        self.assertEqual(facts[0]['facts']['authorization'],'none')
        other,_=self.agent.observe_for_plan('b',[node('goal_context')])
        self.assertIsNone(other[0]['facts']['goal'])
        self.bank.db.execute('UPDATE advisory_context SET expires=?',((now()-timedelta(seconds=1)).isoformat(),))
        expired,_=self.agent.observe_for_plan('a',[node('goal_context')])
        self.assertIsNone(expired[0]['facts']['goal'])

    def test_bill_observation_excludes_raw_transactions(self):
        facts,_=self.agent.observe_for_plan('a',[node('bills',{'start':'2026-10-01','end':'2026-10-25'})])
        self.assertNotIn('transactions',facts[0]['facts'])
        self.assertIn('expense',facts[0]['facts'])

    def test_new_reads_do_not_accept_authorization_fields(self):
        for name in ('cashflow_query','goal_context'):
            self.assertIn(name,READ_TOOLS)
            with self.assertRaises(BankError):validate_nodes([node(name,{'confirmed':True})])

    def test_first_turn_receives_confirmed_goal_context(self):
        self.bank.db.execute('INSERT INTO advisory_context VALUES(?,?,?)',('a',dumps({'name':'学费','budget_fen':20000}),(now()+timedelta(minutes=5)).isoformat()))
        self.planner.plan.return_value=({'dialogue':{'kind':'clarify','message':'预算多少？'}},'model')
        self.agent.chat('a','帮我安排闲钱')
        history=self.planner.plan.call_args.args[2]
        self.assertIn('confirmed_goal',history[0])

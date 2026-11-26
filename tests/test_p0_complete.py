import json
import unittest
from unittest.mock import Mock, patch
from datetime import timedelta
from agent import Agent
from bank_p1 import ProductBank, ProductAgent
from banking import BankError, now
from business_context import read_context
from planner import validate_nodes
from transaction_queries import parse_filters, search_transactions


def node(tool,args=None):return {'id':'n1','tool':tool,'args':args or {},'depends_on':[]}


class P0CompleteTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=ProductAgent(self.bank)

    def test_three_observation_rounds_then_confirmable_plan(self):
        p=Mock(provider='cloud');p.plan.return_value=({'observe':[node('balance')]},'model')
        p.model_plan.side_effect=[{'observe':[node('assessment_status')]},{'observe':[node('holdings_query')]},[node('transfer',{'target':'c1','amount':200000})]]
        a=Agent(self.bank,p);result=a.chat('a','查清账户资料后给房东转2000元')
        self.assertEqual(p.model_plan.call_count,3)
        steps=json.loads(self.bank.db.execute('SELECT nodes FROM workflows WHERE id=?',(result['workflow_id'],)).fetchone()[0])
        self.assertEqual(len({s['id'] for s in steps}),4)
        self.assertEqual([s['status'] for s in steps],['done','done','done','waiting'])
        self.assertEqual(self.bank.daily(),0)

    def test_fourth_round_rejected(self):
        p=Mock(provider='cloud');p.plan.return_value=({'observe':[node('balance')]},'model')
        p.model_plan.side_effect=[{'observe':[node('assessment_status')]},{'observe':[node('holdings_query')]},{'observe':[node('cards')]}]
        with self.assertRaisesRegex(BankError,'预算'):Agent(self.bank,p).chat('a','组合查询')
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_duplicate_query_stops(self):
        p=Mock(provider='cloud');p.plan.return_value=({'observe':[node('balance')]},'model');p.model_plan.return_value={'observe':[node('balance')]}
        with self.assertRaisesRegex(BankError,'重复查询'):Agent(self.bank,p).chat('a','查清余额再规划')

    def test_observation_budget_timeout_never_creates_proposal(self):
        p=Mock(provider='cloud');p.plan.return_value=({'observe':[node('balance')]},'model')
        with patch('agent.time.monotonic',side_effect=[0,61]):
            with self.assertRaisesRegex(BankError,'预算'):Agent(self.bank,p).chat('a','查清余额再规划')
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_observe_model_response_can_continue_but_not_write(self):
        from planner import Planner
        from unittest.mock import MagicMock
        p=Planner();p.provider='cloud';p.endpoint='https://api.deepseek.com/chat/completions';p.model='test';p.key='test-only'
        response=MagicMock();response.__enter__.return_value=response
        for tool,args,valid in [('cards',{},True),('transfer',{'target':'c1','amount':100},False)]:
            response.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps({'nodes':[node(tool,args)],'observe':True})}}]}).encode()
            with patch('planner.build_opener') as opener:
                opener.return_value.open.return_value=response
                if valid:self.assertIn('observe',p.model_plan('查询资料',observations=[{'tool':'balance','facts':{'available_fen':100}}]))
                else:
                    with self.assertRaises(BankError):p.model_plan('查询资料',observations=[{'tool':'balance','facts':{'available_fen':100}}])

    def test_intervening_query_preserves_unresolved_goal(self):
        with patch.object(self.agent.planner,'plan',return_value=({'dialogue':{'kind':'clarify','message':'要转多少？'}},'model')):
            self.agent.chat('a','给房东转账')
        self.agent.chat('a','查看我的风险测评等级')
        state=read_context(self.bank,'a')
        self.assertIn('给房东转账',state['unresolved_goal']['inputs'])
        self.assertEqual(state['last_query']['tool'],'assessment_status')
        self.assertNotIn('unresolved_goal',read_context(self.bank,'b'))
        self.bank.clear_conversation('a')
        self.assertNotIn('unresolved_goal',read_context(self.bank,'a'))

    def test_context_expiry_and_sensitive_input(self):
        with patch.object(self.agent.planner,'plan',return_value=({'dialogue':{'kind':'clarify','message':'请明确需求'}},'model')):
            self.agent.chat('a','我的验证码123456')
        self.assertNotIn('123456',json.dumps(read_context(self.bank,'a')))
        self.bank.db.execute("UPDATE business_context SET expires='2000-01-01'")
        self.assertNotIn('unresolved_goal',read_context(self.bank,'a'))

    def test_pending_plan_truth_survives_queries(self):
        p=self.agent.chat('a','给张三转账2000元')['plan']
        self.agent.chat('a','查看持仓')
        self.assertEqual(read_context(self.bank,'a')['pending_proposal']['amount'],200000)
        q=self.agent.chat('a','金额改成3000元')['plan']
        self.assertEqual(read_context(self.bank,'a')['pending_proposal']['id'],q['id'])
        self.assertNotEqual(p['id'],q['id'])

    def seed_plans(self):
        p=self.agent.chat('a','给张三转账3000元')['plan']
        original=self.bank.db.execute('SELECT * FROM plans WHERE id=?',(p['id'],)).fetchone()
        columns=list(original.keys());values=list(original)
        values[columns.index('id')]='test-second';values[columns.index('created')]='2026-09-15T09:00:00+08:00'
        self.bank.db.execute('INSERT INTO plans VALUES('+','.join('?' for _ in values)+')',values)
        return p

    def test_exact_filter_and_duplicate_choices(self):
        p=self.seed_plans()
        r=search_transactions(self.bank,'a',{'recipient':'c1','amount':300000})
        self.assertEqual(r['query_count'],2);self.assertEqual(len(r['transaction_choices']),2)
        r=self.agent.chat('a','查看转账记录 test-second')
        self.assertEqual(r['query_count'],1);self.assertEqual(r['transaction_choices'],[])
        self.assertEqual(search_transactions(self.bank,'b',{'plan_id':p['id']})['query_count'],0)
        self.assertEqual(search_transactions(self.bank,'a',{'start':'2026-09-01','end':'2026-09-30'})['query_count'],1)

    def test_filters_are_extracted_and_validated(self):
        args=parse_filters('查询2026-09-01到2026-09-30给房东的3000元转账记录',self.bank.CONTACTS)
        self.assertEqual(args,{'recipient':'c1','start':'2026-09-01','end':'2026-09-30','amount':300000})
        validate_nodes([node('transaction_status',args)])
        for bad in [{'start':'2026-99-01'},{'plan_id':"' OR 1=1"},{'status':'anything'},{'amount':True}]:
            with self.assertRaises(BankError):validate_nodes([node('transaction_status',bad)])

    def test_unrecognized_filter_not_silently_dropped(self):
        self.assertIsNone(parse_filters('查询三个月前给房东的转账记录',self.bank.CONTACTS))
        self.assertIsNone(parse_filters('查询给陌生小王的转账记录',self.bank.CONTACTS))

    def test_observed_results_survive_dialogue_completion(self):
        p=Mock(provider='cloud');p.plan.return_value=({'observe':[node('balance')]},'model')
        p.model_plan.return_value={'dialogue':{'kind':'explain','message':'请明确下一步操作。'}}
        result=Agent(self.bank,p).chat('a','先了解可用资金')
        self.assertIn('余额',result['message']);self.assertIn('请明确',result['message'])

    def test_compound_query_is_not_swallowed_by_single_intent(self):
        from assessment_query import is_assessment_query
        from record_queries import query_intent
        self.assertFalse(is_assessment_query('查询我的持仓和风险测评等级'))
        self.assertIsNone(query_intent('查询我的持仓和风险测评等级'))
        nodes=[node('holdings_query'),{'id':'n2','tool':'assessment_status','args':{},'depends_on':['n1']}]
        with patch.object(self.agent.planner,'plan',return_value=(nodes,'model')) as plan:
            result=self.agent.chat('a','查询我的持仓和风险测评等级')
        plan.assert_called_once()
        self.assertIn('持仓',result['message']);self.assertIn('测评',result['message'])

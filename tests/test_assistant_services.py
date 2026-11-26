import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent
from banking import BankError, now, dumps
from assistant_services import goal_plan, health_check, recovery_check, with_evidence, cashflow_context
from risk_fixtures import risk_answers


class AssistantServicesTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=ProductAgent(self.bank)
        self.bank.db.execute('UPDATE account SET balance=100000000')

    def goal(self,**kwargs):
        return dict(name='三个月后房租',due=(now().date()+timedelta(days=90)).isoformat(),required_fen=3000000,monthly_fen=300000,reserve_months=6,other_fen=0,budget_fen=1000000,accept_loss=True,liquidity='locked',confirmed=True,**kwargs)

    def test_preview_needs_no_form_and_does_not_confirm_or_create(self):
        result=goal_plan(self.bank,'a',{'mode':'preview'})
        self.assertIn('初步',result['message'])
        self.assertIsNone(result['goal_preview']['required_fen'])
        self.assertNotIn('goal_plan',result)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM advisory_context').fetchone()[0],0)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        self.assertIn('未确认',with_evidence(result)['evidence']['source'])

    def test_preview_partial_shortfall_and_validation(self):
        self.bank.db.execute('UPDATE account SET balance=10000')
        result=goal_plan(self.bank,'a',{'mode':'preview','name':'房租','required_fen':900000})
        self.assertIn('仍缺',result['message'])
        self.assertIn('时间尚未确定',result['message'])
        for change in [{'required_fen':True},{'due':'2020-01-01'},{'confirmed':True},{'required_fen':-1}]:
            with self.assertRaises(BankError):goal_plan(self.bank,'a',{'mode':'preview',**change})

    def test_goal_protects_spending_and_never_creates_plan(self):
        self.bank.assess(risk_answers());before=self.bank.available_balance()
        r=goal_plan(self.bank,'a',self.goal())['goal_plan']
        self.assertEqual(r['protected_fen'],4800000)
        self.assertEqual(r['remaining_fen'],before-4800000)
        self.assertTrue(r['matches'])
        self.assertEqual(self.bank.available_balance(),before)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_principal_and_liquidity_block_nonmatching_products(self):
        self.bank.assess(risk_answers())
        for key,value in [('accept_loss',False),('liquidity','instant'),('budget_fen',0)]:
            body=self.goal();body[key]=value
            r=goal_plan(self.bank,'a',body)['goal_plan'];self.assertEqual(r['matches'],[])
            self.assertTrue(all(p['reasons'] for p in r['excluded']))

    def test_invalid_or_overbudget_goal_rejected(self):
        for key,value in [('budget_fen',100000000),('confirmed',False),('due','2026-99-99'),('monthly_fen',True),('reserve_months',1),('accept_loss','yes')]:
            body=self.goal();body[key]=value
            with self.assertRaises(BankError):goal_plan(self.bank,'a',body)

    def test_missing_assessment_not_inferred_from_balance(self):
        r=goal_plan(self.bank,'a',self.goal())['goal_plan'];self.assertEqual(r['matches'],[])
        self.assertIn('测评',r['excluded'][0]['reasons'][0])

    def test_shortfall_supports_zero_investment(self):
        self.bank.db.execute('UPDATE account SET balance=10000');body=self.goal();body['budget_fen']=0
        r=goal_plan(self.bank,'a',body)['goal_plan'];self.assertGreater(r['shortfall_fen'],0);self.assertEqual(r['remaining_fen'],0)

    def test_goal_context_not_in_model_context_and_resets(self):
        goal_plan(self.bank,'a',self.goal())
        from business_context import read_context
        self.assertNotIn('protected_fen',json.dumps(read_context(self.bank,'a')))
        self.bank.clear_conversation('a')
        self.assertIsNone(self.bank.db.execute("SELECT * FROM advisory_context WHERE session='a'").fetchone())

    def test_sparse_cashflow_not_reported_as_complete(self):
        self.bank.db.execute('DELETE FROM ledger')
        p=cashflow_context(self.bank);self.assertEqual(p['expense_count'],0);self.assertIsNone(p['monthly_reference_fen'])

    def test_health_requires_opt_in_does_not_query_subscriptions(self):
        with self.assertRaises(BankError):health_check(self.bank,'a',{})
        sql=[];self.bank.db.set_trace_callback(sql.append)
        r=health_check(self.bank,'a',{'enabled':True});self.bank.db.set_trace_callback(None)
        self.assertFalse(any('FROM subscriptions' in s for s in sql))
        self.assertIn('查询订阅',r['suggested_actions'])
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_health_job_shortfall_is_session_scoped(self):
        payload=dumps({'kind':'schedule_transfer','amount':100001000,'name':'房东'})
        self.bank.db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)',('j','a','schedule_transfer',payload,now().isoformat(),'scheduled',None,'source1'))
        result=health_check(self.bank,'a',{'enabled':True})
        self.assertTrue(any('不足以覆盖' in x['text'] for x in result['health_items']))
        other=health_check(self.bank,'b',{'enabled':True})
        self.assertFalse(any('不足以覆盖' in x['text'] for x in other['health_items']))

    def test_recovery_unknown_never_claims_failure_or_retries(self):
        r=recovery_check(self.bank,'a',{'request_id':'unknown'})
        self.assertIn('不能据此判断交易失败或成功',r['message']);self.assertNotIn('plan',r)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_recovery_uses_actual_plan_not_stale_saved_response(self):
        p=self.agent.chat('a','给张三转账2000元')['plan'];self.agent.cancel('a',p['id'])
        self.bank.db.execute('INSERT INTO requests VALUES(?,?,?,?,?)',('a','request1','/api/chat','digest',dumps({'plan':p})))
        r=recovery_check(self.bank,'a',{'request_id':'request1'})
        self.assertIn('已取消',r['message']);self.assertNotIn('等待确认',r['message'])
        other=recovery_check(self.bank,'b',{'request_id':'request1','plan_id':p['id']})
        self.assertIn('未找到属于当前会话',other['message'])

    def test_evidence_only_attached_to_grounded_results(self):
        self.assertNotIn('evidence',with_evidence({'message':'一般说明','dialogue':'explain'}))
        r=self.agent.chat('a','查看风险测评结果');self.assertEqual(r['evidence']['source'],'风险测评记录')

    def test_entries_only_open_ui(self):
        for text,action in [('资金健康检查','health_check'),('三个月后要交房租，这笔钱怎么安排','goal_plan'),('目标理财规划','goal_plan')]:
            self.assertEqual(self.agent.chat('a',text)['ui_action'],action)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_handoff_contains_recovery_context(self):
        recovery_check(self.bank,'a',{'request_id':'unknown'})
        ticket=self.bank.open_ticket('a')
        self.assertIn('最近状态核验',ticket['note'])

from risk_fixtures import risk_answers
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock
from banking import BankError, now
from bank_v2 import ServiceBank
from agent import Agent
from planner import Planner, validate_nodes, rule_tool
from formula_sandbox import calculate


class V2Tests(unittest.TestCase):
    def setUp(self):
        self.bank=ServiceBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=Agent(self.bank)

    def tearDown(self):
        self.bank.db.close()

    def approve(self,p,session='alice'):
        code=self.bank.challenge(session,p['id']).get('demo_code','') if p['level']=='red' else ''
        return self.agent.confirm(session,p['id'],True,code)

    def chat(self,text,session='alice'):
        return self.agent.chat(session,text)

    def test_subscription_query_requires_confirmation(self):
        p=self.chat('查询订阅')['plan']
        self.assertEqual(p['level'],'yellow')
        self.assertNotIn('subscriptions',self.agent.state('alice'))
        result=self.approve(p)
        self.assertIn('云盘会员',result['message'])
        self.assertIn('subscriptions',result['plan']['result'])
        self.assertEqual(len(result['plan']['result']['renewal_reminders']),2)

    def test_subscription_selection_only_cancels_chosen_item_after_confirmation(self):
        query=self.chat('规则：查询订阅')['plan']
        items=self.approve(query)['plan']['result']['subscriptions']
        selected=next(s for s in items if s['id']=='sub2')
        proposal=self.chat('规则：取消'+selected['name']+'订阅')['plan']
        self.assertEqual(proposal['target'],'sub2')
        self.assertEqual(proposal['status'],'pending')
        self.assertEqual(self.bank.db.execute("SELECT status FROM subscriptions WHERE id='sub2'").fetchone()[0],'active')
        self.approve(proposal)
        self.assertEqual(self.bank.db.execute("SELECT status FROM subscriptions WHERE id='sub2'").fetchone()[0],'cancelled')
        self.assertEqual(self.bank.db.execute("SELECT status FROM subscriptions WHERE id='sub1'").fetchone()[0],'active')

    def test_subscription_cancel_is_idempotent_and_no_debit(self):
        before=self.bank.account()['balance']
        p=self.chat('取消云盘订阅')['plan']
        self.approve(p)
        self.approve(p)
        status=self.bank.db.execute("SELECT status FROM subscriptions WHERE id='sub1'").fetchone()[0]
        self.assertEqual(status,'cancelled')
        self.assertEqual(before,self.bank.account()['balance'])

    def test_cards_require_correct_authorization_and_state(self):
        p=self.chat('挂失储蓄卡')['plan']
        self.assertEqual(p['level'],'red')
        self.agent.confirm('alice',p['id'],True)
        self.assertEqual(self.bank.snapshot()['cards'][0]['status'],'active')
        self.approve(p)
        self.assertEqual(self.bank.snapshot()['cards'][0]['status'],'lost')
        p=self.chat('解挂储蓄卡')['plan']
        self.approve(p)
        self.assertEqual(self.bank.snapshot()['cards'][0]['status'],'active')
        p=self.chat('将储蓄卡限额设为1000元')['plan']
        self.approve(p)
        self.assertEqual(self.bank.snapshot()['cards'][0]['spending_limit'],100000)

    def test_virtual_card_creation_yellow(self):
        p=self.chat('申请虚拟卡')['plan']
        self.assertEqual(p['level'],'yellow')
        self.approve(p)
        self.assertEqual(len(self.bank.snapshot()['cards']),2)

    def test_bank_card_application_label_and_confirmation(self):
        self.assertEqual(rule_tool('申请银行卡'), ('card_apply', {}))
        p=self.chat('申请银行卡')['plan']
        self.assertEqual(p['kind'], 'card_apply')
        self.assertEqual(p['level'], 'yellow')
        self.assertEqual(p['status'], 'pending')
        self.assertEqual(len(self.bank.snapshot()['cards']), 1)
        result=self.approve(p)
        self.assertIn('模拟银行卡已创建', result['message'])
        self.assertIn('不生成可支付的真实卡号', result['message'])
        self.assertEqual(len(self.bank.snapshot()['cards']), 2)

    def test_schedule_executes_only_at_due_and_once(self):
        p=self.chat('明天9点给张三转账100元')['plan']
        self.assertEqual(p['level'],'red')
        before=self.bank.account()['balance']
        result=self.approve(p)
        jid=result['plan']['result']['job_id']
        self.bank.tick()
        self.assertEqual(before,self.bank.account()['balance'])
        # Anchor to the scheduled deadline, not wall time (which can exceed
        # the 24-hour authorization window when this test runs after 23:00).
        due=datetime.fromisoformat(p['due'])+timedelta(seconds=1)
        with patch('bank_v2.now',return_value=due),patch('banking.now',return_value=due):
            self.bank.tick()
            self.bank.tick()
        self.assertEqual(before-10000,self.bank.account()['balance'])
        self.assertEqual(self.bank.db.execute('SELECT status FROM jobs WHERE id=?',(jid,)).fetchone()[0],'completed')

    def test_cancel_schedule_and_owner_check(self):
        p=self.chat('明天9点给张三转账100元')['plan']
        jid=self.approve(p)['plan']['result']['job_id']
        with self.assertRaises(BankError):
            self.bank.cancel_job('bob',jid)
        self.bank.cancel_job('alice',jid)
        self.assertEqual(self.bank.snapshot('alice')['jobs'][0]['status'],'cancelled')

    def test_schedule_lock_and_stale_mandate_block_execution(self):
        p=self.chat('明天9点给张三转账100元')['plan']
        self.approve(p)
        before=self.bank.account()['balance']
        future=now()+timedelta(days=4)
        with patch('bank_v2.now',return_value=future):
            self.bank.tick()
        self.assertEqual(self.bank.snapshot('alice')['jobs'][0]['status'],'expired')
        self.assertEqual(self.bank.account()['balance'],before)

    def test_redeem_settlement_and_cancel_restore(self):
        self.bank.assess(risk_answers(1))
        self.approve(self.chat('申购安心现金100元')['plan'])
        balance=self.bank.account()['balance']
        p=self.chat('赎回安心现金50元')['plan']
        result=self.approve(p)
        self.assertEqual(self.bank.account()['balance'],balance)
        self.assertEqual(self.bank.snapshot()['holdings'][0]['amount'],5000)
        self.bank.cancel_job('alice',result['plan']['result']['job_id'])
        self.assertEqual(self.bank.snapshot()['holdings'][0]['amount'],10000)
        p=self.chat('赎回安心现金100元')['plan']
        self.approve(p)
        future=now()+timedelta(days=2)
        with patch('bank_v2.now',return_value=future),patch('banking.now',return_value=future):
            self.bank.tick()
            self.bank.tick()
        self.assertEqual(self.bank.account()['balance'],balance+10000)
        self.assertEqual(self.bank.snapshot()['holdings'][0]['amount'],0)

    def test_locked_term_product_cannot_redeem_early(self):
        self.bank.assess(risk_answers(3))
        self.approve(self.chat('申购稳享30天1000元')['plan'])
        result=self.chat('赎回稳享30天1000元')
        self.assertNotIn('plan',result)
        self.assertIn('持有期',result['message'])

    def test_aa_split_exact_integer_total_no_balance_credit(self):
        before=self.bank.account()['balance']
        p=self.chat('张三、李明、王芳AA收款100元')['plan']
        result=self.approve(p)
        shares=result['plan']['result']['shares']
        self.assertEqual([s['amount'] for s in shares],[3334,3333,3333])
        self.assertEqual(sum(s['amount'] for s in shares),10000)
        self.assertEqual(before,self.bank.account()['balance'])

    def test_dynamic_chain_stops_before_each_write(self):
        before=self.bank.account()['balance']
        result=self.chat('先查余额，然后给张三转账600元，然后给李明转账500元，然后分析本月账单')
        self.assertEqual(result['plan']['level'],'yellow')
        self.assertEqual(before,self.bank.account()['balance'])
        result=self.approve(result['plan'])
        self.assertEqual(result['plan']['name'],'李明')
        self.assertEqual(result['plan']['level'],'red')
        result=self.approve(result['plan'])
        self.assertIn('report',result)
        self.assertEqual(before-110000,self.bank.account()['balance'])
        self.assertEqual(self.bank.snapshot('alice')['workflows'][0]['status'],'completed')

    def test_pause_revokes_consent_and_resume_reuses_completed_nodes(self):
        result=self.chat('给张三转账100元，然后给李明转账200元')
        result=self.approve(result['plan'])
        old=result['plan']['id']
        wid=result['workflow_id']
        self.agent.control('alice',wid,'pause')
        before=self.bank.account()['balance']
        self.agent.confirm('alice',old,True)
        self.assertEqual(before,self.bank.account()['balance'])
        resumed=self.agent.control('alice',wid,'resume')
        self.assertNotEqual(old,resumed['plan']['id'])
        self.assertEqual(resumed['plan']['name'],'李明')
        self.approve(resumed['plan'])
        self.assertEqual(self.bank.daily(),30000)

    def test_workflow_cross_session_control_rejected(self):
        wid=self.chat('给张三转账100元')['workflow_id']
        with self.assertRaises(BankError):
            self.agent.control('bob',wid,'resume')

    def test_cancel_chain_preserves_posted_step(self):
        r=self.chat('给张三转账100元，然后给李明转账200元')
        r=self.approve(r['plan'])
        self.agent.cancel('alice',r['plan']['id'])
        self.assertEqual(self.bank.daily(),10000)
        self.assertEqual(self.bank.snapshot('alice')['workflows'][0]['status'],'cancelled')

    def test_report_date_range_and_empty_data(self):
        year=now().year
        r=self.bank.report(f'{year}-01-01',f'{year}-12-31')['report']
        self.assertEqual(r['expense'],418710)
        self.assertEqual(len(r['monthly']),1)
        self.assertEqual(self.bank.report('2000-01-01','2000-12-31')['report']['expense'],0)
        with self.assertRaises(BankError):
            self.bank.report('2026-02-30','2026-03-01')

    def test_formula_worker_rejects_code_and_unbounded_math(self):
        self.assertEqual(calculate('(1000-200)/4'),'200')
        self.assertEqual(calculate('0.1+0.2'),'0.3')
        for expression in ['__import__("os")','2**1000000','[x for x in range(10)]','1/0','9'*257,'open("x")']:
            with self.assertRaises(BankError,msg=expression):
                calculate(expression)

    def test_invalid_dag_and_unauthorized_model_fields(self):
        node={'id':'a','tool':'transfer','args':{'target':'c1','amount':100},'depends_on':[]}
        invalid=[[],[{**node,'level':'green'}],[{**node,'depends_on':['a']}],[{**node,'tool':'shell'}],[{**node,'args':{'target':'c1','amount':True}}],[node,{**node,'id':'b'}]]
        for nodes in invalid:
            with self.assertRaises(BankError):
                validate_nodes(nodes)

    def test_read_branch_dag_is_supported(self):
        nodes=[{'id':'a','tool':'balance','args':{},'depends_on':[]},{'id':'b','tool':'cards','args':{},'depends_on':[]},{'id':'c','tool':'transfer','args':{'target':'c1','amount':100},'depends_on':['a','b']}]
        validate_nodes(nodes)
        self.agent.planner.plan=lambda *args:(nodes,'test')
        r=self.chat('先查两项再转账')
        wf=self.bank.snapshot('alice')['workflows'][0]
        self.assertEqual([n['status'] for n in wf['nodes']],['done','done','waiting'])
        self.assertEqual(r['plan']['amount'],100)

    def test_job_persistence_and_migration(self):
        with tempfile.TemporaryDirectory(prefix='bank-v2-') as folder:
            path=str(Path(folder)/'bank.db')
            bank=ServiceBank(path)
            with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
                agent=Agent(bank)
            result=agent.chat('alice','明天9点给张三转账100元')
            p=result['plan']
            code=bank.challenge('alice',p['id'])['demo_code']
            agent.confirm('alice',p['id'],True,code)
            bank.db.close()
            reopened=ServiceBank(path)
            self.assertEqual(len(reopened.snapshot('alice')['jobs']),1)
            self.assertEqual(reopened.snapshot('alice')['jobs'][0]['status'],'scheduled')
            self.assertTrue(reopened.audit_log()['valid'])
            reopened.db.close()


class ModelAdapterTests(unittest.TestCase):
    def adapter(self,provider='cloud'):
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':provider,'BANK_MODEL_URL':'https://example.invalid/chat/completions','BANK_MODEL_NAME':'test-model','BANK_MODEL_KEY':'test-secret'}):
            return Planner()

    def response(self,content,finish='stop'):
        response=MagicMock()
        response.__enter__.return_value=response
        response.read.return_value=json.dumps({'choices':[{'finish_reason':finish,'message':{'content':json.dumps(content)}}]}).encode()
        return response

    def test_valid_cloud_proposal_and_no_secret_in_status(self):
        p=self.adapter()
        nodes=[{'id':'a','tool':'transfer','args':{'target':'c1','amount':100},'depends_on':[]}]
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=self.response({'nodes':nodes})
            result,source=p.plan('给张三转账1元')
            self.assertEqual(source,'model')
            self.assertEqual(result,nodes)
            request=opener.return_value.open.call_args.args[0]
            self.assertEqual(json.loads(request.data)['response_format'],{'type':'json_object'})
        self.assertNotIn('test-secret',json.dumps(p.status()))

    def test_bad_model_output_is_rejected_not_executed(self):
        p=self.adapter()
        for output in [{'nodes':[],'executed':True},{'nodes':[{'id':'a','tool':'shell','args':{},'depends_on':[]}]},{'nodes':[{'id':'a','tool':'transfer','args':{'target':'c1','amount':100,'confirmed':True},'depends_on':[]}]}]:
            with patch('planner.build_opener') as opener:
                opener.return_value.open.return_value=self.response(output)
                with self.assertRaises(BankError):
                    p.plan('anything')

    def test_truncation_network_failure_and_explicit_rule_fallback(self):
        p=self.adapter()
        with patch('planner.build_opener') as opener:
            opener.return_value.open.side_effect=TimeoutError()
            with self.assertRaises(BankError):
                p.plan('转账')
            nodes,source=p.plan('给张三转账100元',True)
            self.assertEqual(source,'rules')
            self.assertEqual(len(nodes),1)
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=self.response({'nodes':[]},'length')
            with self.assertRaises(BankError):
                p.plan('转账')

    def test_plain_http_cloud_and_remote_ollama_rejected(self):
        p=self.adapter()
        p.endpoint='http://example.invalid/chat/completions'
        with self.assertRaises(BankError):
            p.plan('hi')
        p.provider='ollama'
        with self.assertRaises(BankError):
            p.plan('hi')

    def test_ollama_structured_output_adapter(self):
        p=self.adapter('ollama')
        p.endpoint='http://127.0.0.1:11434/api/chat'
        nodes=[{'id':'a','tool':'balance','args':{},'depends_on':[]}]
        response=MagicMock()
        response.__enter__.return_value=response
        response.read.return_value=json.dumps({'message':{'content':json.dumps({'nodes':nodes})}}).encode()
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=response
            self.assertEqual(p.plan('查余额')[0],nodes)
            request=opener.return_value.open.call_args.args[0]
            self.assertEqual(json.loads(request.data)['format']['type'],'object')


if __name__=='__main__':
    unittest.main()

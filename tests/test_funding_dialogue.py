import copy
import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from banking import BankError,now,dumps
from bank_p1 import ProductBank,ProductAgent
from funding_dialogue import evaluate,result,propose,read,fingerprint,interested
from planner import validate_nodes
from model_privacy import save,scope,inputs


def node(tool='funding_options',args=None):return {'id':'n1','tool':tool,'args':args or {},'depends_on':[]}
def dialogue(message='已核对实际资金与持仓，可先比较下方路径；预计到账不保证及时付款。'):return {'dialogue':{'kind':'explain','message':message}}


class FundingDialogueTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)
        self.b.db.execute('UPDATE account SET balance=100000')
        self.b.db.execute('INSERT OR REPLACE INTO holdings VALUES(?,?)',('p1',1000000))
        self.b.db.execute('INSERT OR REPLACE INTO position_unlock VALUES(?,?)',('p1',(now()-timedelta(days=1)).isoformat()))
        self.goal={'need_fen':800000,'reserve_fen':500000,'by_date':(now()+timedelta(days=10)).date().isoformat()}

    def full(self):return evaluate(self.b,'s',self.goal)
    def choose(self,d=None):
        d=d or self.full()
        return propose(self.a,'s',{'revision':d['revision'],'option_id':d['options'][0]['id'],'confirmed':True})
    def cloud(self):self.a.planner.provider='cloud'

    def test_goal_queries_real_facts_prices_shortfall_and_never_trades(self):
        data=self.full();self.assertEqual(data['gap_fen'],1200000)
        self.assertEqual(data['options'],[]) # one holding cannot cover full shortfall
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        self.assertEqual(self.b.account()['balance'],100000)

    def test_does_not_guess_reserve_and_asks_one_question(self):
        data=evaluate(self.b,'s',{'need_fen':800000});self.assertEqual(data['missing'],['by_date','reserve_fen'])
        self.assertIn('哪一天',result(data)['message'])
        data=evaluate(self.b,'s',{'by_date':self.goal['by_date']});self.assertEqual(data['missing'],['reserve_fen'])
        self.assertEqual(data['options'],[])

    def test_cash_sufficient_has_no_redemption_choices(self):
        self.b.db.execute('UPDATE account SET balance=2000000')
        data=self.full();self.assertEqual(data['gap_fen'],0);self.assertEqual(data['options'],[])
        self.assertIn('无需',result(data)['message'])

    def test_existing_same_amount_calendar_expense_requires_choice_and_no_double_count(self):
        from fund_calendar import save_plan
        self.b.db.execute('UPDATE account SET balance=500000')
        save_plan(self.b,'s',{'name':'房租','direction':'expense','amount_fen':800000,'due':self.goal['by_date'],'confirmed':True})
        d=self.full();self.assertIn('already_planned',d['missing']);self.assertEqual(d['options'],[])
        d=evaluate(self.b,'s',{'already_planned':True});self.assertEqual(d['gap_fen'],800000)
        d=evaluate(self.b,'s',{'already_planned':False});self.assertEqual(d['gap_fen'],1600000)

    def test_model_cannot_guess_duplicate_choice_before_user_verifies(self):
        from fund_calendar import save_plan
        self.cloud();self.b.db.execute('UPDATE account SET balance=500000')
        save_plan(self.b,'s',{'name':'房租','direction':'expense','amount_fen':800000,'due':self.goal['by_date'],'confirmed':True})
        with patch.object(self.a.planner,'model_plan',side_effect=[{'observe':[node(args={**self.goal,'already_planned':False})]},dialogue()]):r=self.a.chat('s','房租资金怎么安排')
        self.assertIn('already_planned',r['funding_advice']['missing']);self.assertFalse(r['funding_advice']['options'])
        with patch.object(self.a.planner,'model_plan',side_effect=[{'observe':[node(args={'already_planned':True})]},dialogue()]):r=self.a.chat('s','是同一笔')
        self.assertEqual(r['funding_advice']['gap_fen'],800000)

    def test_model_observe_explain_and_followup_keep_goal(self):
        self.cloud();self.b.db.execute('UPDATE account SET balance=500000')
        with patch.object(self.a.planner,'model_plan',side_effect=[{'observe':[node(args=self.goal)]},dialogue()]) as model:
            r=self.a.chat('s','月底交房租，还得留生活费，帮我安排一下')
        self.assertEqual(model.call_count,2);self.assertEqual(r['execution_trace']['planner_source'],'model-tool-results')
        obs=model.call_args.kwargs['observations'][0];self.assertEqual(obs['facts']['gap_fen'],800000)
        self.assertEqual(r['funding_advice']['options'][0]['amount_fen'],800000)
        with patch.object(self.a.planner,'model_plan',side_effect=[{'observe':[node(args={'advance_days':3,'protect_term':True})]},dialogue()]):
            r=self.a.chat('s','如果提前三天呢，长期的先别动')
        self.assertEqual(r['funding_advice']['goal']['need_fen'],800000)
        self.assertEqual(r['funding_advice']['goal']['reserve_fen'],500000)
        self.assertTrue(r['funding_advice']['goal']['protect_term'])
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0)

    def test_selecting_path_creates_pending_red_proposal_not_settlement(self):
        self.b.db.execute('UPDATE account SET balance=500000');data=self.full();r=self.choose(data)
        self.assertEqual(r['plan']['kind'],'redeem');self.assertEqual(r['plan']['level'],'red');self.assertEqual(r['plan']['amount'],800000)
        self.assertEqual(r['plan']['status'],'pending');self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0)
        self.assertEqual(self.b.db.execute('SELECT amount FROM holdings WHERE product=\'p1\'').fetchone()[0],1000000)
        repeat=self.choose(data);self.assertEqual(repeat['plan']['id'],r['plan']['id'])
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],1)

    def test_natural_selection_must_match_original_server_quote(self):
        self.cloud();self.b.db.execute('UPDATE account SET balance=500000');self.full()
        with patch.object(self.a.planner,'model_plan',return_value=[node('redeem',{'target':'p1','amount':800000})]):
            r=self.a.chat('s','选第一个，赎回缺的部分')
        self.assertEqual(r['plan']['amount'],800000)

    def test_single_choice_accepts_explicit_generate_but_not_plain_acknowledgement(self):
        from funding_dialogue import selection
        self.cloud();self.b.db.execute('UPDATE account SET balance=500000');self.full()
        self.assertFalse(selection('好的',read(self.b,'s')))
        with patch.object(self.a.planner,'model_plan',return_value=[node('redeem',{'target':'p1','amount':800000})]):r=self.a.chat('s','生成确认卡')
        self.assertEqual(r['plan']['status'],'pending')

    def test_model_cannot_create_redemption_from_analysis_or_invent_amount(self):
        self.cloud();self.b.db.execute('UPDATE account SET balance=500000');self.full()
        for text,amount in [('哪笔赎回来得及',800000),('选第一个，赎回缺的部分',799999)]:
            with patch.object(self.a.planner,'model_plan',return_value=[node('redeem',{'target':'p1','amount':amount})]),self.assertRaises(BankError):self.a.chat('s',text)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_cross_session_old_revision_and_unconfirmed_rejected(self):
        self.b.db.execute('UPDATE account SET balance=500000');data=self.full()
        body={'revision':data['revision'],'option_id':'F1','confirmed':True}
        with self.assertRaises(BankError):propose(self.a,'other',body)
        with self.assertRaises(BankError):propose(self.a,'s',{**body,'confirmed':False})
        evaluate(self.b,'s',{'reserve_fen':400000})
        with self.assertRaises(BankError):propose(self.a,'s',body)

    def test_changed_balance_refreshes_quote_instead_of_creating(self):
        self.b.db.execute('UPDATE account SET balance=500000');data=self.full()
        self.b.db.execute('UPDATE account SET balance=600000')
        r=self.choose(data);self.assertNotIn('plan',r);self.assertEqual(r['funding_advice']['gap_fen'],700000)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_snapshot_excludes_otp_failures_but_includes_funding_changes(self):
        old=fingerprint(self.b,'s');self.b.db.execute('UPDATE account SET failures=1')
        self.assertEqual(fingerprint(self.b,'s'),old)
        self.b.db.execute('UPDATE account SET balance=balance+1');self.assertNotEqual(fingerprint(self.b,'s'),old)

    def test_confirmation_rechecks_snapshot_and_cannot_be_bypassed_by_chat_reset(self):
        self.b.db.execute('UPDATE account SET balance=500000');r=self.choose();pid=r['plan']['id']
        self.b.clear_conversation('s');self.b.db.execute('UPDATE account SET balance=balance+1')
        code=self.b.challenge('s',pid)['demo_code']
        with self.assertRaisesRegex(BankError,'已变化'):self.a.confirm('s',pid,True,code)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0)

    def test_strong_verification_then_tracking_does_not_repeat_redemption(self):
        self.b.db.execute('UPDATE account SET balance=500000');data=self.full();r=self.choose(data);pid=r['plan']['id']
        self.a.confirm('s',pid,True);self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0)
        code=self.b.challenge('s',pid)['demo_code'];r=self.a.confirm('s',pid,True,code)
        self.assertEqual(r['plan']['status'],'executed');before=self.b.account()['balance']
        tracked=self.choose(data);self.assertIn('redemption_tracking',tracked)
        self.assertEqual(tracked['redemption_tracking']['total'],1);self.assertEqual(self.b.account()['balance'],before)
        fresh=evaluate(self.b,'s',{});self.assertEqual(fresh['options'],[]);self.assertEqual(fresh['proposal_status'],'executed')

    def test_long_term_and_same_day_arrival_are_not_eligible(self):
        self.b.db.execute('UPDATE account SET balance=500000')
        self.b.db.execute('INSERT OR REPLACE INTO holdings VALUES(?,?)',('p2',2000000))
        self.b.db.execute('INSERT OR REPLACE INTO position_unlock VALUES(?,?)',('p2',(now()-timedelta(days=1)).isoformat()))
        data=evaluate(self.b,'s',{**self.goal,'protect_term':True});self.assertEqual([o['product'] for o in data['options']],['p1'])
        tomorrow=(now()+timedelta(days=1)).date().isoformat()
        data=evaluate(self.b,'s',{'by_date':tomorrow});self.assertEqual(data['options'],[])

    def test_existing_workflow_is_reopened_without_replacement(self):
        self.b.db.execute('UPDATE account SET balance=500000');data=self.full()
        old=self.a.chat('s','规则：申购安心现金100元')
        # The current assessment may reject investment; use an explicit card task.
        if not old.get('plan'):old=self.a.chat('s','规则：申请银行卡')
        r=self.choose(data)
        self.assertEqual(r['workflow_id'],old['workflow_id']);self.assertTrue(r.get('workflow_focus'))
        self.assertFalse(read(self.b,'s').get('proposal'))

    def test_summary_mode_omits_candidates_and_preserves_bounded_goal_facts(self):
        self.b.db.execute('UPDATE account SET balance=500000');d=self.full();save(self.b,'s',{'mode':'summary','confirmed':True})
        with scope(self.b,'s'):
            _,history,obs=inputs('安排房租',['old raw dialogue'],[{'tool':'funding_options','facts':d}])
        self.assertEqual(history,[]);self.assertNotIn('candidates',obs[0]['facts']);self.assertEqual(obs[0]['facts']['gap_fen'],800000)

    def test_model_literal_money_is_replaced_with_tool_amounts(self):
        self.cloud();self.b.db.execute('UPDATE account SET balance=500000')
        with patch.object(self.a.planner,'model_plan',side_effect=[{'observe':[node(args=self.goal)]},dialogue('可以赎回999999元，足够用了。')]):r=self.a.chat('s','房租资金怎么安排')
        self.assertNotIn('999999',r['message']);self.assertIn('8,000.00',r['message'])

    def test_model_option_codes_are_rendered_as_readable_choices(self):
        self.cloud();self.b.db.execute('UPDATE account SET balance=500000')
        with patch.object(self.a.planner,'model_plan',side_effect=[{'observe':[node(args=self.goal)]},dialogue('请选择F1或F2，先核对再继续。')]):r=self.a.chat('s','房租资金怎么安排')
        self.assertIn('方案1或方案2',r['message']);self.assertNotIn('F1',r['message'])

    def test_model_forbidden_tools_repetition_and_failure_create_nothing(self):
        self.cloud()
        for outputs in [[[node('transfer',{'target':'c1','amount':10000})]],[{'observe':[node(args=self.goal)]},{'observe':[node(args=self.goal)]},{'observe':[node(args=self.goal)]}]]:
            with patch.object(self.a.planner,'model_plan',side_effect=outputs),self.assertRaises(BankError):self.a.chat('s','帮我安排房租资金')
        with patch.object(self.a.planner,'model_plan',side_effect=BankError('模拟模型失败')),self.assertRaises(BankError):self.a.chat('s','帮我安排房租资金')
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_duplicate_query_recovers_without_applying_advance_twice(self):
        self.cloud();self.full();original=read(self.b,'s')['goal']['by_date']
        q={'observe':[node(args={'advance_days':3})]}
        with patch.object(self.a.planner,'model_plan',side_effect=[q,q,dialogue()]):r=self.a.chat('s','如果提前三天用呢')
        self.assertEqual(r['funding_advice']['goal']['by_date'],(now()+timedelta(days=7)).date().isoformat())
        self.assertEqual(len(r['execution_trace']['steps']),1)

    def test_new_topic_and_clear_chat_do_not_inherit_planning(self):
        self.full();self.assertFalse(interested('解释本月消费增加的原因',read(self.b,'s')))
        self.assertFalse(interested('我要理财',read(self.b,'s')))
        self.b.clear_conversation('s');self.assertIsNone(read(self.b,'s'))

    def test_invalid_patch_rejected_before_any_write(self):
        for args in [{'reserve_fen':True},{'protect_term':'yes'},{'exclude_products':['p1','p1']},{'advance_days':3,'by_date':self.goal['by_date']},{'level':'green'}]:
            with self.assertRaises(BankError):validate_nodes([node(args=args)])
        self.assertIsNone(read(self.b,'s'))


if __name__=='__main__':unittest.main()

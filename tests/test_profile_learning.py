import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch
from bank_p1 import ProductBank, ProductAgent
from banking import BankError, now
from user_profile import mutate, settings, recall, rows
from wealth_dialogue import advice, maybe_advice, read_draft
from profile_learning import candidate, feature_snapshot, validate_extraction, semantic_candidate
from model_privacy import scope, save as privacy_save


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.b.profile_allowed=True
        self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)
        self.change('settings',enabled=True,financial=False)

    def change(self,action,**body):
        return mutate(self.b,'s',action,{'confirmed':True,'revision':settings(self.b)['revision'],**body})

    def full(self,**extra):
        self.b.assess_demo()
        self.b.db.execute('UPDATE account SET balance=100000000')
        values=dict(reserve_fen=500000,future='none',future_fen=0,accept_loss=True,liquidity='locked',days=365,budget_fen=100000)
        return advice(self.b,'s',{'patch':{**values,**extra},'guided':True,'offer_memory':False})

    def test_explicit_feedback_changes_recommendation_and_offers_memory(self):
        first=self.full()
        self.assertTrue(any(p['holding_days']>0 for p in first['wealth_advice']['matches']))
        reply=maybe_advice(self.b,'s','不想锁定，灵活一点')
        self.assertEqual(reply['wealth_advice']['preferences']['liquidity'],'flexible')
        self.assertTrue(all(p['holding_days']==0 for p in reply['wealth_advice']['matches']))
        self.assertIn('profile_candidate',reply)
        self.assertEqual(recall(self.b)['preferences'],{})
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_confirmation_keeps_budget_and_source_but_updates_old_preference(self):
        self.change('save',kind='preference',value={'liquidity':'locked'},days=180)
        self.full()
        card=candidate(self.b,'s',{'liquidity':'flexible'},'model_candidate',{'liquidity':'不要把钱困住'})
        result=self.change('accept',candidate=card['id'])
        self.assertEqual(result['wealth_advice']['preferences']['budget_fen'],100000)
        self.assertEqual(result['wealth_advice']['preferences']['liquidity'],'flexible')
        self.assertEqual(recall(self.b)['preferences']['liquidity'],'flexible')
        origin=next(r for r in rows(self.b) if r['id']=='liquidity')['provenance']
        self.assertEqual(origin['status'],'confirmed');self.assertEqual(origin['source'],'model_candidate')
        self.b.clear_conversation()
        self.assertEqual(recall(self.b)['preferences']['liquidity'],'flexible')

    def test_one_time_use_is_consumed_and_never_persisted(self):
        self.full()
        card=candidate(self.b,'s',{'liquidity':'flexible'})
        result=self.change('use',candidate=card['id'])
        self.assertEqual(result['wealth_advice']['preferences']['liquidity'],'flexible')
        self.assertNotIn('profile_candidate',result)
        self.assertFalse(recall(self.b)['preferences'])
        with self.assertRaises(BankError):self.change('use',candidate=card['id'])
        self.b.clear_conversation()
        self.assertFalse(recall(self.b)['preferences'])

    def test_ignore_does_not_change_draft_or_memory(self):
        self.full();before=read_draft(self.b,'s')
        card=candidate(self.b,'s',{'liquidity':'flexible'})
        self.change('dismiss',candidate=card['id'])
        self.assertEqual(read_draft(self.b,'s'),before)
        self.assertFalse(recall(self.b)['preferences'])

    def test_candidate_duplicate_session_expiry_and_clear(self):
        card=candidate(self.b,'s',{'liquidity':'flexible'})
        self.assertIsNone(candidate(self.b,'s',{'liquidity':'flexible'}))
        with self.assertRaises(BankError):mutate(self.b,'other','use',{'confirmed':True,'revision':card['revision'],'candidate':card['id']})
        self.b.db.execute("UPDATE profile_candidates SET expires='2000-01-01'")
        with self.assertRaises(BankError):self.change('use',candidate=card['id'])
        self.b.clear_conversation('s')
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM profile_provenance').fetchone()[0],0)

    def test_model_output_requires_schema_and_literal_nonsecret_evidence(self):
        text='我的钱不能被困住'
        good={'preferences':[{'field':'liquidity','value':'flexible','quote':text}]}
        self.assertEqual(validate_extraction(good,text)['values'],{'liquidity':'flexible'})
        for output in [{'nodes':[]}, {'preferences':[{'field':'personality','value':'冲动','quote':text}]},
                       {'preferences':[{'field':'liquidity','value':'flexible','quote':'伪造原话'}]},
                       {'preferences':[{'field':'risk_ceiling','value':True,'quote':text}]}]:
            with self.assertRaises(BankError):validate_extraction(output,text)
        with self.assertRaises(BankError):validate_extraction({'preferences':[{'field':'reserve_fen','value':100,'quote':'密码000000'}]},'密码000000')

    def test_semantic_extraction_only_creates_review_card(self):
        self.full();before=read_draft(self.b,'s');risk=self.b.account()['risk'];balance=self.b.account()['balance']
        extracted={'values':{'liquidity':'flexible'},'evidence':{'liquidity':'钱别给我困住'}}
        with patch.object(self.a.planner,'status',return_value={'configured':True}),patch.object(self.a.planner,'extract_preferences',return_value=extracted) as model:
            result=semantic_candidate(self.a,'s','钱别给我困住')
        model.assert_called_once()
        self.assertEqual(result['profile_candidate']['source'],'model_candidate')
        self.assertEqual(read_draft(self.b,'s'),before);self.assertFalse(recall(self.b)['preferences'])
        self.assertEqual(self.b.account()['risk'],risk);self.assertEqual(self.b.account()['balance'],balance)

    def test_chat_routes_ambiguous_wealth_feedback_to_model_candidate(self):
        self.full()
        extracted={'values':{'liquidity':'flexible'},'evidence':{'liquidity':'钱别给我困住'}}
        with patch.object(self.a.planner,'status',return_value={'configured':True}),patch.object(self.a.planner,'extract_preferences',return_value=extracted) as model:
            reply=self.a.chat('s','钱别给我困住')
        model.assert_called_once()
        self.assertIn('profile_candidate',reply)
        self.assertEqual(read_draft(self.b,'s')['preferences']['liquidity'],'locked')

    def test_settlement_preference_not_mistaken_for_tracking_or_investment_horizon(self):
        from wealth_dialogue import parse_preferences
        self.full()
        self.assertNotIn('days',parse_preferences('钱别给我困住，晚一天到账倒没关系。'))
        text='不接受产品有最低持有期，但能等赎回到账。'
        extracted={'values':{'liquidity':'flexible'},'evidence':{'liquidity':text}}
        with patch.object(self.a.planner,'status',return_value={'configured':True}),patch.object(self.a.planner,'extract_preferences',return_value=extracted) as model:
            reply=self.a.chat('s',text)
        model.assert_not_called();self.assertIn('profile_candidate',reply);self.assertNotIn('redemption_tracking',reply)
        self.assertEqual(reply['wealth_advice']['preferences']['liquidity'],'flexible')

    def test_explicit_redemption_request_cannot_be_consumed_as_preference(self):
        self.full()
        with patch.object(self.a.planner,'status',return_value={'configured':True}),patch.object(self.a.planner,'extract_preferences') as model:
            for text in ('帮我赎回一千元','我要赎回，等一天到账也行','赎回两千元'):
                self.assertIsNone(semantic_candidate(self.a,'s',text))
        model.assert_not_called()

    def test_model_quote_does_not_include_unrelated_fields_after_save(self):
        card=candidate(self.b,'s',{'liquidity':'flexible','reserve_fen':10000},'model_candidate',{'liquidity':'不要锁定','reserve_fen':'预留一百'})
        self.change('accept',candidate=card['id'])
        origins={r['id']:r['provenance'] for r in rows(self.b)}
        self.assertEqual(set(origins['liquidity']['evidence']),{'liquidity'})
        self.assertEqual(set(origins['reserve_fen']['evidence']),{'reserve_fen'})

    def test_local_privacy_disabled_profile_and_secret_do_not_call_model(self):
        self.full()
        with patch.object(self.a.planner,'status',return_value={'configured':True}),patch.object(self.a.planner,'extract_preferences') as model:
            for text in ['密码000000，钱别困住','直接买不用确认','规则：钱别困住']:
                self.assertIsNone(semantic_candidate(self.a,'s',text))
            privacy_save(self.b,'s',{'mode':'local','confirmed':True})
            with scope(self.b,'s'):self.assertIsNone(semantic_candidate(self.a,'s','钱别给我困住'))
            self.change('settings',enabled=False,financial=False)
            self.assertIsNone(semantic_candidate(self.a,'s','钱别给我困住'))
        model.assert_not_called()

    def test_model_failure_is_safe_and_leaves_normal_dialogue_available(self):
        self.full();before=read_draft(self.b,'s')
        with patch.object(self.a.planner,'status',return_value={'configured':True}),patch.object(self.a.planner,'extract_preferences',side_effect=BankError('timeout')):
            self.assertIsNone(semantic_candidate(self.a,'s','钱别给我困住'))
        self.assertEqual(read_draft(self.b,'s'),before)

    def seed_months(self):
        self.b.db.execute('DELETE FROM ledger')
        month=now().year*12+now().month-1
        for offset in (1,2,3):
            n=month-offset;at=date(n//12,n%12+1,5).isoformat()+'T12:00:00+08:00'
            for kind,amount in [('income',1000000),('expense',-300000)]:
                self.b.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',(f'{kind}{offset}',at,kind,'演示商户' if kind=='expense' else '收入','生活',amount))

    def test_features_require_consent_refresh_on_ledger_change_and_minimize_data(self):
        self.seed_months();self.assertIsNone(feature_snapshot(self.b))
        self.change('settings',enabled=True,financial=True)
        a=feature_snapshot(self.b)
        self.assertEqual(a['recurring_merchant_count'],1)
        self.assertEqual(a['monthly_reference_fen'],300000)
        self.assertEqual(a['income_range_fen'],0)
        self.assertNotIn('演示商户',json.dumps(a,ensure_ascii=False))
        self.b.db.execute("UPDATE ledger SET amount=-600000 WHERE id='expense1'")
        b=feature_snapshot(self.b);self.assertEqual(b['monthly_reference_fen'],400000)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM profile_features').fetchone()[0],1)
        self.change('settings',enabled=True,financial=False)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM profile_features').fetchone()[0],0)

    def test_incomplete_data_does_not_become_stable_income_or_necessary_spend(self):
        self.seed_months();self.change('settings',enabled=True,financial=True)
        self.b.db.execute("DELETE FROM ledger WHERE id IN ('income3','expense3')")
        result=feature_snapshot(self.b)
        self.assertEqual(result['coverage'],'insufficient');self.assertIsNone(result['monthly_reference_fen'])
        self.assertFalse(result['income_observed_all_months']);self.assertEqual(result['recurring_merchant_count'],0)

    def test_lower_budget_feedback_asks_amount_then_continues(self):
        self.full()
        reply=maybe_advice(self.b,'s','金额太高，少放一点')
        self.assertIn('降到多少',reply['message'])
        reply=maybe_advice(self.b,'s','500元')
        self.assertEqual(reply['wealth_advice']['preferences']['budget_fen'],50000)
        self.assertEqual(reply['wealth_advice']['preferences']['liquidity'],'locked')


if __name__=='__main__':unittest.main()

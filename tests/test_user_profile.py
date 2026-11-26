import json
from pathlib import Path
import tempfile
import unittest
from datetime import timedelta
from unittest.mock import patch
from banking import BankError,now
from bank_p1 import ProductBank,ProductAgent
from user_profile import view,settings,mutate,recall,entry
from wealth_dialogue import advice,propose


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.b.profile_allowed=True;self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)

    def change(self,action,**body):
        return mutate(self.b,'owner',action,{'revision':settings(self.b)['revision'],'confirmed':True,**body})

    def enable(self):return self.change('settings',enabled=True,financial=False)
    def save(self,**values):return self.change('save',kind='preference',value=values,days=180)

    def test_disabled_account_cannot_persist_or_read_another_identity(self):
        self.enable();self.save(liquidity='flexible');self.b.profile_allowed=False
        self.assertEqual(view(self.b)['user_profile']['items'],[]);self.assertEqual(recall(self.b)['preferences'],{})
        with self.assertRaises(BankError):self.enable()

    def test_optin_confirmation_revision_and_strict_fields(self):
        with self.assertRaises(BankError):self.save(liquidity='flexible')
        for body in [{'enabled':True,'financial':False,'confirmed':False,'revision':0},{'enabled':True,'financial':False,'confirmed':True,'revision':0,'user_id':'other'}]:
            with self.assertRaises(BankError):mutate(self.b,'owner','settings',body)
        self.enable()
        with self.assertRaises(BankError):mutate(self.b,'owner','settings',{'enabled':True,'financial':False,'confirmed':True,'revision':0})

    def test_candidate_is_not_memory_and_is_session_bound(self):
        self.enable();c=entry(self.b,'owner','记住以后理财优先流动性，不要锁定')['profile_candidate']
        self.assertFalse(recall(self.b)['preferences'])
        with self.assertRaises(BankError):mutate(self.b,'other','accept',{'candidate':c['id'],'revision':c['revision'],'confirmed':True})
        self.change('accept',candidate=c['id']);self.assertEqual(recall(self.b)['preferences']['liquidity'],'flexible')
        with self.assertRaises(BankError):self.change('accept',candidate=c['id'])

    def test_expired_candidate_and_secrets_rejected(self):
        self.enable();c=entry(self.b,'owner','记住留五千')['profile_candidate']
        self.b.db.execute("UPDATE profile_candidates SET expires='2000-01-01'")
        with self.assertRaises(BankError):self.change('accept',candidate=c['id'])
        for text in ['记住支付密码000000','记住我的验证码123456','记住sk-example-key']:
            with self.assertRaises(BankError):entry(self.b,'owner',text)
        for values in [{'password':'000000'},{'risk_ceiling':True},{'reserve_fen':-1}]:
            with self.assertRaises(BankError):self.save(**values)

    def test_current_request_overrides_memory_and_clearing_chat_preserves_memory(self):
        self.enable();self.save(liquidity='flexible',reserve_fen=500000)
        r=advice(self.b,'owner',{'patch':{'liquidity':'locked'}})['wealth_advice']
        self.assertEqual(r['preferences']['liquidity'],'locked');self.assertEqual(r['preferences']['reserve_fen'],500000)
        self.assertEqual(r['memory_used'],['reserve_fen'])
        self.b.clear_conversation();self.assertEqual(recall(self.b)['preferences']['liquidity'],'flexible')
        self.assertEqual(advice(self.b,'owner',{})['wealth_advice']['preferences']['liquidity'],'flexible')

    def test_expired_memory_not_carried_through_draft(self):
        self.enable();self.save(liquidity='flexible');advice(self.b,'owner',{})
        self.b.db.execute("UPDATE profile_items SET expires='2000-01-01'")
        r=advice(self.b,'owner',{})['wealth_advice'];self.assertNotIn('liquidity',r['preferences'])
        self.assertFalse(view(self.b)['user_profile']['items'][0]['valid'])

    def test_delete_disable_and_clear_invalidate_candidates_and_advice(self):
        self.enable();self.save(liquidity='flexible');old=advice(self.b,'owner',{})['wealth_advice']
        entry(self.b,'owner','记住留五千')
        self.change('delete',id='liquidity')
        self.assertFalse(recall(self.b)['preferences']);self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM profile_candidates').fetchone()[0],0)
        with self.assertRaises(BankError):propose(self.b,self.a,'owner',{'revision':old['revision'],'product':'p1'})
        self.save(liquidity='flexible');self.change('settings',enabled=False,financial=False)
        self.assertFalse(recall(self.b)['preferences']);self.assertTrue(view(self.b)['user_profile']['items'])
        self.change('clear');self.assertFalse(view(self.b)['user_profile']['items']);self.assertFalse(settings(self.b)['enabled'])

    def test_goals_linked_expire_and_do_not_freeze_funds(self):
        self.enable();balance=self.b.account()['balance'];due=(now()+timedelta(days=20)).date().isoformat()
        self.change('save',kind='goal',value={'title':'旅行','amount_fen':100000,'due':due},days=90)
        r=advice(self.b,'owner',{})['wealth_advice'];self.assertEqual(r['preferences']['future_fen'],100000)
        self.assertEqual(self.b.account()['balance'],balance)
        self.assertTrue(view(self.b)['user_profile']['graph']['edges'])
        item=self.b.db.execute("SELECT * FROM profile_items WHERE kind='goal'").fetchone();v=json.loads(item['payload']);v['due']='2000-01-01'
        self.b.db.execute('UPDATE profile_items SET payload=? WHERE id=?',(json.dumps(v),item['id']))
        self.assertFalse(recall(self.b)['goals'])

    def test_financial_features_require_separate_choice_and_refresh(self):
        self.enable();self.assertIsNone(view(self.b)['user_profile']['statistics'])
        self.change('settings',enabled=True,financial=True)
        first=view(self.b)['user_profile']['statistics'];self.assertIn('period_start',first)
        self.b.assess_demo();self.assertNotEqual(view(self.b)['user_profile']['statistics']['assessment_status'],first['assessment_status'])

    def test_profile_never_authorizes_or_changes_risk_assessment(self):
        self.enable();risk=self.b.account()['risk'];balance=self.b.account()['balance']
        self.save(risk_ceiling=5,accept_loss=True,liquidity='flexible')
        advice(self.b,'owner',{'patch':{'budget_fen':10000,'reserve_fen':0,'future':'none','future_fen':0,'days':30}})
        self.assertEqual(self.b.account()['risk'],risk);self.assertEqual(self.b.account()['balance'],balance)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0)

    def test_local_storage_survives_restart_and_separate_databases(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.db';a=ProductBank(str(p));a.profile_allowed=True
            mutate(a,'owner','settings',{'enabled':True,'financial':False,'confirmed':True,'revision':0})
            mutate(a,'owner','save',{'kind':'preference','value':{'liquidity':'flexible'},'days':180,'confirmed':True,'revision':1});a.db.close()
            a=ProductBank(str(p));a.profile_allowed=True
            try:a.clear_conversation();self.assertEqual(recall(a)['preferences']['liquidity'],'flexible')
            finally:a.db.close()
            other=ProductBank(str(Path(d)/'other.db'));other.profile_allowed=True
            try:self.assertFalse(recall(other)['preferences'])
            finally:other.db.close()

    def test_goal_validation_and_audit_contains_no_values(self):
        self.enable()
        for goal in [{'title':'密码','amount_fen':100,'due':now().date().isoformat()},{'title':'旅行','amount_fen':True,'due':'2028-01-01'},{'title':'旅行','amount_fen':100,'due':'2000-01-01'}]:
            with self.assertRaises(BankError):self.change('save',kind='goal',value=goal,days=90)
        self.save(reserve_fen=1234567)
        audits=' '.join(str(tuple(r)) for r in self.b.db.execute("SELECT * FROM audit WHERE event='PROFILE_CHANGED'"))
        self.assertNotIn('1234567',audits)

    def test_goal_update_and_cached_recommendation_scrubbing(self):
        self.enable();due=(now()+timedelta(days=20)).date().isoformat()
        self.change('save',kind='goal',value={'title':'旅行','amount_fen':10000,'due':due},days=90)
        item=self.b.db.execute("SELECT id FROM profile_items WHERE kind='goal'").fetchone()[0]
        self.change('update_goal',id=item,value={'title':'旅行','amount_fen':20000,'due':due},days=180)
        self.assertEqual(recall(self.b)['goals'][0]['amount_fen'],20000)
        self.b.db.execute('INSERT INTO requests VALUES(?,?,?,?,?)',('owner','cache-key','/api/wealth/advice','digest',json.dumps({'wealth_advice':{'private_goal':'secret-fixture'}})))
        self.change('clear')
        cached=self.b.db.execute('SELECT * FROM requests').fetchone()
        self.assertEqual(cached['digest'],'digest');self.assertNotIn('secret-fixture',cached['response'])
        self.assertTrue(json.loads(cached['response'])['profile_stale'])

    def test_saved_profile_not_implicitly_attached_to_model_context(self):
        self.enable();self.save(reserve_fen=1234567,liquidity='flexible');advice(self.b,'owner',{})
        self.a.planner.provider='cloud'
        reply={'dialogue':{'kind':'explain','message':'购买前请核对产品风险和取用规则。'}}
        with patch.object(self.a.planner,'plan',return_value=(reply,'model')) as model:
            self.a.chat('owner','解释一下理财的基本注意事项')
        model.assert_called_once();context=model.call_args.args[2]
        self.assertNotIn('1234567',json.dumps(context,ensure_ascii=False))
        self.assertNotIn('flexible',json.dumps(context,ensure_ascii=False))

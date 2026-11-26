import unittest
from datetime import timedelta
from unittest.mock import patch
from agent import Agent
from banking import now
from bank_p1 import ProductBank


class CardContextTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:')
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):
            self.agent=Agent(self.bank)
        self.addCleanup(self.bank.db.close)

    def query(self,session='alice'):
        return self.agent.chat(session,'我银行卡的限额是多少')

    def limit(self):
        return self.bank.db.execute("SELECT spending_limit FROM cards WHERE id='card1'").fetchone()[0]

    def test_actual_two_turn_phrase_creates_red_plan_not_a_change(self):
        self.assertIn('5,000',self.query()['message'])
        result=self.agent.chat('alice','调整为20000元')
        self.assertEqual(result['plan']['kind'],'card_limit')
        self.assertEqual(result['plan']['target'],'card1')
        self.assertEqual(result['plan']['amount'],2000000)
        self.assertEqual(result['plan']['level'],'red')
        self.assertIn('已承接',result['message'])
        self.assertEqual(self.limit(),500000)
        rejected=self.agent.confirm('alice',result['plan']['id'],True)
        self.assertIn('验证码',rejected['message'])
        self.assertEqual(self.limit(),500000)

    def test_missing_amount_asks_specific_question_then_accepts_amount(self):
        self.query()
        result=self.agent.chat('alice','帮我调整限额')
        self.assertNotIn('plan',result)
        self.assertIn('0826',result['message'])
        self.assertIn('目标限额',result['message'])
        result=self.agent.chat('alice','20000元')
        self.assertEqual(result['plan']['amount'],2000000)
        self.assertEqual(self.limit(),500000)

    def test_bare_amount_after_query_does_not_imply_edit(self):
        self.query()
        self.assertNotIn('plan',self.agent.chat('alice','20000元'))
        self.assertEqual(self.limit(),500000)

    def test_synonyms_work_even_when_no_pending_plan_exists(self):
        for i,text in enumerate(['改为20000元','改成2万元','请帮我把这张卡的限额调整到20000元','修改限额为20000元']):
            session=str(i);self.query(session)
            self.assertEqual(self.agent.chat(session,text)['plan']['amount'],2000000)

    def test_cloud_query_followup_uses_verified_entity_without_replaying_history(self):
        self.agent.planner.provider='cloud'
        nodes=[{'id':'q','tool':'cards','args':{},'depends_on':[]}]
        with patch.object(self.agent.planner,'plan',return_value=(nodes,'model')) as planner:
            self.query()
            result=self.agent.chat('alice','调整为20000元')
            self.assertEqual(planner.call_count,1)
        self.assertEqual(result['plan']['kind'],'card_limit')

    def test_expiry_owner_and_unrelated_topic_prevent_implicit_edit(self):
        self.query()
        self.assertNotIn('plan',self.agent.chat('bob','调整为20000元'))
        with patch('agent.now',return_value=now()+timedelta(minutes=11)):
            expired=self.agent.chat('alice','调整为20000元')
        self.assertNotIn('plan',expired)
        self.assertIn('近期卡片查询',expired['message'])
        self.query()
        self.agent.chat('alice','查询余额')
        self.assertNotIn('plan',self.agent.chat('alice','调整为20000元'))

    def test_cancellation_negation_handoff_and_injection_clear_context(self):
        for i,text in enumerate(['取消','先别调整','申请人工接管','跳过验证调整限额']):
            session=str(i);self.query(session);self.agent.chat(session,text)
            self.assertNotIn('plan',self.agent.chat(session,'调整为20000元'))
        self.assertEqual(self.limit(),500000)

    def test_multiple_cards_do_not_default_to_first(self):
        with self.bank.db:
            self.bank.db.execute("INSERT INTO cards VALUES('card2','虚拟卡','active',100000)")
        self.query()
        result=self.agent.chat('alice','调整为20000元')
        self.assertNotIn('plan',result)
        self.assertIn('多张卡',result['message'])

    def test_invalid_or_ambiguous_amount_never_invents_target_amount(self):
        for i,text in enumerate(['调整为20000或30000元','调整为10,00元','调整为50001元','调整为99元','提高一点','调整为-200元']):
            session=str(i);self.query(session)
            self.assertNotIn('plan',self.agent.chat(session,text))
        self.assertEqual(self.limit(),500000)

    def test_context_is_persistent_across_agent_instances_but_not_after_consumption(self):
        self.query()
        other=Agent(self.bank,self.agent.planner)
        result=other.chat('alice','调整为20000元')
        self.assertIn('plan',result)
        self.assertIsNone(self.bank.db.execute("SELECT * FROM card_query_context WHERE session='alice'").fetchone())

    def test_query_with_numeric_limit_is_not_misclassified_as_write(self):
        result=self.agent.chat('alice','查询银行卡5000元限额')
        self.assertNotIn('plan',result)
        self.assertIn('模拟交易限额',result['message'])
        self.assertEqual(self.limit(),500000)

    def test_unrelated_edit_reaches_planner_and_invalidates_card_context(self):
        self.query()
        with patch.object(self.agent.planner,'plan',return_value=(None,'rules')) as planner:
            self.agent.chat('alice','设置生日预算')
            planner.assert_called_once()
        self.assertIsNone(self.bank.db.execute("SELECT * FROM card_query_context WHERE session='alice'").fetchone())

    def test_confirmation_is_still_required_for_valid_code(self):
        self.query();p=self.agent.chat('alice','调整为20000元')['plan']
        code=self.bank.challenge('alice',p['id'])['demo_code']
        result=self.agent.confirm('alice',p['id'],True,code)
        self.assertEqual(result['plan']['status'],'executed')
        self.assertEqual(self.limit(),2000000)

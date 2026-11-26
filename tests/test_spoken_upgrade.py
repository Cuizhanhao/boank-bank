import json
import unittest
from datetime import timedelta
from unittest.mock import patch,MagicMock
from bank_p1 import ProductBank,ProductAgent
from banking import Bank,BankError,now
from planner import validate_nodes
from workflow_navigation import guided,attach
from spoken_language import normalize,exact_money
from answer_grounding import money_references,render


class SpokenUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)

    def test_spoken_amounts_create_only_exact_pending_proposals(self):
        for i,(text,amount,target) in enumerate([
            ('麻烦给房东打两千块房租吧',200000,'c1'),
            ('给李明汇五百二十三块六毛',52360,'c2'),
            ('往13800000001转二百块',20000,'c1'),
            ('给李明汇二十块零五分',2005,'c2')]):
            with self.subTest(text=text):
                p=self.a.chat(str(i),text)['plan']
                self.assertEqual((p['amount'],p['target'],p['status']),(amount,target,'pending'))
        self.assertEqual(self.b.daily(),0)

    def test_numeric_normalization_never_changes_separators_or_precision(self):
        for text in ['1,000.01元','1.234元','-200元','1e6元']:
            with self.subTest(text=text):self.assertEqual(Bank.parse_amount(normalize(text)),Bank.parse_amount(text))
        for text in ['两三百','一万五','三千五','二十块六','负两千','零元']:
            with self.subTest(text=text):self.assertIsNone(exact_money(text))

    def test_multi_turn_amount_keeps_registered_person(self):
        first=self.a.chat('s','给房东打点钱');self.assertEqual(first['dialogue'],'clarify')
        p=self.a.chat('s','两千')['plan'];self.assertEqual((p['target'],p['amount']),('c1',200000))

    def test_negated_old_amount_amends_and_revokes_old_challenge(self):
        p=self.a.chat('s','给房东转2000元')['plan'];self.b.challenge('s',p['id'])
        r=self.a.chat('s','不是两千，是两百');q=r['plan']
        self.assertEqual(q['amount'],20000);self.assertNotEqual(q['id'],p['id'])
        old=self.b.get_pending('s',p['id']);self.assertEqual(old['status'],'superseded');self.assertIsNone(old['otp_hash'])
        self.assertEqual(self.b.daily(),0)

    def test_wrong_original_amount_never_changes_current_proposal(self):
        p=self.a.chat('s','给房东转500元')['plan']
        r=self.a.chat('s','不是两千，是两百')
        self.assertEqual(r['plan']['id'],p['id']);self.assertEqual(r['plan']['amount'],50000)
        self.assertEqual(r['dialogue'],'clarify')

    def test_ambiguous_or_compound_correction_does_not_amend(self):
        p=self.a.chat('s','给房东转500元')['plan']
        for text in ['不是五百，是两三百','不是五百，是两百然后转给李明','如果有钱不是五百是两百']:
            self.a.chat('s',text)
            self.assertEqual(json.loads(self.b.get_pending('s',p['id'])['payload'])['amount'],50000)

    def test_pause_invalidates_current_plan_and_new_resume_needs_authorization(self):
        p=self.a.chat('s','给房东转2000元')['plan'];code=self.b.challenge('s',p['id'])['demo_code']
        result=self.a.chat('s','算了，先不转了');old=self.b.get_pending('s',p['id'])
        self.assertEqual(old['status'],'cancelled');self.assertIsNone(old['otp_hash'])
        self.assertEqual(self.a._row('s',result['workflow_id'])['status'],'paused')
        self.a.confirm('s',p['id'],True,code);self.assertEqual(self.b.daily(),0)
        resumed=self.a.chat('s','继续办理')['plan'];self.assertNotEqual(resumed['id'],p['id'])
        self.assertIsNone(self.b.get_pending('s',resumed['id'])['otp_hash'])

    def test_pause_with_guided_path_does_not_execute_later_steps(self):
        with guided():first=self.a.chat('s','查询余额然后给张三转账2000元然后查询银行卡限额')
        paused=attach(self.a,'s',self.a.chat('s','这笔先缓一缓'))
        self.assertEqual(paused['workflow_navigation']['status'],'paused')
        self.assertIsNone(paused['workflow_navigation']['next'])
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_today_query_is_grounded_without_reasking_or_model(self):
        self.a.planner.provider='cloud'
        with patch.object(self.a.planner,'plan',side_effect=AssertionError('known read does not need model')):
            r=self.a.chat('s','我今天买东西花了多少钱？')
        today=now().date().isoformat();self.assertEqual((r['report']['start'],r['report']['end']),(today,today))

    def test_daily_balance_wording_does_not_confuse_card_limits(self):
        self.a.planner.provider='cloud'
        with patch.object(self.a.planner,'plan',side_effect=AssertionError('read-only shortcut')):
            for text in ['卡里还剩多少钱？','我这张卡现在能动用的钱有多少','卡上还有多少钱']:
                self.assertEqual(self.a.chat(text,text)['query_topic'],'balance')

    def test_native_entries_are_valid_tools_and_never_read_sensitive_details(self):
        for tool,question,action in [('account_details_entry','银行卡号忘了，帮我看看','account_details'),('account_details_entry','我这张卡是在哪家支行开的？','account_details'),('statement_entry','帮我拉份银行流水','statement')]:
            with self.subTest(tool=tool):
                validate_nodes([{'id':'n1','tool':tool,'args':{},'depends_on':[]}])
                with patch.object(self.b,'account_details',side_effect=AssertionError('must require password')):
                    r=self.a.chat(question,question)
                self.assertEqual(r['ui_action'],action);self.assertNotIn('card_number',r)

    def test_consultation_does_not_get_swallowed_by_do_not_execute_constraint(self):
        for text in ['我只是问问怎么给房东转账，先别转','取消云盘会员会不会退钱？先不取消']:
            r=self.a.chat(text,text);self.assertEqual(r['dialogue'],'explain')
            self.assertNotIn('检测到否定',r['message']);self.assertNotIn('plan',r)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_product_comparison_must_read_rules_before_model_explanation(self):
        self.a.planner.provider='cloud'
        answer={'dialogue':{'kind':'explain','message':'取用要看持有期与结算规则，不承诺收益。'}}
        with patch.object(self.a.planner,'plan',side_effect=AssertionError('unobserved explanation is not allowed')),patch.object(self.a.planner,'model_plan',return_value=answer) as model:
            r=self.a.chat('s','安心现金和稳享30天哪个取用更方便？')
        facts=model.call_args.kwargs['observations'][0]['facts']['products']
        self.assertIn('holding_days',facts[0]);self.assertIn('settlement_days',facts[0])
        self.assertEqual(r['execution_trace']['steps'][0]['tool'],'products')

    def test_money_is_rendered_from_fen_and_bad_literal_replaced(self):
        obs=[{'tool':'bills','facts':{'expense':323200,'categories':{'住房':320000,'餐饮':3200},'spending_insights':{'largest_purchases':[{'date':'2026-10-01','merchant':'江湾房租','amount_fen':320000}],'merchants':[]}}}]
        refs=money_references(obs);key=next(k for k,v in refs.items() if v['fen']==320000)
        result,replaced=render('住房合计[['+key+']]',obs)
        self.assertFalse(replaced);self.assertIn('¥3,200.00',result);self.assertNotIn('住房合计住房合计',result)
        wrong,replaced=render('房租32元，应该减少。',obs)
        self.assertTrue(replaced);self.assertNotIn('房租32元',wrong);self.assertIn('¥3,200.00',wrong)
        self.assertTrue(render('支出[[M999]]',obs)[1])
        self.assertTrue(render('房租32，应该减少。',obs)[1])

    def test_model_refusal_cannot_become_a_write(self):
        self.a.planner.provider='cloud'
        nodes=[{'id':'n1','tool':'subscription_cancel','args':{'target':'sub1'},'depends_on':[]}]
        balance=self.b.account()['balance']
        with patch.object(self.a.planner,'plan',return_value=(nodes,'model')):
            result=self.a.chat('s','取消云盘会员会不会退钱？先不取消')
        # Known explanations now discard the proposal and return reviewed facts.
        self.assertTrue(result['knowledge_answer']['verified'])
        self.assertIn('refund.1',[s['id'] for s in result['knowledge_answer']['sources']])
        self.assertNotIn('plan',result)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        self.assertEqual(self.b.account()['balance'],balance)
        self.assertEqual(self.b.db.execute("SELECT status FROM subscriptions WHERE id='sub1'").fetchone()[0],'active')

    def test_internal_contact_ids_are_localized_in_clarification(self):
        self.a.planner.provider='cloud'
        answer={'dialogue':{'kind':'clarify','message':'要转给哪位收款人：c1、c2还是c3？'}}
        with patch.object(self.a.planner,'plan',return_value=(answer,'model')):r=self.a.chat('s','给他打三百块')
        self.assertNotIn('c1',r['message']);self.assertIn('张三',r['message']);self.assertIn('张三',r['clarification_options'])

    def test_chinese_threshold_is_verified_without_weakening_compound_guard(self):
        r=self.a.chat('s','先查可用余额，只有超过一千万元才给房东转100元，否则别转')
        self.assertIs(r['condition_check']['satisfied'],False);self.assertNotIn('plan',r)
        r=self.a.chat('s','如果余额超过100元或者明天发工资，给房东转100元')
        self.assertIsNone(r['condition_check']['satisfied']);self.assertNotIn('plan',r)

    def test_principal_requirement_never_returns_non_guaranteed_matches(self):
        for provider in ('rules','cloud'):
            self.a.planner.provider=provider
            r=self.a.chat(provider,'本金一分钱都不能亏，帮我挑个保本的')
            self.assertEqual(r['wealth_advice']['question'],'principal');self.assertEqual(r['wealth_advice']['matches'],[])
            self.assertNotIn('plan',r)

    def test_local_savings_followup_retains_goal_and_does_not_modify_ledger(self):
        before=[tuple(x) for x in self.b.db.execute('SELECT * FROM ledger')]
        self.assertEqual(self.a.chat('s','哪里能省点钱')['dialogue'],'clarify')
        self.a.chat('s','先看消费');r=self.a.chat('s','就这个月')
        self.assertIn('核对',r['message']);self.assertIn('report',r)
        self.assertEqual([tuple(x) for x in self.b.db.execute('SELECT * FROM ledger')],before)

    def test_known_food_period_is_not_reasked_and_category_does_not_include_transport(self):
        self.a.planner.provider='cloud';today=now().date().isoformat()
        with self.b.db:
            # Isolate the query fixture from date-relative demo meals on month start.
            self.b.db.execute('DELETE FROM ledger')
            self.b.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',('test-metro',today+'T09:00:00+08:00','expense','地铁','交通',-600))
        initial={'dialogue':{'kind':'clarify','message':'想查哪段时间的伙食花销？'}}
        answer={'dialogue':{'kind':'explain','message':'今天没有已记录的餐饮消费；账本完整性尚未确认。'}}
        with patch.object(self.a.planner,'plan',return_value=(initial,'model')),patch.object(self.a.planner,'model_plan',return_value=answer) as model:
            result=self.a.chat('s','今天伙食花销多少？')
        facts=model.call_args.kwargs['observations'][0]['facts']
        self.assertEqual((facts['start'],facts['end']),(today,today));self.assertEqual(facts['expense'],0)
        self.assertEqual(result['dialogue'],'explain')

    def test_multiple_explicit_periods_are_not_collapsed_into_one(self):
        from spoken_language import spending_period
        self.assertIsNone(spending_period('比较今天和昨天的消费'))
        self.assertEqual(spending_period('查2026-09-06的消费'),{'start':'2026-09-06','end':'2026-09-06'})

    def test_subscription_cannot_be_read_as_observation_without_confirmation(self):
        p=self.a.planner;p.provider='cloud';p.endpoint='https://api.deepseek.com/chat/completions';p.key='test';p.model='test'
        output={'nodes':[{'id':'n1','tool':'subscription_list','args':{},'depends_on':[]}],'observe':True}
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(output)}}]}).encode()
        before=[tuple(r) for r in self.b.db.execute('SELECT * FROM subscriptions')]
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=response;result=self.a.chat('s','查询自动续费的会员')
        self.assertEqual((result['plan']['kind'],result['plan']['level'],result['plan']['status']),('subscription_list','yellow','pending'))
        self.assertNotIn('subscription_query',result);self.assertEqual(before,[tuple(r) for r in self.b.db.execute('SELECT * FROM subscriptions')])

    def test_unrecognized_money_notation_never_becomes_executable_observation(self):
        p=self.a.planner;p.provider='cloud';p.endpoint='https://api.deepseek.com/chat/completions';p.key='test';p.model='test'
        output={'nodes':[{'id':'n1','tool':'transfer','args':{'target':'c1','amount':10000},'depends_on':[]}],'observe':True}
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(output)}}]}).encode()
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=response
            with self.assertRaises(BankError):self.a.chat('s','给房东转100元')
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_equivalent_funds_condition_is_typed_and_rechecked_at_confirmation(self):
        self.b.CONTACTS=[{**c,'name':'张三然后挂失'} if c['id']=='c1' else c for c in self.b.CONTACTS]
        self.a.planner.contacts=self.b.CONTACTS
        p=self.a.chat('s','先查能用的钱，够三千就给房东转三千，不够别动')['plan']
        self.assertEqual((p['target'],p['amount'],p['level']),('c1',300000,'red'))
        self.assertEqual(p['editable_fields'],[])
        row=self.b.db.execute('SELECT nodes FROM workflows WHERE session=?',('s',)).fetchone()
        self.assertEqual([n['tool'] for n in json.loads(row[0])],['balance','transfer'])
        with self.assertRaises(BankError):self.a.amend('s',p['id'],{'amount':10000})
        code=self.b.challenge('s',p['id'])['demo_code']
        with self.b.db:self.b.db.execute('UPDATE account SET balance=200000')
        r=self.a.confirm('s',p['id'],True,code)
        self.assertIn('余额不足',r['message']);self.assertEqual(self.b.daily(),0)

    def test_non_equivalent_spoken_condition_is_not_silently_dropped(self):
        for text in ['够三千就给房东转两千，不够别动','如果余额不够就先转两千','够三千就给房东转三千或者给李明转一千，不够别动']:
            r=self.a.chat(text,text)
            self.assertNotIn('plan',r);self.assertTrue(r['condition_check']['write_blocked'])

    def test_model_cannot_drop_future_time_or_lower_its_auth_level(self):
        self.a.planner.provider='cloud'
        wrong=[{'id':'n1','tool':'transfer','args':{'target':'c1','amount':80000},'depends_on':[]}]
        with patch.object(self.a.planner,'plan',return_value=(wrong,'model')):
            p=self.a.chat('s','明早九点给房东打八百块')['plan']
        self.assertEqual((p['kind'],p['level']),('schedule_transfer','red'))
        self.assertEqual(p['due'][:10],(now()+timedelta(days=1)).date().isoformat());self.assertIn('T09:00:00',p['due'])
        self.assertEqual(self.b.daily(),0)

    def test_unspecified_future_time_cannot_become_instant_transfer(self):
        self.a.planner.provider='cloud'
        wrong=[{'id':'n1','tool':'transfer','args':{'target':'c1','amount':80000},'depends_on':[]}]
        with patch.object(self.a.planner,'plan',return_value=(wrong,'model')):
            r=self.a.chat('s','明天给房东转八百块')
        self.assertEqual(r['dialogue'],'clarify');self.assertNotIn('plan',r)

    def test_mixed_instant_and_scheduled_transfers_keep_separate_times(self):
        from spoken_language import bind_schedule
        nodes=[{'id':'a','tool':'transfer','args':{'target':'c1','amount':10000},'depends_on':[]},
               {'id':'b','tool':'transfer','args':{'target':'c2','amount':20000},'depends_on':['a']}]
        bound,changed=bind_schedule(nodes,'先给房东转100元，然后明天9点给李明转200元',self.b.CONTACTS)
        self.assertTrue(changed);self.assertEqual([n['tool'] for n in bound],['transfer','schedule_transfer'])
        self.assertEqual(bound[1]['args']['target'],'c2');self.assertIn('T09:00:00',bound[1]['args']['due'])

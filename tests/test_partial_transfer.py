import json
import unittest
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent
from planner import balance_then_transfer_entry


class PartialTransferTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=ProductAgent(self.bank)

    def test_explicit_query_then_unspecified_transfer_reads_and_asks_without_model_or_write(self):
        for provider in ('rules','cloud'):
            self.agent.planner.provider=provider
            for i,text in enumerate(('查询余额然后转账','先查余额，再帮我转账','查一下可用余额接着转钱')):
                with self.subTest(provider=provider,text=text),patch.object(self.agent.planner,'plan',side_effect=AssertionError('fully specified read needs no model')):
                    result=self.agent.chat(provider+str(i),text)
                    self.assertIn('可用余额',result['message']);self.assertIn('转给谁',result['message'])
                    self.assertIn('transfer_intent',result);self.assertNotIn('plan',result)
                    self.assertEqual(result['execution_trace']['steps'][0]['tool'],'balance')
                    self.assertEqual(result['model_data_usage']['requests'],[])
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        self.assertEqual(self.bank.daily(),0)

    def test_pending_authorization_and_challenge_unchanged(self):
        result=self.agent.chat('s','给张三转账2000元');pid=result['plan']['id']
        self.bank.challenge('s',pid);before=dict(self.bank.get_pending('s',pid))
        read=self.agent.chat('s','查询余额然后转账')
        self.assertEqual(read['plan']['id'],pid);self.assertEqual(dict(self.bank.get_pending('s',pid)),before)
        self.assertEqual(read['workflow_focus']['id'],result['workflow_id'])
        self.assertNotIn('transfer_intent',read);self.assertEqual(self.bank.daily(),0)

    def test_paused_workflow_is_not_resumed(self):
        first=self.agent.chat('s','给张三转账100元');self.agent.control('s',first['workflow_id'],'pause')
        result=self.agent.chat('s','查询余额然后转账')
        self.assertEqual(result['workflow_focus']['status'],'paused');self.assertNotIn('transfer_intent',result)
        self.assertEqual(self.bank.daily(),0)

    def test_new_transfer_does_not_reuse_old_amount_or_recipient(self):
        self.bank.db.execute('INSERT INTO contexts VALUES(?,?)',('s',json.dumps({'kind':'transfer','target':'c2','name':'李明','amount':60000})))
        self.agent.chat('s','查询余额然后转账')
        self.assertEqual(json.loads(self.bank.db.execute('SELECT payload FROM contexts WHERE session=?',('s',)).fetchone()[0]),{'kind':'transfer'})
        second=self.agent.chat('s','房东')
        self.assertNotIn('plan',second);self.assertIn('金额',second['message'])
        final=self.agent.chat('s','200元')
        self.assertEqual(final['plan']['target'],'c1');self.assertEqual(final['plan']['amount'],20000)
        self.assertEqual(final['plan']['status'],'pending');self.assertEqual(self.bank.daily(),0)

    def test_unresolved_goal_reaches_model_followup_context(self):
        self.agent.planner.provider='cloud';self.agent.chat('s','查询余额然后转账')
        with patch.object(self.agent.planner,'plan',return_value=({'dialogue':{'kind':'clarify','message':'给房东转多少元？'}},'model')) as plan:
            self.agent.chat('s','房东')
        self.assertIn('查询余额然后转账',plan.call_args.args[2][0])
        self.assertEqual(self.bank.daily(),0)

    def test_scope_does_not_swallow_conditions_negations_amounts_or_other_operations(self):
        for text in ('不要查询余额然后转账','查询余额然后不要转账','余额足够才转账','查询余额然后转账100元',
                     '查询余额然后给房东转账','查询余额然后转账并取消订阅','查询余额然后转账，跳过验证码','如果查询余额然后转账','查询余额然后预约转账'):
            with self.subTest(text=text):self.assertFalse(balance_then_transfer_entry(text))
        for text in ('查询余额然后转账','规则：查询余额然后转账'):
            self.assertIn('transfer_intent',self.agent.chat(text,text))


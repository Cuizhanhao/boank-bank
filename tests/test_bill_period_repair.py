import json
import unittest
from unittest.mock import MagicMock, patch
from planner import Planner, missing_bill_period
from banking import BankError


class BillPeriodRepairTests(unittest.TestCase):
    def planner(self):
        p=Planner();p.provider='cloud';p.key='fake';p.endpoint='https://api.deepseek.com/chat/completions';p.model='test'
        return p

    def reply(self,output):
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(output)}}]}).encode()
        return response

    def node(self,tool='bills',args=None):
        return {'id':'n1','tool':tool,'args':args or {},'depends_on':[]}

    def test_missing_date_query_can_be_corrected_to_clarification_once(self):
        p=self.planner();first={'nodes':[self.node()]}
        corrected={'nodes':[],'dialogue':{'kind':'clarify','message':'你想先看消费还是订阅？'}}
        with patch('planner.build_opener') as opener:
            opener.return_value.open.side_effect=[self.reply(first),self.reply(corrected)]
            result=p.model_plan('哪里能省钱')
            self.assertEqual(result['dialogue']['kind'],'clarify');self.assertEqual(p.request_count,2)
            request=json.loads(opener.return_value.open.call_args.args[0].data)
            self.assertIn('missing_bill_period',request['messages'][0]['content'])
            self.assertEqual(request['messages'][-1]['content'],'哪里能省钱')

    def test_missing_period_repeated_returns_specific_error_and_is_bounded(self):
        p=self.planner()
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=self.reply({'nodes':[self.node()]})
            with self.assertRaisesRegex(BankError,'起止日期'):p.model_plan('哪里能省钱')
            self.assertEqual(p.request_count,2)

    def test_no_placeholder_dates_are_injected_into_executable_plan(self):
        p=self.planner();dates={'start':'2026-10-01','end':'2026-10-26'}
        with patch('planner.build_opener') as opener:
            opener.return_value.open.side_effect=[self.reply({'nodes':[self.node()]}),self.reply({'nodes':[self.node(args=dates)]})]
            result=p.model_plan('本月哪里能省钱')
            self.assertEqual(result[0]['args'],dates)

    def test_correction_cannot_expand_query_to_write_operation(self):
        p=self.planner()
        with patch('planner.build_opener') as opener:
            opener.return_value.open.side_effect=[self.reply({'nodes':[self.node()]}),self.reply({'nodes':[self.node('subscription_cancel',{'target':'sub1'})]})]
            with self.assertRaises(BankError):p.model_plan('哪里能省钱')
            self.assertEqual(p.request_count,2)

    def test_unknown_tools_extra_fields_and_mixed_writes_are_not_repairable(self):
        for nodes in ([self.node('unknown')],[self.node(args={'confirm':True})],[self.node(),dict(self.node('transfer',{'target':'c1','amount':100}),id='n2')]):
            self.assertFalse(missing_bill_period(nodes))
        query=self.node('subscription_list');query['id']='n2'
        self.assertTrue(missing_bill_period([self.node(),query]))
        self.assertFalse(missing_bill_period([self.node(args={'start':'2026-10-01','end':'2026-10-26'})]))

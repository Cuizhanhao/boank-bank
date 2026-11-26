import json
import unittest
from unittest.mock import MagicMock,patch
from planner import Planner
from banking import BankError


class PlannerRepairTests(unittest.TestCase):
    def dialogue_response(self, output):
        r=MagicMock();r.__enter__.return_value=r
        r.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(output)}}]}).encode()
        return r

    def test_dialogue_repair_is_bounded_and_cannot_turn_into_transfer(self):
        invalid={'nodes':[{'id':'n1','tool':'balance','args':{},'depends_on':[]}], 'dialogue':{'kind':'explain','message':'说明'}}
        safe={'nodes':[], 'dialogue':{'kind':'explain','message':'请在专用窗口完成验证，不要在对话中发送口令。'}}
        p=self.planner()
        with patch('planner.build_opener') as opener:
            opener.return_value.open.side_effect=[self.dialogue_response(invalid),self.dialogue_response(safe)]
            self.assertEqual(p.model_plan('修改密码需要什么验证')['dialogue']['kind'],'explain')
            self.assertEqual(p.request_count,2)
        for response in [self.response(1000),self.dialogue_response(invalid),self.dialogue_response({'nodes':[{'id':'n1','tool':'balance','args':{},'depends_on':[]}],'observe':True})]:
            p=self.planner()
            with patch('planner.build_opener') as opener:
                opener.return_value.open.side_effect=[self.dialogue_response(invalid),response]
                with self.assertRaises(BankError):p.model_plan('修改密码需要什么验证')
                self.assertEqual(p.request_count,2)

    def response(self,amount):
        r=MagicMock();r.__enter__.return_value=r
        output={'nodes':[{'id':'n1','tool':'transfer','args':{'target':'c1','amount':amount},'depends_on':[]}]}
        r.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(output)}}]}).encode()
        return r

    def planner(self):
        p=Planner();p.provider='cloud';p.key='test';p.endpoint='https://api.deepseek.com/chat/completions';p.model='test'
        return p

    def test_one_repair_uses_same_observations_and_validates(self):
        p=self.planner();obs=[{'tool':'balance','facts':{'available_fen':10000}}]
        with patch('planner.build_opener') as opener:
            opener.return_value.open.side_effect=[self.response('10000 / 10'),self.response(1000)]
            nodes=p.model_plan('余额十分之一转给房东',observations=obs)
            self.assertEqual(nodes[0]['args']['amount'],1000)
            self.assertEqual(p.request_count,2)
            request=json.loads(opener.return_value.open.call_args.args[0].data)
            self.assertIn('amount_integer_fen',request['messages'][0]['content'])
            self.assertIn('available_fen',request['messages'][0]['content'])

    def test_repair_is_bounded_and_never_applies_to_first_phase(self):
        for observations,expected in [(None,1),([{'tool':'balance','facts':{'available_fen':10000}}],2)]:
            p=self.planner()
            with patch('planner.build_opener') as opener:
                opener.return_value.open.return_value=self.response('bad')
                with self.assertRaises(BankError):p.model_plan('转账',observations=observations)
                self.assertEqual(p.request_count,expected)

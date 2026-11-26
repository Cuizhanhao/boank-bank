import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from banking import BankError
from planner import Planner
from check_model import check


class DeepSeekTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'cloud','BANK_MODEL_URL':'https://api.deepseek.com/chat/completions','BANK_MODEL_NAME':'deepseek-flash','BANK_MODEL_KEY':'fake-test-only'})
        self.env.start()
        self.addCleanup(self.env.stop)

    def response(self,tool='balance'):
        response=MagicMock()
        response.__enter__.return_value=response
        nodes=[{'id':'n1','tool':tool,'args':{},'depends_on':[]}]
        response.read.return_value=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps({'nodes':nodes})}}]}).encode()
        return response

    def test_official_endpoint_gets_json_and_non_thinking(self):
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=self.response()
            planner=Planner()
            self.assertEqual(planner.plan('查询余额')[0][0]['tool'],'balance')
            req=opener.return_value.open.call_args.args[0]
            body=json.loads(req.data)
            self.assertEqual(body['thinking'],{'type':'disabled'})
            self.assertEqual(body['response_format'],{'type':'json_object'})
            self.assertIn('JSON格式示例',body['messages'][0]['content'])
            self.assertNotIn('fake-test-only',json.dumps(planner.status()))

    def test_other_endpoint_does_not_get_provider_specific_parameters(self):
        planner=Planner()
        planner.endpoint='https://api.deepseek.com.example.invalid/chat/completions'
        with patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=self.response()
            planner.plan('查询余额')
            self.assertNotIn('thinking',json.loads(opener.return_value.open.call_args.args[0].data))

    def test_missing_key_fails_before_network_and_status_is_unconfigured(self):
        planner=Planner()
        planner.key=''
        self.assertFalse(planner.status()['configured'])
        with patch('planner.build_opener') as opener,self.assertRaisesRegex(BankError,'密钥未配置'):
            planner.plan('余额')
        opener.assert_not_called()

    def test_http_error_does_not_echo_provider_detail(self):
        for code,expected in [(400,'不兼容'),(401,'密钥无效'),(402,'API 账户余额不足'),(403,'拒绝访问'),(404,'不存在'),(429,'限流'),(503,'暂不可用')]:
            with self.subTest(code=code),patch('planner.build_opener') as opener:
                opener.return_value.open.side_effect=HTTPError('https://example.invalid',code,'fake-test-only provider body',{},None)
                planner=Planner()
                with self.assertRaisesRegex(BankError,expected) as caught:
                    planner.plan('余额')
                self.assertNotIn('fake-test-only',str(caught.exception)+json.dumps(planner.status()))

    def test_network_error_is_sanitized(self):
        with patch('planner.build_opener') as opener:
            opener.return_value.open.side_effect=URLError('fake-test-only')
            with self.assertRaisesRegex(BankError,'无法连接模型') as caught:
                Planner().plan('余额')
            self.assertNotIn('fake-test-only',str(caught.exception))

    def test_config_check_does_not_send_request(self):
        with patch('check_model.load_config'),patch('planner.build_opener') as opener:
            self.assertFalse(check()['live'])
            opener.assert_not_called()

    def test_live_probe_only_accepts_balance_plan(self):
        with patch('check_model.load_config'),patch('planner.build_opener') as opener:
            opener.return_value.open.return_value=self.response()
            self.assertTrue(check(True)['live'])
            opener.return_value.open.assert_called_once()
            opener.return_value.open.return_value=self.response('cards')
            with self.assertRaisesRegex(BankError,'未通过余额意图测试'):
                check(True)


if __name__=='__main__':
    unittest.main()

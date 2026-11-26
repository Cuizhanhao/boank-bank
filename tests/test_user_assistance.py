import unittest
from unittest.mock import patch
from bank_p1 import ProductAgent,ProductBank
from user_assistance import assist


class UserAssistanceTests(unittest.TestCase):
    def setUp(self):
        self.bank=ProductBank(':memory:');self.addCleanup(self.bank.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.agent=ProductAgent(self.bank)

    def test_plain_language_entries_do_not_create_operations(self):
        for text,field,value in [('我想交房租','assistance','entry'),('帮我导出交易流水','ui_action','statement'),('我找不到入口','assistance','entry')]:
            self.assertEqual(self.agent.chat('a',text)[field],value)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_status_is_session_scoped_and_does_not_confirm(self):
        p=self.agent.chat('a','给张三转账100元')['plan']
        before=dict(self.bank.get_pending('a',p['id']))
        reply=self.agent.chat('a','钱转出去了吗')
        self.assertIn('尚未执行',reply['message'])
        self.assertEqual(dict(self.bank.get_pending('a',p['id'])),before)
        self.assertIn('没有可核对',self.agent.chat('b','查看办理进度')['message'])
        self.agent.cancel('a',p['id'])
        self.assertIn('已取消，未执行',self.agent.chat('a','查看办理进度')['message'])

    def test_verification_explains_actual_policy_without_changing_it(self):
        p=self.agent.chat('a','给张三转账2000元')['plan']
        result=self.agent.chat('a','为什么要验证码')
        self.assertIn('1,000',result['message'])
        self.assertIn('无需再输入支付密码',result['message'])
        self.assertEqual(self.bank.get_pending('a',p['id'])['status'],'pending')

    def test_safety_guidance_before_customer_service_handoff(self):
        for text in ['客服让我转账到安全账户','客服让我共享屏幕输入验证码','刷单返利让我先交100元']:
            reply=self.agent.chat('a',text)
            self.assertEqual(reply['assistance'],'safety')
            self.assertIn('没有冻结账户',reply['message'])
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM tickets').fetchone()[0],0)
        self.assertEqual(self.bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        self.assertFalse(self.bank.account()['locked'])

    def test_no_hijacking_explicit_or_negative_business_requests(self):
        for text in ['不要打印流水','给张三转账500元','查询余额然后给张三转100元','我想交房租500元','办理进度然后转账100元']:
            self.assertIsNone(assist(self.agent,'a',text))

    def test_expired_plan_is_not_described_as_ready_to_confirm(self):
        p=self.agent.chat('a','给张三转账100元')['plan']
        with self.bank.db:self.bank.db.execute("UPDATE plans SET expires='2000-01-01' WHERE id=?",(p['id'],))
        self.assertIn('已过期',self.agent.chat('a','查看办理进度')['message'])

    def test_completed_status_uses_record_without_repeating_payment(self):
        p=self.agent.chat('a','给张三转账100元')['plan']
        self.agent.confirm('a',p['id'],True,password='000000')
        before=self.bank.available_balance()
        reply=self.agent.chat('a','刚才转账成功了吗')
        self.assertIn('模拟转账已记账',reply['message'])
        self.assertEqual(self.bank.available_balance(),before)
        self.assertEqual(self.bank.daily(),10000)

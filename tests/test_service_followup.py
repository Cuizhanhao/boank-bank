import json
import threading
import unittest
from datetime import timedelta
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from unittest.mock import patch
from bank_p1 import ProductBank,ProductAgent
from banking import BankError,now,dumps
from service_followup import reminders,reminder_action,wealth_review,follow_goal,support_result
from support_workbench import handler,tickets
from bank_adapter import LocalBankAdapter,create_adapter
from answer_grounding import render
from model_privacy import summarize


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.b=ProductBank(':memory:');self.addCleanup(self.b.db.close)
        with patch.dict('os.environ',{'BANK_MODEL_PROVIDER':'rules'}):self.a=ProductAgent(self.b)
        self.b.db.execute('DELETE FROM subscriptions')
        self.b.db.execute('INSERT INTO subscriptions VALUES(?,?,?,?,?)',('sub-test','隐私商户',1800,now().date().isoformat(),'active'))
        self.b.db.commit()

    def subscription(self,s='s'):
        return next(x for x in reminders(self.b,s)['active'] if x['kind']=='subscription')

    def test_reminder_dedupe_priority_no_subscription_disclosure(self):
        x=self.subscription();again=self.subscription();self.assertEqual(x['id'],again['id'])
        data=reminders(self.b,'s');self.assertEqual(len({r['id'] for r in data['active']}),len(data['active']))
        self.assertNotIn('隐私商户',dumps(data));self.assertNotIn('1800',dumps(data))
        self.assertEqual([r['priority'] for r in data['active']],sorted(r['priority'] for r in data['active']))
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)

    def test_snooze_persists_and_expires(self):
        item=self.subscription();reminder_action(self.b,'s',{'id':item['id'],'action':'snooze'})
        self.assertNotIn(item['id'],[x['id'] for x in reminders(self.b,'s')['active']])
        self.b.db.execute('UPDATE service_reminders SET until=? WHERE id=?',((now()-timedelta(seconds=1)).isoformat(),item['id']))
        self.assertEqual(self.subscription()['id'],item['id'])

    def test_dismiss_does_not_cancel_business_and_new_event_reappears(self):
        item=self.subscription();reminder_action(self.b,'s',{'id':item['id'],'action':'dismiss'})
        self.assertEqual(self.b.db.execute("SELECT status FROM subscriptions WHERE id='sub-test'").fetchone()[0],'active')
        self.b.db.execute('UPDATE subscriptions SET next_due=?',((now().date()+timedelta(days=1)).isoformat(),))
        self.assertNotEqual(self.subscription()['id'],item['id'])

    def test_source_disappears_and_cross_session_write_rejected(self):
        item=self.subscription()
        self.assertEqual(self.subscription('other')['status'],'active')
        # Another session may have the same reminder ID but its own lifecycle.
        reminder_action(self.b,'s',{'id':item['id'],'action':'dismiss'})
        self.assertEqual(self.subscription('other')['status'],'active')
        self.b.db.execute("UPDATE subscriptions SET status='cancelled'")
        data=reminders(self.b,'other');self.assertTrue(any(x['id']==item['id'] and x['status']=='resolved' for x in data['history']))
        with self.assertRaises(BankError):reminder_action(self.b,'other',{'id':item['id'],'action':'restore'})
        with self.assertRaises(BankError):reminder_action(self.b,'other',{'id':item['id'],'action':'cancel_subscription'})

    def test_support_context_survives_review_and_resume_needs_user(self):
        ticket=self.b.open_ticket('s');self.b.review_ticket(ticket['id'],'请先核对收款人，再重新确认。')
        t=tickets(self.b)[0];self.assertIn('等待',t['context']['summary']);self.assertIn('核对',t['note'])
        self.assertEqual(t['status'],'reviewed');self.assertEqual(support_result(self.b,'other')['support_tickets'],[])
        with self.assertRaises(BankError):self.a.resume_ticket('other',t['id'])
        self.a.resume_ticket('s',t['id']);self.assertEqual(tickets(self.b)[0]['status'],'closed')

    def test_review_cannot_unlock_or_double_review(self):
        t=self.b.open_ticket('s');self.b.db.execute('UPDATE account SET locked=1');self.b.db.commit()
        self.b.review_ticket(t['id'],'已核对，请由用户继续。')
        with self.assertRaises(BankError):self.a.resume_ticket('s',t['id'])
        self.assertTrue(self.b.account()['locked'])
        with self.assertRaises(BankError):self.b.review_ticket(t['id'],'再审核')

    def test_wealth_changes_are_principal_not_returns_and_read_only(self):
        before=self.b.available_balance();first=wealth_review(self.b,'s')['wealth_review'];self.assertIsNone(first['principal_change_fen'])
        self.b.db.execute("INSERT OR REPLACE INTO holdings VALUES('p1',123400)");self.b.db.commit()
        second=wealth_review(self.b,'s')['wealth_review'];self.assertEqual(second['principal_change_fen'],123400)
        self.assertEqual(wealth_review(self.b,'s')['wealth_review']['principal_change_fen'],123400)
        self.assertEqual(second['changes'][0]['change_fen'],123400);self.assertIn('不是投资盈亏',second['notice'])
        self.assertEqual(self.b.available_balance(),before);self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0],0)
        self.assertIsNone(wealth_review(self.b,'other')['wealth_review']['principal_change_fen'])

    def goal(self):
        goal={'name':'测试学费','due':(now().date()+timedelta(days=20)).isoformat(),'required_fen':200000000}
        self.b.db.execute('INSERT OR REPLACE INTO advisory_context VALUES(?,?,?)',('s',dumps(goal),(now()+timedelta(minutes=10)).isoformat()));self.b.db.commit();return goal

    def test_follow_goal_explicit_confirmation_and_persistence(self):
        g=self.goal()
        with self.assertRaises(BankError):follow_goal(self.b,'s',{'action':'follow','confirmed':False})
        r=follow_goal(self.b,'s',{'action':'follow','confirmed':True})['wealth_review'];self.assertTrue(r['goal_followed'])
        self.b.db.execute('DELETE FROM advisory_context');self.b.db.commit()
        r=wealth_review(self.b,'s')['wealth_review'];self.assertEqual(r['goal']['required_fen'],g['required_fen']);self.assertGreater(r['goal']['shortfall_fen'],0)
        self.assertIsNone(wealth_review(self.b,'other')['wealth_review']['goal'])
        self.assertIsNone(follow_goal(self.b,'s',{'action':'stop','confirmed':True})['wealth_review']['goal'])

    def test_tool_observation_uses_current_session_and_privacy_summary(self):
        self.goal();facts,steps=self.a.observe_for_plan('s',[{'id':'r','tool':'wealth_review','args':{},'depends_on':[]}])
        self.assertIsNotNone(facts[0]['facts']['goal']);self.assertIn('wealth_review',steps[0]['result'])
        short=summarize('wealth_review',facts[0]['facts']);self.assertNotIn('name',short['goal']);self.assertNotIn('positions',short)

    def test_profit_claims_replaced_by_tool_facts(self):
        facts=wealth_review(self.b,'s')['wealth_review'];answer,replaced=render('你已经盈利10%。',[{'tool':'wealth_review','facts':facts}])
        self.assertTrue(replaced);self.assertNotIn('10%',answer);self.assertIn('没有实时净值',answer)

    def test_goal_reminder_and_wrong_progress_not_claimed(self):
        goal=self.goal();goal['due']=(now().date()+timedelta(days=3)).isoformat()
        self.b.db.execute('UPDATE advisory_context SET payload=? WHERE session=?',(dumps(goal),'s'));self.b.db.commit()
        follow_goal(self.b,'s',{'action':'follow','confirmed':True})
        self.assertTrue(any(r['kind']=='goal' for r in reminders(self.b,'s')['active']))
        facts=wealth_review(self.b,'s')['wealth_review'];_,replaced=render('目标进度100%。',[{'tool':'wealth_review','facts':facts}]);self.assertTrue(replaced)
        follow_goal(self.b,'s',{'action':'stop','confirmed':True})
        self.assertFalse(any(r['kind']=='goal' for r in reminders(self.b,'s')['active']))

    def test_read_only_workflow_does_not_claim_business_executed(self):
        result=self.a.chat('s','规则：查询余额')
        self.assertNotIn('业务已办理完成',result['message'])

    def test_local_adapter_idempotent_conflict_and_rollback(self):
        calls=[];balance=self.b.available_balance()
        def execute(payload,pid):
            calls.append(pid);self.b.db.execute('UPDATE account SET balance=balance-100');return {'summary':'模拟扣款','receipt':'r'}
        adapter=LocalBankAdapter(self.b,execute)
        a=adapter.execute({'kind':'test'},'id');self.assertEqual(adapter.execute({'kind':'test'},'id'),a);self.assertEqual(calls,['id'])
        with self.assertRaises(BankError):adapter.execute({'kind':'different'},'id')
        def broken(p,i):self.b.db.execute('UPDATE account SET balance=balance-100');return {}
        with self.assertRaises(BankError):LocalBankAdapter(self.b,broken).execute({'kind':'test'},'bad')
        self.assertEqual(self.b.available_balance(),balance-100)
        self.assertIsNone(self.b.db.execute("SELECT 1 FROM adapter_receipts WHERE request_id='bad'").fetchone())
        with self.assertRaises(BankError):create_adapter(self.b,execute,'real-bank')

    def test_adapter_is_after_confirmation_gate(self):
        r=self.a.chat('s','规则：查询订阅');pid=r['plan']['id']
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM adapter_receipts').fetchone()[0],0)
        self.a.confirm('s',pid,True)
        self.assertEqual(self.b.db.execute('SELECT COUNT(*) FROM adapter_receipts').fetchone()[0],1)

    def test_operator_http_denies_user_session_and_cross_origin(self):
        # Port is bound first so Host validation uses the actual ephemeral port.
        server=ThreadingHTTPServer(('127.0.0.1',0),handler(self.b,'private-token',0));port=server.server_address[1]
        server.RequestHandlerClass=handler(self.b,'private-token',port)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        url=f'http://127.0.0.1:{port}'
        with self.assertRaises(HTTPError) as error:urlopen(Request(url+'/tickets',headers={'Cookie':'bank_session=user'}))
        self.assertEqual(error.exception.code,403)
        with self.assertRaises(HTTPError):urlopen(Request(url+'/tickets',headers={'X-Operator-Token':'private-token','Origin':'http://evil.example'}))
        t=self.b.open_ticket('s')
        with urlopen(Request(url+'/tickets',headers={'X-Operator-Token':'private-token'})) as r:self.assertEqual(json.load(r)['tickets'][0]['id'],t['id'])
        body=json.dumps({'id':t['id'],'note':'本机核对完成。'}).encode()
        with urlopen(Request(url+'/review',data=body,headers={'X-Operator-Token':'private-token'})) as r:self.assertEqual(r.status,200)
        self.assertEqual(tickets(self.b)[0]['status'],'reviewed')

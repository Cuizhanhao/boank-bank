"""Exercise the actual HTTP boundary against an isolated temporary database."""
import http.cookiejar
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
import urllib.error
import urllib.request


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='bank-test-')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            cls.port = sock.getsockname()[1]
        cls.url = f'http://127.0.0.1:{cls.port}'
        cls.process = subprocess.Popen([sys.executable, 'server.py', '--port', str(cls.port), '--database', str(Path(cls.tmp.name) / 'test.db')], stdout=subprocess.DEVNULL, cwd=Path(__file__).resolve().parents[1],env={**os.environ,'BANK_MODEL_PROVIDER':'rules'})
        for _ in range(50):
            try:
                urllib.request.urlopen(cls.url + '/api/health', timeout=1).close()
                break
            except (OSError, urllib.error.URLError):
                time.sleep(0.1)
        else:
            cls.process.terminate()
            cls.process.wait()
            cls.tmp.cleanup()
            raise RuntimeError('Test server failed to start')

    @classmethod
    def tearDownClass(cls):
        cls.process.terminate()
        cls.process.wait(timeout=5)
        cls.tmp.cleanup()

    def client(self):
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        with opener.open(self.url + '/') as response:
            self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
            self.assertIn('HttpOnly', response.headers['Set-Cookie'])
            self.assertIn('泊岸', response.read().decode())
        return opener

    def test_voice_assets_are_served_without_weakening_csp(self):
        client = self.client()
        for path in ('/voice.js', '/voice-input.js'):
            with client.open(self.url + path) as response:
                self.assertIn('javascript', response.headers['Content-Type'])
                self.assertIn("script-src 'self'", response.headers['Content-Security-Policy'])
                self.assertGreater(len(response.read()), 100)

    def test_demo_assessment_requires_explicit_marker_and_client_header(self):
        client = self.client()
        for data, header, status in [({}, True, 400), ({'demo': True}, False, 403)]:
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.post(client, '/api/assessment/demo', data, header=header)
            self.assertEqual(error.exception.code, status)
            error.exception.close()
        result = self.post(client, '/api/assessment/demo', {'demo': True})
        self.assertEqual(result['assessment']['level'], 5)
        self.assertTrue(result['assessment']['demo'])

    def test_wealth_dialogue_http_session_binding_and_confirmation_boundary(self):
        client=self.client();other=self.client()
        result=self.post(client,'/api/wealth/advice',{'text':'我要理财'})
        self.assertIn('wealth_welcome',result)
        follow=self.post(client,'/api/chat',{'text':'留五千，其他随时可能用'})
        self.assertEqual(follow['wealth_advice']['preferences']['reserve_fen'],500000)
        self.assertEqual(follow['wealth_advice']['question'],'instant')
        isolated=self.post(other,'/api/wealth/advice',{})
        self.assertNotIn('reserve_fen',isolated['wealth_advice']['preferences'])
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post(client,'/api/wealth/advice/propose',{'revision':isolated['wealth_advice']['revision'],'product':'p1'})
        self.assertEqual(error.exception.code,400);error.exception.close()
        with client.open(self.url+'/wealth-chat.js') as response:self.assertEqual(response.status,200)

    def test_wealth_entry_three_paths_and_guided_followup(self):
        client=self.client()
        entry=self.post(client,'/api/wealth/entry',{})
        self.assertIn('wealth_welcome',entry);self.assertNotIn('plan',entry)
        first=self.post(client,'/api/wealth/advice',{'guided':True})['wealth_advice']
        self.assertEqual(first['question'],'budget_first')
        reply=self.post(client,'/api/chat',{'text':'两万元，三个月不用'})['wealth_advice']
        self.assertEqual(reply['preferences']['budget_fen'],2000000);self.assertEqual(reply['preferences']['days'],90)
        self.assertEqual(reply['question'],'future')

    def test_merchant_control_http_requires_owned_query_confirmation_and_bound_otp(self):
        client=self.client();other=self.client()
        p=self.post(client,'/api/chat',{'text':'订阅费用变化'})['plan']
        body={'query_plan_id':p['id'],'subscription_id':'sub1','action':'block'}
        with self.assertRaises(urllib.error.HTTPError) as error:self.post(client,'/api/merchants/propose',body)
        self.assertEqual(error.exception.code,400);error.exception.close()
        q=self.post(client,'/api/confirm',{'plan_id':p['id'],'confirmed':True})
        self.assertIn('charge_insights',q['subscription_query']['subscriptions'][0])
        with self.assertRaises(urllib.error.HTTPError) as error:self.post(other,'/api/merchants/propose',body)
        self.assertEqual(error.exception.code,400);error.exception.close()
        control=self.post(client,'/api/merchants/propose',body)['plan'];self.assertEqual(control['level'],'red')
        pending=self.post(client,'/api/confirm',{'plan_id':control['id'],'confirmed':True})
        self.assertEqual(pending['plan']['status'],'pending')
        otp=self.post(client,'/api/challenge',{'plan_id':control['id']})['demo_code']
        done=self.post(client,'/api/confirm',{'plan_id':control['id'],'confirmed':True,'code':otp})
        self.assertTrue(done['plan']['result']['merchant_control']['blocked'])
        check=self.post(client,'/api/merchants/check',{'query_plan_id':p['id'],'subscription_id':'sub1'})
        self.assertFalse(check['merchant_check']['would_allow']);self.assertFalse(check['merchant_check']['debited'])

    def test_portfolio_travel_and_privacy_routes_are_scoped_and_readonly(self):
        client=self.client();other=self.client()
        with client.open(self.url+'/api/state') as response:before=json.load(response)['account']['balance']
        p=self.post(client,'/api/portfolio/analysis',{});self.assertIn('portfolio_analysis',p)
        t=self.post(client,'/api/travel/budget',{'patch':{'budget_fen':800000,'reserve_fen':500000,'departure':(datetime.now().date()+timedelta(days=30)).isoformat()}})
        self.assertIsNone(t['travel_budget']['question'])
        isolated=self.post(other,'/api/travel/budget',{});self.assertEqual(isolated['travel_budget']['question'],'budget_fen')
        with self.assertRaises(urllib.error.HTTPError) as error:self.post(client,'/api/privacy/settings',{'mode':'local','confirmed':False})
        error.exception.close()
        saved=self.post(client,'/api/privacy/settings',{'mode':'local','confirmed':True});self.assertEqual(saved['model_privacy']['mode'],'local')
        self.assertEqual(self.post(other,'/api/privacy/status',{})['model_privacy']['mode'],'details')
        self.assertEqual(self.post(client,'/api/chat',{'text':'查询余额'})['model_data_usage']['requests'],[])
        with client.open(self.url+'/api/state') as response:self.assertEqual(json.load(response)['account']['balance'],before)
        with client.open(self.url+'/insights-privacy.js') as response:self.assertEqual(response.status,200)

    def test_workflow_rollback_requires_scope_and_fresh_confirmation(self):
        client=self.client()
        result=self.post(client,'/api/chat',{'text':'规则：查询订阅'})
        wid=result['workflow_id']
        preview=self.post(client,'/api/workflow/rollback',{'id':wid})['rollback_preview']
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post(client,'/api/workflow/rollback',{'id':wid,'confirmed':True,'token':'invalid'})
        self.assertEqual(error.exception.code,400);error.exception.close()
        done=self.post(client,'/api/workflow/rollback',{'id':wid,'confirmed':True,'token':preview['token']})
        self.assertTrue(done['clear_plan'])

    def test_advisory_services_read_only_and_served(self):
        client=self.client()
        with client.open(self.url+'/api/state') as response:before=json.load(response)
        profile=self.post(client,'/api/wealth/goal',{})
        self.assertIn('profile',profile)
        health=self.post(client,'/api/health-check',{'enabled':True})
        self.assertIn('health_items',health);self.assertIn('evidence',health)
        recovery=self.post(client,'/api/recovery',{'request_id':'missing-http-test'})
        self.assertIn('不能据此判断',recovery['message'])
        with client.open(self.url+'/api/state') as response:after=json.load(response)
        self.assertEqual(before['account'],after['account']);self.assertEqual(before['workflows'],after['workflows'])
        with client.open(self.url+'/assistant-services.js') as response:self.assertIn('renderResponseEvidence',response.read().decode())

    def test_ocr_endpoint_validates_origin_and_file_without_business_changes(self):
        client=self.client()
        with client.open(self.url+'/api/state') as response:
            before=json.load(response)
        for kwargs,status in [({'origin':'https://attacker.invalid'},403),({'header':False},403),({},400)]:
            with self.assertRaises(urllib.error.HTTPError) as result:
                self.post(client,'/api/transfer/ocr',{'image':'invalid'},**kwargs)
            self.assertEqual(result.exception.code,status)
            result.exception.close()
        with client.open(self.url+'/api/state') as response:
            after=json.load(response)
        self.assertEqual(before['account'],after['account'])
        self.assertEqual(before['workflows'],after['workflows'])
        with client.open(self.url+'/transfer-image.js') as response:
            self.assertIn('TransferImage',response.read().decode())

    def test_refined_theme_is_served_and_linked(self):
        client=self.client()
        with client.open(self.url+'/') as response:
            self.assertIn('href="/refined.css"',response.read().decode())
        with client.open(self.url+'/refined.css') as response:
            self.assertIn('text/css',response.headers['Content-Type'])
            self.assertIn('prefers-reduced-motion',response.read().decode())

    def post(self, client, path, data, origin=None, header=True):
        headers = {'Content-Type': 'application/json'}
        if header:
            headers['X-Bank-Client'] = 'sandbox-ui'
        if origin:
            headers['Origin'] = origin
        request = urllib.request.Request(self.url + path, json.dumps(data).encode(), headers)
        with client.open(request) as response:
            return json.load(response)

    def test_http_card_query_followup_keeps_confirmation_gate(self):
        client=self.client()
        query=self.post(client,'/api/chat',{'text':'我银行卡的限额是多少'})
        self.assertIn('模拟交易限额',query['message'])
        proposal=self.post(client,'/api/chat',{'text':'调整为20000元'})
        p=proposal['plan']
        self.assertEqual((p['kind'],p['amount'],p['level']),('card_limit',2000000,'red'))
        rejected=self.post(client,'/api/confirm',{'plan_id':p['id'],'confirmed':True})
        self.assertIn('验证码',rejected['message'])
        with client.open(self.url+'/api/state') as response:
            state=json.load(response)
        self.assertEqual(state['cards'][0]['spending_limit'],500000)
        self.post(client,'/api/chat',{'text':'取消任务'})

    def test_spoken_amend_pause_and_sensitive_entry_keep_http_authorization(self):
        client=self.client()
        with client.open(self.url+'/api/state') as response:before=json.load(response)['account']['balance']
        p=self.post(client,'/api/chat',{'text':'给房东打两千块'})['plan']
        code=self.post(client,'/api/challenge',{'plan_id':p['id']})['demo_code']
        changed=self.post(client,'/api/chat',{'text':'不是两千，是三百'})['plan']
        self.assertEqual(changed['amount'],30000);self.assertNotEqual(changed['id'],p['id'])
        self.post(client,'/api/confirm',{'plan_id':p['id'],'confirmed':True,'code':code})
        self.post(client,'/api/chat',{'text':'这笔先缓一缓'})
        with client.open(self.url+'/api/state') as response:state=json.load(response)
        self.assertEqual(state['account']['balance'],before);self.assertIsNone(state['pending_plan'])
        self.assertEqual(state['workflows'][0]['status'],'paused')
        entry=self.post(client,'/api/chat',{'text':'银行卡号忘了，帮我看看'})
        self.assertEqual(entry['ui_action'],'account_details');self.assertNotIn('card_number',entry)

    def test_http_multi_task_navigation_stops_and_advances_one_named_step(self):
        client=self.client();other=self.client()
        first=self.post(client,'/api/chat',{'text':'查询余额然后查询银行卡限额然后查询余额'})
        route=first['workflow_navigation'];self.assertEqual(route['completed'],1)
        self.assertEqual(route['next']['name'],'查询银行卡限额')
        body={'id':route['id'],'node_id':route['next']['id'],'token':route['next']['token']}
        with self.assertRaises(urllib.error.HTTPError) as error:self.post(other,'/api/workflow/next',body)
        self.assertEqual(error.exception.code,400);error.exception.close()
        second=self.post(client,'/api/workflow/next',body)['workflow_navigation']
        self.assertEqual(second['completed'],2);self.assertEqual(second['next']['name'],'查询余额')
        with self.assertRaises(urllib.error.HTTPError) as error:self.post(client,'/api/workflow/next',body)
        self.assertEqual(error.exception.code,400);error.exception.close()
        with client.open(self.url+'/api/state') as response:
            self.assertEqual(json.load(response)['workflow_navigation'][0]['next']['token'],second['next']['token'])
        final=self.post(client,'/api/workflow/next',{'id':second['id'],'node_id':second['next']['id'],'token':second['next']['token']})
        self.assertEqual(final['workflow_navigation']['status'],'completed')
        with client.open(self.url+'/workflow-navigation.js') as response:self.assertEqual(response.status,200)

    def test_http_replay_returns_current_navigation_without_advancing(self):
        client=self.client()
        headers={'Content-Type':'application/json','X-Bank-Client':'sandbox-ui','X-Request-ID':'guided-replay'}
        request=urllib.request.Request(self.url+'/api/chat',json.dumps({'text':'查询余额然后查询银行卡限额然后查询余额'}).encode(),headers)
        with client.open(request) as response:first=json.load(response)['workflow_navigation']
        next_result=self.post(client,'/api/workflow/next',{'id':first['id'],'node_id':first['next']['id'],'token':first['next']['token']})
        with client.open(request) as response:replay=json.load(response)['workflow_navigation']
        self.assertEqual(replay['completed'],2)
        self.assertEqual(replay['next']['token'],next_result['workflow_navigation']['next']['token'])

    def test_http_transfer_and_persisted_receipt(self):
        client = self.client()
        p = self.post(client, '/api/chat', {'text': '给张三转账1元'})['plan']
        r = self.post(client, '/api/confirm', {'plan_id': p['id'], 'confirmed': True, 'password':'000000'})
        self.assertEqual(r['plan']['status'], 'executed')
        second = self.post(client, '/api/confirm', {'plan_id': p['id'], 'confirmed': True, 'password':'000000'})
        self.assertEqual(r['plan']['result']['receipt'], second['plan']['result']['receipt'])

    def test_foreign_origin_and_missing_header_rejected(self):
        client = self.client()
        for kwargs in [{'origin': 'https://attacker.invalid'}, {'header': False}]:
            with self.assertRaises(urllib.error.HTTPError) as result:
                self.post(client, '/api/chat', {'text': '查余额'}, **kwargs)
            self.assertEqual(result.exception.code, 403)
            result.exception.close()

    def test_amend_http_ownership_and_revoked_plan(self):
        client=self.client()
        other=self.client()
        p=self.post(client,'/api/chat',{'text':'给张三转账1元'})['plan']
        with self.assertRaises(urllib.error.HTTPError) as denied:
            self.post(other,'/api/amend',{'plan_id':p['id'],'changes':{'amount':200}})
        self.assertEqual(denied.exception.code,400)
        denied.exception.close()
        q=self.post(client,'/api/amend',{'plan_id':p['id'],'changes':{'amount':200,'target':'c2'}})['plan']
        self.assertEqual((q['name'],q['amount']),('李明',200))
        result=self.post(client,'/api/confirm',{'plan_id':p['id'],'confirmed':True,'password':'000000'})
        self.assertIn('不能执行',result['message'])

    def test_single_demo_account_has_no_registration_or_login(self):
        a=self.client();b=self.client()
        for action in ('register','login','logout','switch'):
            with self.assertRaises(urllib.error.HTTPError) as denied:
                self.post(a,'/api/auth/'+action,{'username':'unused','password':'unused-placeholder'})
            self.assertEqual(denied.exception.code,404);denied.exception.close()
        for client in (a,b):
            with client.open(self.url+'/api/state') as response:state=json.load(response)
            self.assertEqual(state['identity']['mode'],'single-demo')
            self.assertEqual(state['identity']['name'],'公共演示账户')
        with a.open(self.url+'/p1.js') as response:script=response.read().decode('utf-8')
        self.assertNotIn('account-open',script);self.assertNotIn('local-auth',script)

    def test_message_idempotency_and_mismatched_replay(self):
        client=self.client()
        headers={'Content-Type':'application/json','X-Bank-Client':'sandbox-ui','X-Request-ID':'p1-test-id'}
        request=urllib.request.Request(self.url+'/api/chat',json.dumps({'text':'给张三转账1元'}).encode(),headers)
        with client.open(request) as response:
            first=json.load(response)
        with client.open(request) as response:
            second=json.load(response)
        self.assertEqual(first['plan']['id'],second['plan']['id'])
        changed=urllib.request.Request(self.url+'/api/chat',json.dumps({'text':'给张三转账2元'}).encode(),headers)
        with self.assertRaises(urllib.error.HTTPError) as denied:
            client.open(changed)
        self.assertEqual(denied.exception.code,400);denied.exception.close()

    def test_pwa_assets_and_checkpoint(self):
        client=self.client()
        for asset in ['/p1.js','/sw.js','/manifest.webmanifest','/icon.svg']:
            with client.open(self.url+asset) as response:
                self.assertEqual(response.status,200)
        with client.open(self.url+'/api/audit/checkpoint') as response:
            checkpoint=json.load(response)
        self.assertEqual(checkpoint['format'],'bank-audit-checkpoint-v1')
        self.assertEqual(len(checkpoint['hash']),64)

    def test_session_cookie_survives_rejected_auth_and_operator_is_unavailable(self):
        jar=http.cookiejar.CookieJar()
        client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        client.open(self.url+'/').close()
        previous=next(c.value for c in jar if c.name=='bank_session')
        with self.assertRaises(urllib.error.HTTPError) as denied:self.post(client,'/api/auth/register',{})
        denied.exception.close()
        self.assertEqual(next(c.value for c in jar if c.name=='bank_session'),previous)
        with self.assertRaises(urllib.error.HTTPError) as forbidden:
            self.post(client,'/api/support/review',{'id':'unknown','note':'approve'})
        self.assertEqual(forbidden.exception.code,404);forbidden.exception.close()

    def test_no_session_is_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as result:
            urllib.request.urlopen(self.url + '/api/state')
        self.assertEqual(result.exception.code, 401)
        result.exception.close()

    def test_cross_session_plan_rejected(self):
        first, second = self.client(), self.client()
        p = self.post(first, '/api/chat', {'text': '给张三转账1元'})['plan']
        with self.assertRaises(urllib.error.HTTPError) as result:
            self.post(second, '/api/confirm', {'plan_id': p['id'], 'confirmed': True})
        self.assertEqual(result.exception.code, 400)
        result.exception.close()

    def test_birthday_http_authorize_and_cancel_scoped(self):
        client,other=self.client(),self.client()
        day=(datetime.now()+timedelta(days=10)).strftime('%Y-%m-%d')
        p=self.post(client,'/api/chat',{'text':f'预约王芳生日{day}，预算1000元，订购鲜花和蛋糕'})['plan']
        self.assertEqual(p['level'],'red')
        code=self.post(client,'/api/challenge',{'plan_id':p['id']})['demo_code']
        result=self.post(client,'/api/confirm',{'plan_id':p['id'],'confirmed':True,'code':code})
        bid=result['plan']['result']['birthday_id']
        for actor,confirmed in [(other,True),(client,False)]:
            with self.assertRaises(urllib.error.HTTPError) as denied:self.post(actor,'/api/birthday/cancel',{'id':bid,'confirmed':confirmed})
            self.assertEqual(denied.exception.code,400)
            denied.exception.close()
        cancelled=self.post(client,'/api/birthday/cancel',{'id':bid,'confirmed':True})
        self.assertTrue(cancelled['clear_plan'])
        for asset in ('p2.js','voice.js'):
            with client.open(self.url+'/'+asset) as response:self.assertEqual(response.status,200)

    def test_profile_identity_confirmation_and_cache_boundaries(self):
        guest=self.client()
        shared=self.post(guest,'/api/profile/status',{})['user_profile']
        self.assertTrue(shared['allowed']);self.assertTrue(shared['shared'])
        self.post(guest,'/api/profile/settings',{'enabled':True,'financial':False,'revision':shared['revision'],'confirmed':True})
        c=self.post(guest,'/api/chat',{'text':'记住以后理财优先流动性'})['profile_candidate']
        self.assertTrue(c['shared'])
        self.post(guest,'/api/profile/accept',{'candidate':c['id'],'revision':c['revision'],'confirmed':True})
        second_guest=self.client()
        shared=self.post(second_guest,'/api/profile/status',{})['user_profile']
        self.assertEqual(shared['items'][0]['value'],{'liquidity':'flexible'})
        self.assertEqual(self.post(second_guest,'/api/wealth/advice',{})['wealth_advice']['preferences']['liquidity'],'flexible')
        self.post(guest,'/api/profile/clear',{'revision':shared['revision'],'confirmed':True})
        self.assertFalse(self.post(second_guest,'/api/profile/status',{})['user_profile']['items'])
        first=guest
        enabled=self.post(first,'/api/profile/status',{})['user_profile']
        enabled=self.post(first,'/api/profile/settings',{'enabled':True,'financial':False,'revision':enabled['revision'],'confirmed':True})['user_profile']
        c=self.post(first,'/api/chat',{'text':'记住以后理财优先流动性'})['profile_candidate']
        self.assertFalse(self.post(first,'/api/profile/status',{})['user_profile']['items'])
        self.post(first,'/api/profile/accept',{'candidate':c['id'],'revision':enabled['revision'],'confirmed':True})
        self.post(first,'/api/chat/reset',{})
        self.assertTrue(self.post(second_guest,'/api/profile/status',{})['user_profile']['items'])
        r=self.post(first,'/api/wealth/advice',{})['wealth_advice'];self.assertEqual(r['preferences']['liquidity'],'flexible')
        latest=self.post(first,'/api/profile/status',{})['user_profile']
        self.post(first,'/api/profile/clear',{'revision':latest['revision'],'confirmed':True})
        self.assertNotIn('liquidity',self.post(first,'/api/wealth/advice',{})['wealth_advice']['preferences'])
        self.assertFalse(self.post(first,'/api/profile/status',{})['user_profile']['graph']['edges'])
        with first.open(self.url+'/user-profile.js') as response:self.assertEqual(response.status,200)

    def test_invalid_body_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as result:
            self.post(self.client(), '/api/chat', ['not', 'an', 'object'])
        self.assertEqual(result.exception.code, 400)
        result.exception.close()

    def test_arrangement_quote_routes_require_conditions_revision_and_session(self):
        first=self.client();other=self.client()
        d=self.post(first,'/api/calendar/arrangement',{'need_fen':10000})['funding_advice']
        self.assertEqual(d['missing'],['by_date','reserve_fen'])
        for client,body in [(first,{'revision':d['revision'],'option_id':'F1','confirmed':False}),(other,{'revision':d['revision'],'option_id':'F1','confirmed':True})]:
            with self.assertRaises(urllib.error.HTTPError) as err:self.post(client,'/api/calendar/propose',body)
            self.assertEqual(err.exception.code,400);err.exception.close()
        self.post(first,'/api/chat/reset',{})

    def test_funds_routes_are_readonly_or_confirmed_session_bound_plans(self):
        first=self.client();other=self.client()
        with first.open(self.url+'/fund-calendar.js') as response:self.assertEqual(response.status,200)
        r=self.post(first,'/api/calendar/query',{'days':7})['fund_calendar']
        before=r['starting_fen'];due=(datetime.now()+timedelta(days=2)).date().isoformat()
        with self.assertRaises(urllib.error.HTTPError) as err:self.post(other,'/api/redemption/preview',{'context_id':r['context_id']})
        self.assertEqual(err.exception.code,400);err.exception.close()
        r=self.post(first,'/api/calendar/plan',{'name':'测试房租','direction':'expense','amount_fen':12300,'due':due,'confirmed':True})['fund_calendar']
        e=next(e for e in r['events'] if e['name']=='测试房租')
        with self.assertRaises(urllib.error.HTTPError) as err:self.post(other,'/api/calendar/cancel-plan',{'id':e['id'],'revision':e['revision'],'confirmed':True})
        self.assertEqual(err.exception.code,400);err.exception.close()
        self.assertEqual(self.post(first,'/api/calendar/query',{})['fund_calendar']['starting_fen'],before)
        self.assertIn('redemption_tracking',self.post(first,'/api/redemption/tracking',{}))
        self.post(first,'/api/calendar/cancel-plan',{'id':e['id'],'revision':e['revision'],'confirmed':True})


if __name__ == '__main__':
    unittest.main()

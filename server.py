"""Run: py server.py. Local-only synthetic bank, standard library only."""
import argparse
import hashlib
import json
import secrets
import threading
from datetime import timedelta
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from banking import BankError, now
from bank_p1 import ProductBank, ProductAgent
from accounts import Accounts
from config import load_config
from transfer_ocr import recognize_image

ROOT = Path(__file__).resolve().parent


def serve(port=8765, database=None):
    load_config(ROOT / '.env')
    path = Path(database) if database else ROOT / 'data' / 'bank.sqlite3'
    path.parent.mkdir(parents=True, exist_ok=True)
    legacy_bank = ProductBank(str(path))
    legacy_agent = ProductAgent(legacy_bank)
    accounts = Accounts(path,legacy_bank,legacy_agent)
    for bank in accounts.banks():bank.clear_conversation()
    stop = threading.Event()
    def scheduled_jobs():
        while not stop.wait(2):
            for bank in accounts.banks():
                try:
                    bank.tick()
                except Exception:
                    with bank.lock, bank.db:
                        bank.audit('SCHEDULER_ERROR', {'message':'执行失败，事务回滚；稍后重试'})
    scheduler=threading.Thread(target=scheduled_jobs,daemon=True)
    scheduler.start()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def send(self, value, status=200, mime='application/json; charset=utf-8', cookie=None):
            body = json.dumps(value, ensure_ascii=False).encode() if mime.startswith('application/json') else value
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            if cookie:
                self.send_header('Set-Cookie', f'bank_session={cookie}; HttpOnly; SameSite=Strict; Path=/')
            self.end_headers()
            self.wfile.write(body)

        def host_ok(self):
            return self.headers.get('Host') in (f'127.0.0.1:{port}', f'localhost:{port}')

        def session(self):
            try:
                cookie = SimpleCookie(self.headers.get('Cookie', ''))
                sid = cookie['bank_session'].value if 'bank_session' in cookie else None
                if not sid:
                    return None
                digest=hashlib.sha256(sid.encode()).hexdigest()
                with legacy_bank.lock:
                    valid=legacy_bank.db.execute('SELECT 1 FROM browser_sessions WHERE hash=? AND expires>?',(digest,now().isoformat())).fetchone()
                return digest if valid else None
            except Exception:
                return None

        def do_GET(self):
            if not self.host_ok():
                return self.send({'error': '不允许的 Host'}, 403)
            path = urlparse(self.path).path
            if path == '/api/health':
                return self.send({'ok': True, 'mode': 'local-simulation', 'version':'0.4-local','planner':legacy_agent.planner.status()})
            if path.startswith('/api/'):
                if not self.session():
                    return self.send({'error': '请先打开首页以建立本地演示会话。'}, 401)
                bank,agent,sid,identity=accounts.resolve(self.session())
                if path == '/api/state':
                    return self.send({**agent.state(sid),'identity':identity})
                if path == '/api/audit':
                    return self.send(bank.audit_log())
                if path == '/api/audit/checkpoint':
                    log=bank.audit_log()
                    last=log['entries'][0] if log['entries'] else None
                    return self.send({'format':'bank-audit-checkpoint-v1','seq':last['seq'] if last else 0,'hash':last['hash'] if last else '0'*64,'created':now().isoformat(),'note':'本地检查点，需自行离线保管；不等于第三方可信存证。'})
                return self.send({'error': '接口不存在'}, 404)
            assets = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8'), '/p1.js':('p1.js','text/javascript; charset=utf-8'), '/manifest.webmanifest':('manifest.webmanifest','application/manifest+json'), '/sw.js':('sw.js','text/javascript; charset=utf-8'), '/icon.svg':('icon.svg','image/svg+xml')}
            if path not in assets:
                assets['/service-followup.js']=('service-followup.js','text/javascript; charset=utf-8')
                assets['/assistant.css']=('assistant.css','text/css; charset=utf-8')
                assets['/refined.css']=('refined.css','text/css; charset=utf-8')
                for filename in ('p2.js','voice.js','answers.js','reply-reveal.js','voice-input.js','transfer.js','transfer-image.js','business-records.js','compact-assistant.js','wealth-guide.js','wealth-catalog.js','wealth-chat.js','assistant-services.js','related-questions.js','bills-chat.js','bill-charts.js','savings-actions.js','spending-insights.js','subscription-chat.js','redemption-chat.js','insights-privacy.js','workflow-navigation.js','user-profile.js','fund-calendar.js'):
                    assets['/'+filename]=(filename,'text/javascript; charset=utf-8')
            if path not in assets:
                return self.send({'error': '未找到'}, 404)
            cookie = None
            if not self.session():
                cookie = secrets.token_urlsafe(32)
                with legacy_bank.lock,legacy_bank.db:
                    legacy_bank.db.execute('INSERT INTO browser_sessions VALUES(?,?)',(hashlib.sha256(cookie.encode()).hexdigest(),(now()+timedelta(days=7)).isoformat()))
            name, mime = assets[path]
            self.send((ROOT / 'static' / name).read_bytes(), mime=mime, cookie=cookie)

        def do_POST(self):
            # No CORS, allowlisted host/origin, custom request header, strict cookie.
            if not self.host_ok() or self.headers.get('X-Bank-Client') != 'sandbox-ui':
                return self.send({'error': '请求来源验证失败'}, 403)
            origin = self.headers.get('Origin')
            if origin and origin not in (f'http://127.0.0.1:{port}', f'http://localhost:{port}'):
                return self.send({'error': '请求来源验证失败'}, 403)
            sid = self.session()
            if not sid:
                return self.send({'error': '会话已失效，请刷新首页。'}, 401)
            try:
                length = int(self.headers.get('Content-Length', 0))
                path = urlparse(self.path).path
                limit = 5600000 if path == '/api/transfer/ocr' else 8192
                if length < 1 or length > limit:
                    raise BankError('请求大小不合法')
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise BankError('请求必须是 JSON 对象')
                path = urlparse(self.path).path
                if path == '/api/transfer/ocr':
                    # Read-only route: never save image/text in request replay or audit logs.
                    return self.send(recognize_image(body))
                if path.startswith('/api/auth/'):
                    return self.send({'error':'当前仅提供一个演示账户，不支持注册、登录或账户切换。'},404)
                bank,agent,sid,identity=accounts.resolve(sid)
                request_key=self.headers.get('X-Request-ID')
                digest=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
                if request_key and (len(request_key)>80 or not all(c.isalnum() or c in '-_' for c in request_key)):
                    raise BankError('请求编号不合法。')
                # Serialize per-account operations, including replay lookup and recording.
                with bank.lock:
                    return self.business_post(bank,agent,sid,path,body,request_key,digest)
            except (BankError, ValueError, TypeError) as exc:
                self.send({'error': str(exc)}, 400)
            except Exception:
                self.send({'error': '服务异常，请查询账本核实状态后再操作。'}, 500)

        def business_post(self,bank,agent,sid,path,body,request_key,digest):
                if path=='/api/chat':
                    from user_profile import entry as profile_entry
                    with bank.db:profile_reply=profile_entry(bank,sid,body.get('text'))
                    if profile_reply is not None:return self.send(profile_reply)
                if path=='/api/chat/reset':
                    return self.send(bank.clear_conversation(sid))
                replayable=not path.startswith('/api/profile/') and path not in ('/api/challenge','/api/payment-password','/api/account/details','/api/statement','/api/statement/challenge')
                if request_key and replayable:
                    saved=bank.db.execute('SELECT * FROM requests WHERE session=? AND key=?',(sid,request_key)).fetchone()
                    if saved:
                        if saved['digest']!=digest or saved['path']!=path:
                            raise BankError('请求编号已用于不同操作。')
                        result=json.loads(saved['response'])
                        if result.get('profile_stale'):raise BankError('画像已变化，请重新获取理财建议。')
                        if result.get('wealth_advice'):
                            from user_profile import settings
                            if result['wealth_advice'].get('profile_revision',0)!=settings(bank)['revision']:raise BankError('画像已变化，请重新获取理财建议。')
                        if result.get('plan'):
                            result['plan']=bank.public_plan(bank.get_pending(sid,result['plan']['id']))
                        from workflow_navigation import attach
                        result=attach(agent,sid,result)
                        result['message']='重复请求：返回已有结果和当前计划状态，未重复执行业务。'
                        return self.send(result)
                if path == '/api/contacts/add':
                    result = bank.add_recipient(body)
                elif path.startswith('/api/profile/'):
                    from user_profile import view,mutate
                    action=path.rsplit('/',1)[-1]
                    if action=='status':
                        if body:raise BankError('画像查询不接受用户编号或其他字段。')
                        result=view(bank)
                    else:result=mutate(bank,sid,action,body)
                elif path == '/api/account/details':
                    result = bank.account_details(body.get('password'))
                elif path == '/api/statement':
                    result = bank.statement(body.get('start'),body.get('end'),sid,body.get('confirmed'),body.get('code',''),direction=body.get('direction','all'))
                elif path == '/api/statement/challenge':
                    result = bank.statement_challenge(sid,body.get('start'),body.get('end'),direction=body.get('direction','all'))
                elif path == '/api/payment-password':
                    result = bank.change_payment_password(agent,sid,body)
                elif path == '/api/chat':
                    from workflow_navigation import guided
                    with guided():result = agent.chat(sid, body.get('text'), memo=body.get('memo'))
                elif path == '/api/subscriptions/propose-cancel':
                    from subscription_dialogue import propose_cancel
                    result=propose_cancel(bank,agent,sid,body)
                elif path in ('/api/merchants/propose','/api/merchants/check'):
                    from merchant_controls import propose,check
                    result=propose(bank,agent,sid,body) if path.endswith('/propose') else check(bank,sid,body)
                elif path.startswith('/api/savings/'):
                    from savings_actions import transactions, subscriptions, save_reminder, disable_reminder
                    with bank.db:
                        if path=='/api/savings/transactions':result=transactions(bank,sid,body.get('context_id'))
                        elif path=='/api/savings/subscriptions':result=subscriptions(bank,agent,sid,body.get('context_id'))
                        elif path=='/api/savings/reminder':result=save_reminder(bank,sid,body)
                        elif path=='/api/savings/reminder/disable':result=disable_reminder(bank,sid,body)
                        else:raise BankError('省钱分析操作不存在。')
                elif path == '/api/wealth/goal':
                    from assistant_services import goal_plan
                    result=goal_plan(bank,sid,body)
                elif path.startswith('/api/calendar/') or path.startswith('/api/redemption/'):
                    from fund_calendar import query as calendar_query,save_plan,cancel_plan,entry as calendar_entry
                    from redemption_tracking import query as tracking_query,preview
                    with bank.db:
                        if path=='/api/calendar/arrangement':
                            from funding_dialogue import evaluate,result as arrangement_result
                            result=arrangement_result(evaluate(bank,sid,body))
                        elif path=='/api/calendar/propose':
                            from funding_dialogue import propose
                            result=propose(agent,sid,body)
                        elif path=='/api/calendar/query':result=calendar_query(bank,sid,body)
                        elif path=='/api/calendar/plan':result=save_plan(bank,sid,body)
                        elif path=='/api/calendar/cancel-plan':result=cancel_plan(bank,sid,body)
                        elif path=='/api/calendar/message':
                            if set(body)!={'text'}:raise BankError('请仅提交本次文字。')
                            result=calendar_entry(bank,sid,body['text'])
                            if result is None:raise BankError('请明确资金日历需求、金额或用款日期。')
                        elif path=='/api/redemption/tracking':result=tracking_query(bank,sid,body)
                        elif path=='/api/redemption/preview':result=preview(bank,sid,body)
                        else:raise BankError('资金日历操作不存在。')
                elif path in ('/api/portfolio/analysis','/api/travel/budget'):
                    from portfolio_travel import portfolio,travel
                    with bank.db:
                        result=portfolio(bank,sid,body) if path.endswith('/analysis') else travel(bank,sid,body)
                elif path in ('/api/privacy/status','/api/privacy/settings'):
                    from model_privacy import status,save
                    result=save(bank,sid,body) if path.endswith('/settings') else status(bank,sid)
                elif path == '/api/wealth/advice':
                    from wealth_dialogue import advice
                    result=advice(bank,sid,body)
                elif path == '/api/wealth/explain':
                    from wealth_explanation import explain
                    from conversation_router import record
                    if not isinstance(body,dict) or set(body)!={'text'} or not isinstance(body['text'],str) or not 1<=len(body['text'])<=500:raise BankError('请简短说明想比较的产品或问题。')
                    with bank.db:result=record(bank,sid,{'kind':'wealth_explain','basis':'user_clicked_explanation'},explain(bank,sid,body['text']))
                elif path == '/api/wealth/entry':
                    from wealth_dialogue import welcome
                    with bank.db:result=welcome(bank,sid,body)
                elif path == '/api/wealth/advice/propose':
                    from wealth_dialogue import propose
                    result=propose(bank,agent,sid,body)
                elif path == '/api/health-check':
                    from assistant_services import health_check
                    result=health_check(bank,sid,body)
                elif path == '/api/recovery':
                    from assistant_services import recovery_check
                    result=recovery_check(bank,sid,body)
                elif path == '/api/confirm':
                    result = agent.confirm(sid, str(body.get('plan_id', '')), body.get('confirmed'), body.get('code', ''),password=body.get('password'))
                elif path == '/api/challenge':
                    result = bank.challenge(sid, str(body.get('plan_id', '')))
                elif path == '/api/cancel':
                    result = agent.cancel(sid, str(body.get('plan_id', '')))
                elif path == '/api/amend':
                    result = agent.amend(sid, str(body.get('plan_id', '')), body.get('changes'))
                elif path == '/api/assessment':
                    result = bank.assess(body.get('answers'))
                elif path == '/api/assessment/demo':
                    if body.get('demo') is not True:
                        raise BankError('请明确选择评审演示一键测评。')
                    result = bank.assess_demo()
                elif path == '/api/report':
                    from bill_records import browse
                    result = browse(bank,sid,{'start':body.get('start'),'end':body.get('end')})
                elif path == '/api/workflow':
                    result = agent.control(sid,str(body.get('id','')),body.get('action'))
                elif path == '/api/workflow/next':
                    from workflow_navigation import proceed
                    result = proceed(agent,sid,body)
                elif path == '/api/workflow/rollback':
                    from workflow_rollback import rollback
                    result = rollback(agent,sid,str(body.get('id','')),body.get('confirmed'),body.get('token'))
                elif path == '/api/job/cancel':
                    result = bank.cancel_job(sid,str(body.get('id','')))
                elif path == '/api/birthday/cancel':
                    result = bank.cancel_birthday(sid,str(body.get('id','')),body.get('confirmed'))
                elif path in ('/api/reminders/query','/api/reminders/action','/api/support/query','/api/wealth/review','/api/wealth/follow-goal'):
                    from service_followup import reminder_result,reminder_action,support_result,wealth_review,follow_goal
                    if path not in ('/api/reminders/action','/api/wealth/follow-goal') and body:raise BankError('此查询不接受额外字段。')
                    with bank.lock:
                        if path=='/api/reminders/action':result=reminder_action(bank,sid,body)
                        elif path=='/api/reminders/query':result=reminder_result(bank,sid)
                        elif path=='/api/support/query':result=support_result(bank,sid)
                        elif path=='/api/wealth/follow-goal':result=follow_goal(bank,sid,body)
                        else:result=wealth_review(bank,sid)
                elif path == '/api/support/resume':
                    result = agent.resume_ticket(sid,str(body.get('id','')))
                else:
                    return self.send({'error': '接口不存在'}, 404)
                from assistant_services import with_evidence
                result=with_evidence(result,path)
                if (result.get('wealth_advice') or result.get('wealth_welcome')) and 'conversation_route' not in result:
                    from conversation_router import record
                    result=record(bank,sid,{'kind':'wealth_update','basis':'explicit_card_action'},result)
                from workflow_navigation import attach
                result=attach(agent,sid,result,body.get('id') if path=='/api/workflow' else None)
                if not path.startswith('/api/profile/') and not result.get('user_profile') and not result.get('profile_candidate') and path not in ('/api/challenge','/api/account/details','/api/statement','/api/statement/challenge'):
                    with bank.db:
                        if path=='/api/chat':
                            bank.remember(sid,'user',body.get('text'))
                        bank.remember(sid,'assistant',result.get('message'))
                        if request_key and replayable:
                            bank.db.execute('INSERT INTO requests VALUES(?,?,?,?,?)',(sid,request_key,path,digest,json.dumps(result,ensure_ascii=False)))
                self.send(result)

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    print(f'Local: http://127.0.0.1:{port}  |  synthetic banking sandbox', flush=True)
    try:
        server.serve_forever()
    finally:
        stop.set()
        scheduler.join(timeout=3)
        server.server_close()
        accounts.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--database')
    args = parser.parse_args()
    serve(args.port, args.database)


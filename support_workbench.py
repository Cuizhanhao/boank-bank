"""Separate loopback operator console; launched only by a local file owner."""
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from banking import BankError


def tickets(bank):
    with bank.lock:
        items=[]
        for t in bank.db.execute('SELECT id,status,note,created,updated,workflow FROM tickets ORDER BY updated DESC LIMIT 50'):
            item=dict(t)
            c=bank.db.execute('SELECT payload FROM support_context WHERE ticket=?',(t['id'],)).fetchone()
            item['context']=json.loads(c[0]) if c else {'summary':'历史工单未保存独立上下文，请先核对业务。'}
            if t['workflow']:
                w=bank.db.execute('SELECT status,nodes FROM workflows WHERE id=?',(t['workflow'],)).fetchone()
                if w:item['current_workflow']={'status':w['status'],'steps':[{'tool':n['tool'],'status':n['status']} for n in json.loads(w['nodes'])]}
            items.append(item)
        return items


def handler(bank,token,port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,value,status=200,mime='application/json; charset=utf-8'):
            content=json.dumps(value,ensure_ascii=False).encode() if mime.startswith('application/json') else value
            self.send_response(status)
            for key,v in {'Content-Type':mime,'Content-Length':str(len(content)),'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
                          'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}.items():self.send_header(key,v)
            self.end_headers();self.wfile.write(content)
        def host_ok(self):return self.headers.get('Host') in (f'localhost:{port}',f'127.0.0.1:{port}')
        def authorized(self):
            origin=self.headers.get('Origin')
            return self.host_ok() and (not origin or origin in (f'http://localhost:{port}',f'http://127.0.0.1:{port}')) and secrets.compare_digest(self.headers.get('X-Operator-Token','').encode(),token.encode())
        def do_GET(self):
            if not self.host_ok():return self.send({'error':'来源不允许'},403)
            if self.path in ('/','/operator.js','/operator.css'):
                name,mime={'/':('operator.html','text/html'),'/operator.js':('operator.js','text/javascript'),'/operator.css':('operator.css','text/css')}[self.path]
                return self.send((Path(__file__).parent/'static'/name).read_bytes(),mime=mime+'; charset=utf-8')
            if not self.authorized():return self.send({'error':'操作员身份无效，请从本机启动链接打开。'},403)
            if self.path=='/tickets':return self.send({'tickets':tickets(bank)})
            return self.send({'error':'接口不存在'},404)
        def do_POST(self):
            if not self.authorized():return self.send({'error':'操作员身份无效'},403)
            if self.path!='/review':return self.send({'error':'接口不存在'},404)
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=8192:raise BankError('请求过大或为空。')
                body=json.loads(self.rfile.read(size))
                if not isinstance(body,dict) or set(body)!={'id','note'}:raise BankError('只允许提交工单编号与处理意见。')
                bank.review_ticket(body['id'],body['note'])
                return self.send({'message':'处理意见已保存。没有恢复办理、解锁或执行资金操作。'})
            except (ValueError,TypeError,BankError):return self.send({'error':'提交无效，或工单状态已变化，请刷新核对。'},400)
    return Handler


def serve(bank,port=8773):
    token=secrets.token_urlsafe(32)
    server=ThreadingHTTPServer(('127.0.0.1',port),handler(bank,token,port))
    print(f'本机人工工作台：http://127.0.0.1:{port}/#{token}',flush=True)
    print('链接授予本次进程的工单读写权限，请仅给本机操作员。停止服务后失效。',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

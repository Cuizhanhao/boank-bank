"""Local judge setup GUI. Credentials travel through stdin or .env, never argv."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import queue
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlparse
import urllib.request
import webbrowser

ROOT=Path(__file__).resolve().parent
CONFIG_KEYS=('BANK_MODEL_PROVIDER','BANK_MODEL_URL','BANK_MODEL_NAME','BANK_MODEL_KEY')
DEFAULTS=dict(zip(CONFIG_KEYS,('cloud','https://api.deepseek.com/chat/completions','deepseek-flash','')))


class SetupError(Exception):pass


def read_config(root):
    config=dict(DEFAULTS);path=Path(root)/'.env'
    if not path.exists():return config
    if path.is_symlink():raise SetupError('配置文件不能为链接，请检查项目目录。')
    try:
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip() or line.lstrip().startswith('#'):continue
            key,separator,value=line.partition('=');key=key.strip()
            if not separator or key not in CONFIG_KEYS:raise ValueError()
            config[key]=value.strip().strip('\"').strip("'")
    except (OSError,ValueError,UnicodeError):raise SetupError('现有.env格式不正确，请手动核对；没有修改原文件。') from None
    if config['BANK_MODEL_PROVIDER'] not in ('cloud','ollama','rules'):
        raise SetupError('现有配置模式不受支持，请手动核对.env。')
    return config


def validate_config(config):
    if not isinstance(config,dict) or set(config)!=set(CONFIG_KEYS):raise SetupError('模型配置字段不完整。')
    clean={}
    for key,value in config.items():
        if not isinstance(value,str) or len(value)>2048 or any(c in value for c in '\r\n\x00\"\''):
            raise SetupError('配置不能包含换行、引号或控制字符。')
        clean[key]=value.strip()
    provider=clean['BANK_MODEL_PROVIDER']
    if provider not in ('cloud','ollama','rules'):raise SetupError('请选择支持的模型模式。')
    if provider=='rules':
        for key in CONFIG_KEYS[1:]:clean[key]=''
        return clean
    try:
        endpoint=urlparse(clean['BANK_MODEL_URL']);endpoint.port
    except ValueError:raise SetupError('接口地址或端口格式不正确。') from None
    if endpoint.username or endpoint.password or endpoint.query or endpoint.fragment or not endpoint.hostname:
        raise SetupError('接口需为完整地址，不能内嵌密钥、用户名或查询参数。')
    if provider=='cloud' and endpoint.scheme!='https':raise SetupError('云端接口必须使用HTTPS。')
    if provider=='ollama' and (endpoint.scheme!='http' or endpoint.hostname not in ('localhost','127.0.0.1','::1')):
        raise SetupError('Ollama仅允许本机HTTP接口。')
    if provider=='ollama':clean['BANK_MODEL_KEY']=''
    if not clean['BANK_MODEL_NAME'] or any(c.isspace() for c in clean['BANK_MODEL_NAME']):raise SetupError('请填写实际可用的模型名称。')
    if provider=='cloud' and not clean['BANK_MODEL_KEY']:raise SetupError('请填写API Key，或选择离线规则模式。')
    return clean


def save_config(root,config):
    clean=validate_config(config);root=Path(root);target=root/'.env'
    if target.is_symlink():raise SetupError('配置文件不能为链接。')
    temporary=None
    try:
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=root,prefix='.env-',suffix='.tmp',delete=False) as stream:
            temporary=Path(stream.name)
            stream.write('# Local judge setup. Do not publish this file.\n')
            for key in CONFIG_KEYS:stream.write(key+'='+clean[key]+'\n')
            stream.flush();os.fsync(stream.fileno())
        os.chmod(temporary,0o600);os.replace(temporary,target);temporary=None
    except OSError:raise SetupError('无法保存.env，请将项目解压到可写目录；原文件未主动清空。') from None
    finally:
        if temporary is not None and temporary.exists():temporary.unlink()
    return clean


def isolated_env():
    env=dict(os.environ)
    for key in CONFIG_KEYS:env.pop(key,None)
    env['PYTHONIOENCODING']='utf-8'
    return env


def test_model(config,root=ROOT):
    clean=validate_config(config)
    if clean['BANK_MODEL_PROVIDER']=='rules':return '离线规则模式，无需模型连接。'
    try:
        result=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--check-worker'],input=json.dumps(clean),text=True,capture_output=True,encoding='utf-8',errors='replace',timeout=65,cwd=root,env=isolated_env(),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        data=json.loads(result.stdout)
    except subprocess.TimeoutExpired:raise SetupError('模型检测超时，请检查网络和接口。') from None
    except (OSError,ValueError):raise SetupError('模型检测未完成，请检查Python环境。') from None
    if result.returncode or data.get('ok') is not True:
        # Do not trust arbitrary child stdout as an error message.
        code=data.get('reason')
        messages={'config':'模型配置无效。','connection':'模型不可用或输出未通过校验。请核对接口、模型名、密钥权限及API余额。'}
        raise SetupError(messages.get(code,'模型检测失败；没有创建银行业务。'))
    return '模型连接通过：返回了有效查询计划，未执行银行业务。'


def model_worker():
    try:
        config=validate_config(json.loads(sys.stdin.read(16384)))
        os.environ.update(config)
        from planner import Planner
        planner=Planner();nodes,source=planner.plan('查询余额')
        ok=source=='model' and isinstance(nodes,list) and len(nodes)==1 and nodes[0]['tool']=='balance' and nodes[0]['args']=={} and nodes[0]['depends_on']==[]
        print(json.dumps({'ok':ok,'reason':None if ok else 'connection'}));return 0 if ok else 1
    except SetupError:
        print(json.dumps({'ok':False,'reason':'config'}));return 1
    except Exception:
        # Never print credentials, provider response bodies, or exception details.
        print(json.dumps({'ok':False,'reason':'connection'}));return 1


def ensure_judge_data(root):
    root=Path(root);path=root/'data'/'judge-review.sqlite3'
    if path.is_symlink():raise SetupError('评审数据库不能为链接。')
    if path.exists():
        try:
            uri=path.resolve().as_uri()+'?mode=ro'
            with closing(sqlite3.connect(uri,uri=True)) as db:
                if db.execute('PRAGMA quick_check').fetchone()[0]!='ok' or not db.execute('SELECT 1 FROM account WHERE id=1').fetchone():raise ValueError()
        except (sqlite3.Error,ValueError):raise SetupError('已有评审库无法核验，未覆盖。请改用新的解压目录。') from None
        return path,'已复用评审库，保留已有交易、测评及办理记录。'
    from prepare_judge_demo import prepare
    try:prepare(path)
    except Exception:raise SetupError('评审数据初始化失败，未覆盖其他库；请检查目录权限。') from None
    return path,'已初始化100万元、三个月收支和7万元模拟持仓。'


def choose_port(preferred=8765):
    for port in range(preferred,min(preferred+30,65536)):
        with socket.socket() as sock:
            try:sock.bind(('127.0.0.1',port));return port
            except OSError:continue
    raise SetupError('没有找到空闲端口，请关闭不需要的本地服务后重试。')


def start_service(root,config,port=None):
    root=Path(root).resolve();clean=validate_config(config)
    database,note=ensure_judge_data(root)
    port=choose_port() if port is None else port
    logs=root/'logs';logs.mkdir(exist_ok=True)
    with (logs/'judge-server.log').open('ab') as stream:
        process=subprocess.Popen([sys.executable,str(root/'server.py'),'--port',str(port),'--database',str(database)],cwd=root,env=isolated_env(),stdout=stream,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    address=f'http://127.0.0.1:{port}/';deadline=time.monotonic()+12
    while time.monotonic()<deadline:
        if process.poll() is not None:break
        try:
            with urllib.request.urlopen(address+'api/health',timeout=1) as response:health=json.loads(response.read(16384))
            if isinstance(health,dict) and isinstance(health.get('planner'),dict) and health.get('ok') and health.get('mode')=='local-simulation' and health['planner'].get('provider')==clean['BANK_MODEL_PROVIDER'] and process.poll() is None:
                return process,address,note
        except (OSError,ValueError):pass
        time.sleep(.15)
    stop_service(process)
    raise SetupError('启动未通过健康检查。请查看logs/judge-server.log；没有结束其他程序。')


def stop_service(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)


class LauncherLock:
    def __init__(self,root):self.path=Path(root)/'.judge-launch.lock';self.stream=None
    def acquire(self):
        try:self.stream=self.path.open('a+b')
        except OSError:raise SetupError('项目目录不可写，请完整解压到有写权限的目录。') from None
        if self.path.stat().st_size==0:self.stream.write(b'0');self.stream.flush()
        self.stream.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(self.stream.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:self.close();raise SetupError('本目录已有启动器正在运行，请返回原窗口。') from None
        return self
    def close(self):
        if self.stream:self.stream.close();self.stream=None


class JudgeLauncher:
    def __init__(self,window,root=ROOT):
        import tkinter as tk
        from tkinter import ttk, messagebox
        self.tk=tk;self.ttk=ttk;self.messagebox=messagebox;self.window=window;self.root=Path(root);self.events=queue.Queue();self.process=None;self.address=None;self.busy=False
        existing=read_config(root)
        window.title('泊岸客 · 评委快速启动');window.geometry('660x'+str(min(740,max(600,window.winfo_screenheight()-100))));window.minsize(620,560);window.configure(bg='#f7f7f7')
        style=ttk.Style();style.theme_use('clam');style.configure('TFrame',background='#f7f7f7');style.configure('TLabel',background='#f7f7f7',font=('Microsoft YaHei UI',10));style.configure('TButton',font=('Microsoft YaHei UI',10),padding=(12,7));style.configure('TCheckbutton',background='#f7f7f7',font=('Microsoft YaHei UI',9))
        outer=ttk.Frame(window);outer.pack(fill='both',expand=True)
        canvas=tk.Canvas(outer,highlightthickness=0,bg='#f7f7f7');scroll=ttk.Scrollbar(outer,orient='vertical',command=canvas.yview);canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        frame=ttk.Frame(canvas,padding=26);frame.columnconfigure(1,weight=1)
        body=canvas.create_window((0,0),window=frame,anchor='nw')
        frame.bind('<Configure>',lambda event:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda event:canvas.itemconfigure(body,width=event.width))
        canvas.bind('<MouseWheel>',lambda event:canvas.yview_scroll(-int(event.delta/120),'units'))
        ttk.Label(frame,text='泊岸客',font=('Microsoft YaHei UI',23,'bold')).grid(row=0,column=0,columnspan=2,sticky='w')
        ttk.Label(frame,text='配置一次，启动评审环境',foreground='#777').grid(row=1,column=0,columnspan=2,sticky='w',pady=(4,20))
        self.labels={'DeepSeek / 兼容云端接口':'cloud','本机 Ollama':'ollama','离线规则模式':'rules'}
        self.provider=tk.StringVar(value=next(k for k,v in self.labels.items() if v==existing.get('BANK_MODEL_PROVIDER','cloud')))
        self.endpoint=tk.StringVar(value=existing['BANK_MODEL_URL']);self.model=tk.StringVar(value=existing['BANK_MODEL_NAME']);self.key=tk.StringVar(value=existing['BANK_MODEL_KEY'])
        ttk.Label(frame,text='模型模式').grid(row=2,column=0,sticky='w',pady=8)
        self.combo=ttk.Combobox(frame,textvariable=self.provider,values=list(self.labels),state='readonly');self.combo.grid(row=2,column=1,sticky='ew',pady=8);self.combo.bind('<<ComboboxSelected>>',self.provider_changed)
        self.entries=[]
        for row,label,variable in [(3,'接口完整地址',self.endpoint),(4,'模型名称',self.model),(5,'API Key',self.key)]:
            ttk.Label(frame,text=label).grid(row=row,column=0,sticky='w',pady=8)
            entry=ttk.Entry(frame,textvariable=variable,show='●' if row==5 else '');entry.grid(row=row,column=1,sticky='ew',pady=8);self.entries.append(entry)
        self.show_key=tk.BooleanVar(value=False)
        self.reveal=ttk.Checkbutton(frame,text='显示 Key',variable=self.show_key,command=lambda:self.entries[2].configure(show='' if self.show_key.get() else '●'));self.reveal.grid(row=6,column=1,sticky='w')
        ttk.Label(frame,text='Key仅保存到本机.env，不进入日志和提交包。',foreground='#777',font=('Microsoft YaHei UI',9)).grid(row=7,column=0,columnspan=2,sticky='w',pady=(8,4))
        ttk.Label(frame,text='兼容接口请填写完整 /chat/completions 地址及实际可用模型。',foreground='#777',font=('Microsoft YaHei UI',9)).grid(row=8,column=0,columnspan=2,sticky='w')
        self.check_first=tk.BooleanVar(value=True)
        self.check_box=ttk.Checkbutton(frame,text='启动前测试一次模型连接（会产生少量API用量）',variable=self.check_first);self.check_box.grid(row=9,column=0,columnspan=2,sticky='w',pady=(16,6))
        ttk.Label(frame,text='首次自动创建评审库；已有评审库保留并复用。\n若8765被占用，会选择其他空闲端口。',foreground='#777',font=('Microsoft YaHei UI',9)).grid(row=10,column=0,columnspan=2,sticky='w',pady=(4,14))
        buttons=ttk.Frame(frame);buttons.grid(row=11,column=0,columnspan=2,sticky='ew')
        self.test_button=ttk.Button(buttons,text='测试模型连接',command=self.test);self.test_button.pack(side='left')
        self.start_button=ttk.Button(buttons,text='保存配置并启动',command=self.start);self.start_button.pack(side='left',padx=8)
        self.stop_button=ttk.Button(buttons,text='停止服务',command=self.stop,state='disabled');self.stop_button.pack(side='left')
        self.open_button=ttk.Button(frame,text='打开浏览器',command=self.open_browser,state='disabled');self.open_button.grid(row=12,column=0,columnspan=2,sticky='w',pady=(10,0))
        self.status=tk.StringVar(value='准备就绪。填写Key，或选择离线规则模式。')
        ttk.Label(frame,textvariable=self.status,wraplength=540,foreground='#444',justify='left').grid(row=13,column=0,columnspan=2,sticky='ew',pady=(18,8))
        ttk.Label(frame,text='浏览器中验证办理；启动器关闭时将提示停止本次服务。\n演示数据和验证码均为本地模拟。',foreground='#888',font=('Microsoft YaHei UI',9)).grid(row=14,column=0,columnspan=2,sticky='w',pady=(8,0))
        self.update_fields();window.protocol('WM_DELETE_WINDOW',self.close);window.after(100,self.poll)

    def config(self):return validate_config(dict(zip(CONFIG_KEYS,(self.labels[self.provider.get()],self.endpoint.get(),self.model.get(),self.key.get()))))
    def update_fields(self):
        provider=self.labels[self.provider.get()]
        for index,entry in enumerate(self.entries):entry.configure(state='normal' if provider!='rules' and (index!=2 or provider=='cloud') else 'disabled')
        self.reveal.configure(state='normal' if provider=='cloud' else 'disabled')
    def provider_changed(self,event=None):
        if self.labels[self.provider.get()]=='ollama':self.endpoint.set('http://127.0.0.1:11434/api/chat');self.model.set('')
        elif self.labels[self.provider.get()]=='cloud':self.endpoint.set(DEFAULTS['BANK_MODEL_URL']);self.model.set(DEFAULTS['BANK_MODEL_NAME'])
        self.update_fields()
    def execute(self,job):
        if self.busy:return
        self.busy=True;self.test_button.configure(state='disabled');self.start_button.configure(state='disabled');self.combo.configure(state='disabled')
        for entry in self.entries:entry.configure(state='disabled')
        self.reveal.configure(state='disabled');self.check_box.configure(state='disabled')
        def run():
            try:job()
            except SetupError as error:self.events.put(('error',str(error)))
            except Exception:self.events.put(('error','操作未完成。请检查Python环境、目录权限或本地日志；未显示敏感配置。'))
            finally:self.events.put(('done',None))
        threading.Thread(target=run,daemon=True).start()
    def test(self):
        try:config=self.config()
        except SetupError as error:self.messagebox.showerror('检查配置',str(error));return
        self.status.set('正在检查模型连接，尚未保存配置…')
        self.execute(lambda:self.events.put(('status',test_model(config,self.root))))
    def start(self):
        if self.process and self.process.poll() is None:self.open_browser();return
        try:config=self.config()
        except SetupError as error:self.messagebox.showerror('检查配置',str(error));return
        check=self.check_first.get();self.status.set('正在准备评审环境…')
        def job():
            if check and config['BANK_MODEL_PROVIDER']!='rules':
                self.events.put(('status','正在测试模型；测试失败时不替换原配置…'));test_model(config,self.root)
            save_config(self.root,config)
            self.events.put(('status','已保存配置，正在核对演示数据并启动服务…'))
            process,address,note=start_service(self.root,config)
            self.events.put(('started',(process,address,note)))
        self.execute(job)
    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=='status':self.status.set(value)
                elif kind=='started':
                    self.process,self.address,note=value;self.status.set('已启动：'+self.address+'\n'+note);self.open_button.configure(state='normal');self.stop_button.configure(state='normal');self.open_browser()
                elif kind=='error':self.status.set(value);self.messagebox.showerror('操作未完成',value)
                elif kind=='done':
                    self.busy=False;running=self.process is not None and self.process.poll() is None
                    self.start_button.configure(state='normal');self.test_button.configure(state='disabled' if running else 'normal');self.combo.configure(state='disabled' if running else 'readonly')
                    self.start_button.configure(text='再次打开页面' if running else '保存配置并启动')
                    if not running:self.update_fields();self.check_box.configure(state='normal')
        except queue.Empty:pass
        if self.process is not None and self.process.poll() is not None:
            self.process=None;self.open_button.configure(state='disabled');self.stop_button.configure(state='disabled');self.combo.configure(state='readonly');self.test_button.configure(state='normal');self.start_button.configure(text='保存配置并启动');self.update_fields();self.check_box.configure(state='normal');self.status.set('服务已停止；数据和配置保留，可再次启动。')
        self.window.after(100,self.poll)
    def open_browser(self):
        if self.address:
            if not webbrowser.open(self.address):self.status.set('请手动打开：'+self.address)
    def stop(self):
        if self.busy:return
        stop_service(self.process);self.process=None;self.address=None;self.stop_button.configure(state='disabled');self.open_button.configure(state='disabled');self.test_button.configure(state='normal');self.combo.configure(state='readonly');self.start_button.configure(text='保存配置并启动');self.update_fields();self.check_box.configure(state='normal');self.status.set('已停止本工具启动的服务，配置和数据保留。')
    def close(self):
        if self.busy:self.messagebox.showinfo('正在处理','请等待当前操作结束后再关闭。');return
        if self.process and self.process.poll() is None:
            if not self.messagebox.askyesno('退出启动器','退出会停止本工具启动的服务，是否退出？\n也可以最小化窗口，继续使用浏览器。'):return
        stop_service(self.process);self.window.destroy()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--check-worker',action='store_true',help=argparse.SUPPRESS);args=parser.parse_args()
    if args.check_worker:return model_worker()
    import tkinter as tk
    from tkinter import messagebox
    window=tk.Tk();lock=LauncherLock(ROOT)
    try:
        if sys.version_info<(3,11):raise SetupError('请安装Python 3.11或更新版本。')
        lock.acquire();JudgeLauncher(window);window.mainloop()
    except SetupError as error:window.withdraw();messagebox.showerror('泊岸客快速启动',str(error),parent=window);window.destroy();return 1
    finally:lock.close()
    return 0


if __name__=='__main__':raise SystemExit(main())

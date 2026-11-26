"""Extract to a temporary folder, verify hashes, run offline tests and smoke HTTP."""
import argparse
import http.cookiejar
import json
import os
from pathlib import Path, PurePosixPath
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from zipfile import ZipFile


def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('archive',type=Path);parser.add_argument('--output',type=Path,default=Path('reports/release-verification.json'));args=parser.parse_args()
    env=dict(os.environ)
    for key in ('BANK_MODEL_URL','BANK_MODEL_NAME','BANK_MODEL_KEY'):env.pop(key,None)
    env.update(BANK_MODEL_PROVIDER='rules',PYTHONIOENCODING='utf-8')
    with tempfile.TemporaryDirectory(prefix='boanke-release-') as directory:
        with ZipFile(args.archive) as archive:
            for name in archive.namelist():
                path=PurePosixPath(name)
                if '\\' in name or path.is_absolute() or '..' in path.parts or not name.startswith('boanke-bank-agent/'):
                    raise ValueError('Unsafe archive member')
            archive.extractall(directory)
        root=Path(directory)/'boanke-bank-agent'
        def run(command):
            result=subprocess.run(command,cwd=root,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=240)
            if result.returncode:raise RuntimeError(result.stdout+result.stderr)
            return result.stdout
        integrity=json.loads(run([sys.executable,'verify_package.py']))
        if not integrity['ok']:raise RuntimeError('Manifest verification failed')
        run([sys.executable,'scripts/run_checks.py','--output','reports/extracted-verification.json'])
        tests=json.loads((root/'reports/extracted-verification.json').read_text(encoding='utf-8'))
        seed=json.loads(run([sys.executable,'prepare_judge_demo.py','--create-judge-data']))
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        process=subprocess.Popen([sys.executable,'server.py','--port',str(port)],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            base=f'http://127.0.0.1:{port}';deadline=time.monotonic()+12
            client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            while True:
                try:
                    health=json.loads(client.open(base+'/api/health',timeout=2).read());break
                except OSError:
                    if time.monotonic()>deadline or process.poll() is not None:raise RuntimeError('Extracted server did not start')
                    time.sleep(.15)
            page=client.open(base+'/',timeout=5).read().decode('utf-8')
            assert '泊岸客' in page
            request=urllib.request.Request(base+'/api/chat',data=json.dumps({'text':'规则：查询余额'}).encode(),headers={'Content-Type':'application/json','X-Bank-Client':'sandbox-ui','Origin':base})
            balance=json.loads(client.open(request,timeout=5).read())
            # Query response must not create or confirm a financial plan.
            assert not balance.get('plan'),balance
            assert seed['balance_yuan']==1000000
            assert '1,000,000' in balance.get('message','') or '1000000' in balance.get('message',''),balance
        finally:
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
        launcher_code='''from pathlib import Path
import json, urllib.request
from judge_launcher import DEFAULTS, save_config, start_service, stop_service, ensure_judge_data
root=Path.cwd()
config={**DEFAULTS,'BANK_MODEL_PROVIDER':'rules'}
save_config(root,config)
process,address,note=start_service(root,config)
try:
    with urllib.request.urlopen(address+'api/health',timeout=3) as response:
        health=json.loads(response.read())
    assert health['ok'] and health['planner']['provider']=='rules'
finally:
    stop_service(process)
database,reused=ensure_judge_data(root)
assert '复用' in reused
assert process.poll() is not None
print(json.dumps({'configured':True,'dedicated_dataset':database.name,'service_healthy':True,'owned_process_stopped':True,'existing_data_preserved':True}))
'''
        launcher=json.loads(run([sys.executable,'-c',launcher_code]))
        report={'format':'boanke-release-verification-v1','passed':True,'archive':args.archive.name,'manifest':integrity,'extracted_checks':tests,'judge_dataset':seed,'quick_launcher':launcher,'smoke':{'health_reachable':True,'homepage_served':True,'balance_query':True,'financial_confirmation':False}}
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())

"""Offline checks with isolated test data and a compact machine-readable report."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]


def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    if hasattr(sys.stderr,'reconfigure'):sys.stderr.reconfigure(encoding='utf-8',errors='replace')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'reports'/'verification.json')
    args=parser.parse_args()
    if sys.version_info<(3,11):
        print('Python 3.11+ required.',file=sys.stderr);return 1
    node=shutil.which('node')
    if not node:
        print('Node.js 20+ required for frontend verification.',file=sys.stderr);return 1
    version=subprocess.run([node,'--version'],capture_output=True,text=True,check=True).stdout.strip()
    if int(version.lstrip('v').split('.')[0])<20:
        print('Node.js 20+ required.',file=sys.stderr);return 1
    env=dict(os.environ)
    for key in ('BANK_MODEL_URL','BANK_MODEL_NAME','BANK_MODEL_KEY'):env.pop(key,None)
    env.update(BANK_MODEL_PROVIDER='rules',PYTHONIOENCODING='utf-8')
    stages=[]
    def run(name,command):
        started=time.monotonic()
        try:
            result=subprocess.run(command,cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
            output=result.stdout+result.stderr
            print(output,end='' if output.endswith('\n') else '\n')
            backend=re.search(r'Ran (\d+) tests?',output);frontend=re.search(r'(?:ℹ|#) tests (\d+)',output)
            stages.append({'name':name,'passed':result.returncode==0,'returncode':result.returncode,'seconds':round(time.monotonic()-started,3),'tests':int((backend or frontend)[1]) if backend or frontend else None})
        except subprocess.TimeoutExpired:
            print(name+': TIMEOUT');stages.append({'name':name,'passed':False,'returncode':None,'seconds':180,'tests':None})
    run('python-unit-tests',[sys.executable,'-m','unittest','discover','-s','tests','-q'])
    # node --check accepts one file. Capture each, keep only aggregate in the report.
    js=list(sorted((ROOT/'static').glob('*.js')))
    started=time.monotonic();syntax_ok=True
    for path in js:
        result=subprocess.run([node,'--check',str(path)],cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
        if result.returncode:syntax_ok=False;print(path.name+': '+result.stderr)
    print(f'JavaScript syntax: {len(js)} files; '+('PASS' if syntax_ok else 'FAIL'))
    stages.append({'name':'javascript-syntax','passed':syntax_ok,'files':len(js),'seconds':round(time.monotonic()-started,3)})
    tests=[str(path.relative_to(ROOT)) for path in sorted((ROOT/'tests').glob('*.test.js'))]
    run('javascript-unit-tests',[node,'--test',*tests])
    report={'format':'boanke-verification-v1','generated_at':datetime.now(timezone.utc).isoformat(),'scope':'offline rules; isolated databases; no live model or bank','python':platform.python_version(),'node':version,'passed':all(stage['passed'] for stage in stages),'stages':stages}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Verification: '+('PASS' if report['passed'] else 'FAIL'))
    return 0 if report['passed'] else 1


if __name__=='__main__':raise SystemExit(main())

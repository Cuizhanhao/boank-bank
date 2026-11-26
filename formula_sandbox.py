"""Restricted arithmetic DSL, not a general Python-code execution sandbox."""
import json
from pathlib import Path
import subprocess
import sys
import os
import tempfile
from banking import BankError


def calculate(expression):
    if not isinstance(expression,str) or not 1<=len(expression)<=256:
        raise BankError('公式长度须为1至256字符。')
    try:
        with tempfile.TemporaryDirectory(prefix='poan-formula-') as directory:
            # Isolated Python excludes our source folder: bootstrap only a fixed trusted worker.
            worker=Path(__file__).with_name('formula_worker.py').resolve()
            env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR')}
            result=subprocess.run([sys.executable,'-I','-S',str(worker)],input=json.dumps({'expression':expression}),text=True,capture_output=True,timeout=2,cwd=directory,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        output=json.loads(result.stdout)
        if result.returncode or 'error' in output:
            raise ValueError()
        return output['value']
    except (subprocess.TimeoutExpired,OSError,ValueError,KeyError):
        raise BankError('公式被拒绝：仅允许有限长度的数字、括号及 + - * /，不允许名称、函数、属性或代码。') from None

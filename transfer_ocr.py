"""Local, read-only OCR. Images and recognized account numbers are not persisted."""
import base64
import binascii
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import unicodedata
from decimal import Decimal, InvalidOperation
from banking import BankError

MAX_IMAGE_BYTES = 4 * 1024 * 1024
_slots = threading.BoundedSemaphore(1)


def extract_fields(lines):
    lines = [unicodedata.normalize('NFKC', str(s)).strip() for s in lines][:300]
    accounts, amounts, names = [], [], []
    def add(target, value, source):
        if value and not any(x['value'] == value for x in target) and len(target) < 20:
            target.append({'value': value, 'source': source[:160]})
    for i, line in enumerate(lines):
        compact = re.sub(r'\s+', '', line)
        # Require recipient labels; never infer from an arbitrary long number or payer.
        if re.search(r'收款(?:人|方)?(?:账号|账户|卡号)|收款卡号|转入账号', compact):
            value = re.split(r'收款(?:人|方)?(?:账号|账户|卡号)|收款卡号|转入账号', compact, maxsplit=1)[1]
            if not re.search(r'[0-9*×•]', value) and i+1 < len(lines):
                value = re.sub(r'\s+', '', lines[i+1])
            match = re.search(r'(?<!\d)([0-9*×•]{4,32})(?!\d)', value)
            if match:
                add(accounts, match[1], line)
        if re.search(r'收款人(?:姓名|户名)?[:：]|收款方[:：]|收款户名[:：]', compact):
            match = re.search(r'(?:收款人(?:姓名|户名)?|收款方|收款户名)[:：]([\u4e00-\u9fffA-Za-z·]{2,20})', compact)
            if match:
                add(names, match[1], line)
        # Only labeled transfer amounts. Ignore balance, fees, timestamps and IDs.
        if re.search(r'^(?:转账金额|交易金额|付款金额|收款金额|金额)[:：]?', compact):
            value = re.sub(r'^(?:转账金额|交易金额|付款金额|收款金额|金额)[:：]?', '', compact)
            if not value and i+1 < len(lines):
                value = re.sub(r'\s+', '', lines[i+1])
            match = re.fullmatch(r'(?:人民币|CNY|RMB|[¥￥])?([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)(?:元|CNY|RMB)?', value, re.I)
            if match:
                try:
                    number = Decimal(match[1].replace(',', ''))
                    if 0 < number <= 1000000:
                        add(amounts, format(number, '.2f'), line)
                except InvalidOperation:
                    pass
    return {'accounts': accounts, 'amounts': amounts, 'names': names,
            'text': '\n'.join(lines)[:16000], 'requires_review': True,
            'receipt_warning': '回执图片不证明到账；再次转账可能造成重复付款。'}


def recognize_image(body):
    encoded = body.get('image')
    if not isinstance(encoded, str) or len(encoded) > (MAX_IMAGE_BYTES * 4 // 3 + 4):
        raise BankError('图片不得超过4MB。')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise BankError('图片编码无效。') from None
    if not raw or len(raw) > MAX_IMAGE_BYTES or not (raw.startswith(b'\x89PNG\r\n\x1a\n') or raw.startswith(b'\xff\xd8\xff')):
        raise BankError('仅支持PNG或JPEG图片，最大4MB。')
    if os.name != 'nt':
        raise BankError('当前主机不支持Windows本地OCR，请手动填写。')
    if not _slots.acquire(blocking=False):
        raise BankError('图片识别正在使用中，请稍后重试。')
    try:
        executable = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
        result = subprocess.run([executable, '-NoProfile', '-NonInteractive', '-File', str(Path(__file__).with_name('ocr_windows.ps1'))],
                                input=encoded, encoding='utf-8', capture_output=True, timeout=25,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            raise BankError('无法识别图片，请使用清晰的PNG/JPEG截图（边长≤4096），或手动填写。')
        data = json.loads(result.stdout)
        fields = extract_fields(data['lines'])
        return {**fields, 'engine': 'Windows本地OCR', 'message': '识别完成，请逐项核对；尚未创建转账。'}
    except (subprocess.TimeoutExpired, OSError, ValueError, KeyError):
        raise BankError('本地图片识别不可用或超时，请重试或手动填写。') from None
    finally:
        _slots.release()

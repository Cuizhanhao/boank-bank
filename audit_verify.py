"""Independent read-only verifier; optional separately retained checkpoint."""
import argparse
import hashlib
import json
from pathlib import Path
from banking import dumps


def verify(document,checkpoint=None):
    rows=sorted(document['entries'],key=lambda r:r['seq'])
    previous='0'*64
    for index,row in enumerate(rows,1):
        # Export has structured detail, while the stored chain hashes canonical JSON.
        digest=hashlib.sha256(dumps([row['at'],row['event'],dumps(row['detail']),previous]).encode()).hexdigest()
        if row['seq']!=index or row['previous']!=previous or row['hash']!=digest:
            return False
        previous=digest
    if checkpoint:
        if checkpoint.get('format')!='bank-audit-checkpoint-v1':
            return False
        seq=checkpoint.get('seq')
        if type(seq) is not int or seq<0 or seq>len(rows):
            return False
        if checkpoint.get('hash')!=('0'*64 if seq==0 else rows[seq-1]['hash']):
            return False
    return True


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='校验导出的审计链与可选离线检查点；不提供可信时间戳或第三方签名')
    parser.add_argument('audit',type=Path)
    parser.add_argument('--checkpoint',type=Path)
    args=parser.parse_args()
    try:
        valid=verify(json.loads(args.audit.read_text(encoding='utf-8')),json.loads(args.checkpoint.read_text(encoding='utf-8')) if args.checkpoint else None)
    except (ValueError,KeyError,TypeError,OSError):
        valid=False
    print('PASS: audit chain/checkpoint consistent' if valid else 'FAIL: audit data or checkpoint mismatch')
    raise SystemExit(0 if valid else 1)

"""Bank execution boundary. Only the transactional local adapter is enabled.

Remote systems require durable reconciliation/outbox + bank authorization integration;
they must not be substituted into the SQLite transaction by changing a URL.
"""
import hashlib
import json
from typing import Protocol
from banking import BankError, dumps, now

SCHEMA='''CREATE TABLE IF NOT EXISTS adapter_receipts(request_id TEXT PRIMARY KEY,digest TEXT NOT NULL,result TEXT NOT NULL,created TEXT NOT NULL);'''


class BankAdapter(Protocol):
    mode: str
    def execute(self, payload: dict, request_id: str) -> dict: ...


class LocalBankAdapter:
    mode='local-simulation'

    def __init__(self,bank,executor):
        self.bank=bank;self.executor=executor

    def execute(self,payload,request_id):
        if not isinstance(request_id,str) or not request_id:raise BankError('业务请求编号缺失。')
        bank=self.bank;digest=hashlib.sha256(dumps(payload).encode()).hexdigest()
        with bank.lock:
            # All calls happen under the caller's authorized transaction or scheduler.
            # Savepoint also rolls back a malformed local receipt and its ledger writes.
            bank.db.execute('SAVEPOINT adapter_execution')
            try:
                row=bank.db.execute('SELECT * FROM adapter_receipts WHERE request_id=?',(request_id,)).fetchone()
                if row:
                    if row['digest']!=digest:raise BankError('同一业务编号的参数发生变化，请核对原业务。')
                    result=json.loads(row['result'])
                else:
                    result=self.executor(payload,request_id)
                    if not isinstance(result,dict) or not isinstance(result.get('summary'),str) or not result['summary']:
                        raise BankError('本地业务回执不完整，变更已回滚。')
                    bank.db.execute('INSERT INTO adapter_receipts VALUES(?,?,?,?)',(request_id,digest,dumps(result),now().isoformat()))
                    bank.audit('BANK_ADAPTER_EXECUTED',{'request_id':request_id,'kind':payload['kind'],'mode':self.mode,'external_bank':False})
                bank.db.execute('RELEASE adapter_execution');return result
            except Exception:
                bank.db.execute('ROLLBACK TO adapter_execution');bank.db.execute('RELEASE adapter_execution');raise


def create_adapter(bank,executor,mode='local-simulation'):
    if mode!='local-simulation':raise BankError('真实银行适配器尚未接入，不能启用或模拟真实银行成功。')
    return LocalBankAdapter(bank,executor)

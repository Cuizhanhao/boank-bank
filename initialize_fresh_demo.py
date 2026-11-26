"""Initialize a NEW data directory only; never reset an existing database."""
from pathlib import Path
import json
from bank_p1 import ProductBank
from banking import now
from accounts import Accounts
from bank_p1 import ProductAgent

root=Path(__file__).resolve().parent
target=root/'data'/'bank.sqlite3'
if target.exists():
    raise SystemExit('Refusing to overwrite an existing database.')
target.parent.mkdir(exist_ok=True)
bank=ProductBank(str(target))
with bank.lock,bank.db:
    bank.db.execute('DELETE FROM ledger')
    bank.db.execute('DELETE FROM audit')
    bank.db.execute("DELETE FROM sqlite_sequence WHERE name='audit'")
    bank.db.execute('UPDATE account SET balance=100000000,risk=0,failures=0,locked=0 WHERE id=1')
    bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',
                    ('opening',now().isoformat(),'opening','期初余额','期初',100000000))
    bank.audit('SANDBOX_INITIALIZED',{'balance':100000000,'mode':'fresh-local-demo'})
accounts=Accounts(target,bank,ProductAgent(bank))
assert accounts.db.execute('SELECT COUNT(*) FROM users').fetchone()[0]==0
assert bank.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
assert bank.account()['balance']==100000000
for table in ('plans','workflows','jobs','messages','tickets','recipients','holdings','birthdays','agent_memory'):
    assert bank.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]==0,table
assert bank.db.execute("SELECT COUNT(*) FROM ledger WHERE kind!='opening'").fetchone()[0]==0
assert bank.db.execute('SELECT SUM(amount) FROM ledger').fetchone()[0]==100000000
print(json.dumps({'balance_yuan':1000000,'business_transactions':0,'users':0,
                  'contacts':len(bank.CONTACTS),'subscriptions':2,'cards':1}))
accounts.close()

"""Explicit destructive reset of the single public demo ledger; no backups."""
import argparse
import sqlite3
from pathlib import Path
from datetime import timedelta
from bank_p1 import ProductBank
from banking import now


def reset(path):
    path=Path(path).resolve(strict=True)
    bank=ProductBank(str(path))
    bank.db.execute('PRAGMA secure_delete=ON')
    tables=[r[0] for r in bank.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    with bank.db:
        for table in tables:
            bank.db.execute('DELETE FROM "'+table.replace('"','""')+'"')
        bank.db.execute('DELETE FROM sqlite_sequence')
    bank.db.close()
    bank=ProductBank(str(path))
    clock=now()
    entries=[('新月工资','收入',2200000),('青禾生活超市','购物',-26840),('城市轨道出行','交通',-1600),('周末简餐','餐饮',-18600),('云盘会员','订阅',-1800),('视频会员','订阅',-2000)]
    balance=100000000
    with bank.db:
        bank.db.execute('DELETE FROM ledger')
        bank.db.execute('DELETE FROM audit')
        bank.db.execute('UPDATE account SET balance=?,risk=0,failures=0,locked=0 WHERE id=1',(balance,))
        opening=balance-sum(e[2] for e in entries)
        bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',('new-opening',(clock-timedelta(days=7)).isoformat(),'opening','新演示期初余额','期初',opening))
        for i,(name,category,amount) in enumerate(entries):
            bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',(f'new-demo-{i+1}',(clock-timedelta(days=6-i)).isoformat(),'income' if amount>0 else 'expense',name,category,amount))
        bank.db.execute("UPDATE cards SET name='储蓄卡 •6819',status='active',spending_limit=500000 WHERE id='card1'")
        bank.db.executemany('INSERT INTO demo_contacts VALUES(?,?,?,?,?)',[
            ('c1','周宁','13900001001','3168','房东'),
            ('c2','陈越','13900001002','5297','同事'),
            ('c3','林悦','13900001003','7406','爱人')])
        bank.db.execute("UPDATE subscriptions SET amount=1800,next_due=? WHERE id='sub1'",((clock+timedelta(days=10)).date().isoformat(),))
        bank.db.execute("UPDATE subscriptions SET amount=2000,next_due=? WHERE id='sub2'",((clock+timedelta(days=15)).date().isoformat(),))
        bank.audit('SANDBOX_CREATED',{'mode':'new synthetic dataset','balance':balance,'old_data_deleted':True,'backup_created':False})
        assert bank.db.execute('SELECT sum(amount) FROM ledger').fetchone()[0]==balance
    bank.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    bank.db.close()
    verify=ProductBank(str(path))
    assert [c['name'] for c in verify.CONTACTS]==['周宁','陈越','林悦']
    assert verify.account_details('000000')['card_number'].endswith('6819')
    for table in ('plans','workflows','jobs','messages','requests','holdings','risk_assessment','recipients'):
        assert verify.db.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
    verify.db.close()
    print('新演示数据已创建并核验；无备份。余额100万元，3位收款人，6条交易样本。')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--delete-all-demo-data',action='store_true')
    args=parser.parse_args()
    if not args.delete_all_demo_data:parser.error('必须显式确认 --delete-all-demo-data；运行前停止服务')
    reset(Path(__file__).parent/'data'/'bank.sqlite3')

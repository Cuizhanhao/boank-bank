"""Create a fresh demo dataset only. Refuses to overwrite any existing database."""
import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from add_demo_expenses import sample_rows
from bank_p1 import ProductBank
from banking import now, TZ


def prepare(path, clock=None):
    path=Path(path)
    if path.exists():
        raise ValueError('目标数据库已存在；本脚本不覆盖数据。')
    path.parent.mkdir(parents=True,exist_ok=True)
    clock=clock or now()
    bank=ProductBank(str(path))
    rows=list(sample_rows(clock.date()))
    months=sorted({r[1][:7] for r in rows})
    for month in months:
        for day,name,category,amount in [(5,'模拟·泊岸科技工资','收入',2200000),(12,'云盘会员','订阅',1500),(20,'视频会员','订阅',2500)]:
            amount=amount if category=='收入' else -amount
            rows.append((f'judge-{month}-{day}',month+f'-{day:02d}T09:00:00+08:00','income' if amount>0 else 'expense',name,category,amount,None))
    current=[('模拟·泊岸科技工资','收入',2200000),('模拟·江湾房租','生活缴费',-320000),('模拟·数码设备购置','购物',-1280000),('云盘会员','订阅',-1800),('视频会员','订阅',-2500),('模拟·青禾超市','购物',-26840),('模拟·午餐','餐饮',-3800),('模拟·地铁出行','交通',-600)]
    for index,(name,category,amount) in enumerate(current):
        day=max(1,clock.day-(len(current)-1-index))
        at=clock.replace(day=day,hour=0,minute=0,second=0,microsecond=0)
        rows.append((f'judge-current-{index}',at.isoformat(),'income' if amount>0 else 'expense',name,category,amount,None))
    bought=clock-timedelta(days=65)
    for product,amount in [('p1',2000000),('p2',5000000)]:
        name=next(p['name'] for p in bank.PRODUCTS if p['id']==product)
        rows.append(('judge-position-'+product,bought.isoformat(),'invest',name,'理财',-amount,None))
    balance=100000000
    opening_at=datetime.fromisoformat(months[0]+'-01T00:00:00+08:00')-timedelta(seconds=1)
    with bank.db:
        bank.db.execute('DELETE FROM ledger')
        bank.db.execute('DELETE FROM audit')
        bank.db.execute("DELETE FROM sqlite_sequence WHERE name='audit'")
        bank.db.execute('UPDATE account SET balance=?,risk=0,failures=0,locked=0 WHERE id=1',(balance,))
        bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',('judge-opening',opening_at.isoformat(),'opening','演示模拟期初资金','期初',balance-sum(r[5] for r in rows)))
        bank.db.executemany('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',rows)
        # Explicit evidence links, never infer a protocol merely from its display name.
        for month in months:
            for day,sid in [(12,'sub1'),(20,'sub2')]:
                bank.db.execute('INSERT INTO subscription_charge_links VALUES(?,?,?)',(f'judge-{month}-{day}',sid,'merchant-'+sid))
        for index,sid in [(3,'sub1'),(4,'sub2')]:
            bank.db.execute('INSERT INTO subscription_charge_links VALUES(?,?,?)',(f'judge-current-{index}',sid,'merchant-'+sid))
        bank.db.executemany('INSERT INTO demo_contacts VALUES(?,?,?,?,?)',[
            ('c1','沈知远','13900002001','2681','房东'),
            ('c2','许安然','13900002002','3952','同事'),
            ('c3','顾清禾','13900002003','6173','爱人'),
            ('c4','陆明','13900002004','8246','新联系人')])
        bank.db.execute("UPDATE cards SET name='储蓄卡 •9068',spending_limit=500000,status='active' WHERE id='card1'")
        for sid,amount,days in [('sub1',1800,3),('sub2',2500,7)]:
            bank.db.execute('UPDATE subscriptions SET amount=?,next_due=?,status=? WHERE id=?',(amount,(clock+timedelta(days=days)).date().isoformat(),'active',sid))
        for product,amount,days in [('p1',2000000,0),('p2',5000000,30)]:
            bank.db.execute('INSERT INTO holdings VALUES(?,?)',(product,amount))
            bank.db.execute('INSERT INTO position_unlock VALUES(?,?)',(product,(bought+timedelta(days=days)).isoformat()))
        bank.audit('JUDGE_DATASET_INITIALIZED',{'synthetic':True,'version':'judge-20261030-merchant-controls','balance_fen':balance,'history_months':months,'seeded_holdings_fen':7000000,'seeded_holdings_not_real_purchases':True,'backup_created':False})
        assert bank.db.execute('SELECT SUM(amount) FROM ledger').fetchone()[0]==balance
        for table in ('plans','workflows','jobs','messages','requests','risk_assessment','recipients','tickets','browser_sessions'):
            assert bank.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]==0,table
    summary={'balance_yuan':balance/100,'holdings_yuan':70000,'contacts':4,'transactions':len(rows),'history_months':months,'assessment':'未测评','pending_tasks':0,'backup_created':False}
    bank.db.close()
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--create-demo-data','--create-judge-data',dest='create_judge_data',action='store_true')
    parser.add_argument('--database',type=Path,default=Path(__file__).resolve().parent/'data'/'bank.sqlite3',help='New database path; existing files are never overwritten.')
    args=parser.parse_args()
    if not args.create_judge_data:parser.error('需要 --create-demo-data')
    print(json.dumps(prepare(args.database),ensure_ascii=False,indent=2))

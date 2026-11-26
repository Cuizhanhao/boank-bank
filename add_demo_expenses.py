"""Append deterministic historical demo expenses; never execute real payments.

Default is preview. --apply updates only the existing public demo database.
Opening adjustments offset imported history, preserving current balance.
"""
import argparse
import json
from pathlib import Path
from datetime import datetime
from bank_p1 import ProductBank
from banking import now, TZ
from assistant_services import cashflow_context


def sample_rows(today):
    samples=[(1,'房租缴费','生活缴费',280000),(2,'工作日简餐','餐饮',3800),
             (3,'城市地铁','交通',1200),(4,'生鲜超市','购物',23680),
             (6,'早餐与咖啡','餐饮',2800),(7,'水电燃气缴费','生活缴费',18600),
             (9,'周末聚餐','餐饮',19800),(10,'图书购买','购物',8600),
             (12,'公交地铁','交通',1200),(13,'工作午餐','餐饮',4500),
             (15,'手机通信费','生活缴费',9900),(16,'日用补给','购物',15900),
             (18,'网约车出行','交通',4600),(19,'晚餐','餐饮',6800),
             (21,'电影观影','娱乐',8800),(22,'水果采购','购物',7600),
             (24,'周末简餐','餐饮',12800),(25,'运动场馆','娱乐',6000),
             (27,'日用品采购','购物',18900),(28,'公交充值','交通',10000)]
    for offset in (3,2,1):
        index=today.year*12+today.month-1-offset
        year,month=index//12,index%12+1
        for seq,(day,name,category,amount) in enumerate(samples):
            # Mild monthly variation, except fixed rent/phone bills.
            varied=amount+(3-offset)*100 if seq not in (0,10) else amount
            at=datetime(year,month,day,12,0,tzinfo=TZ).isoformat()
            yield (f'demo-expense-v1-{year}-{month:02d}-{seq:02d}',at,'expense','模拟·'+name,category,-varied,None)


def append_history(bank,today,apply=False):
    rows=list(sample_rows(today));missing=[]
    for row in rows:
        existing=bank.db.execute('SELECT * FROM ledger WHERE id=?',(row[0],)).fetchone()
        if existing is not None and tuple(existing)!=row:raise ValueError('样本标识已存在但内容不同，停止导入。')
        if existing is None:missing.append(row)
    before=bank.db.execute('SELECT balance FROM account WHERE id=1').fetchone()[0]
    total_before=bank.db.execute('SELECT COALESCE(SUM(amount),0) FROM ledger').fetchone()[0]
    monthly={}
    for row in rows:monthly[row[1][:7]]=monthly.get(row[1][:7],0)-row[5]
    if apply and missing:
        with bank.db:
            bank.db.executemany('INSERT INTO ledger VALUES(?,?,?,?,?,?,?)',missing)
            # An explicit opening adjustment is not income or spending.
            for month in sorted({row[1][:7] for row in missing}):
                amount=-sum(row[5] for row in missing if row[1][:7]==month)
                key='demo-opening-v1-'+month
                old=bank.db.execute('SELECT 1 FROM ledger WHERE id=?',(key,)).fetchone()
                if old:raise ValueError('发现不完整的历史导入，请人工核验，未继续写入。')
                bank.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',
                    (key,month+'-01T00:00:00+08:00','opening','模拟历史补录期初调整','期初',amount))
            bank.audit('DEMO_EXPENSE_HISTORY_ADDED',{'records':len(missing),'months':monthly,'balance_unchanged':True,'opening_adjustment_fen':-sum(r[5] for r in missing)})
            assert bank.db.execute('SELECT balance FROM account WHERE id=1').fetchone()[0]==before
            assert bank.db.execute('SELECT SUM(amount) FROM ledger').fetchone()[0]==total_before
    return {'applied':apply,'new_expenses':len(missing),'months_yuan':{m:v/100 for m,v in monthly.items()},
            'balance_yuan':before/100,'balance_unchanged':True,'cashflow':cashflow_context(bank) if apply else None}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    path=Path(__file__).resolve().parent/'data'/'bank.sqlite3'
    if not path.is_file():raise SystemExit('演示数据库不存在；不创建新账户。')
    bank=ProductBank(str(path))
    try:print(json.dumps(append_history(bank,now().date(),args.apply),ensure_ascii=False,indent=2))
    finally:bank.db.close()

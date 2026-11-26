"""Local operator console. Cannot approve funds, clear locks or alter account data."""
import argparse
from pathlib import Path
from bank_p1 import ProductBank


def main():
    parser=argparse.ArgumentParser(description='本机工单处理；需要目标账本文件的系统访问权限，非银行客服')
    parser.add_argument('--database',type=Path,required=True)
    parser.add_argument('action',choices=['list','review','serve'])
    parser.add_argument('--port',type=int,default=8773)
    parser.add_argument('--ticket')
    parser.add_argument('--note')
    args=parser.parse_args()
    if not args.database.is_file():
        parser.error('目标账本不存在，不能自动创建客服账本。')
    bank=ProductBank(str(args.database))
    try:
        if args.action=='serve':
            from support_workbench import serve
            serve(bank,args.port)
        elif args.action=='review':
            bank.review_ticket(args.ticket,args.note)
            print('已保存处理意见；未执行资金操作或解除安全锁定。用户需自行刷新并重新授权。')
        else:
            for row in bank.db.execute('SELECT id,status,note,updated FROM tickets ORDER BY updated DESC'):
                print(dict(row))
    finally:
        bank.db.close()


if __name__=='__main__':
    main()

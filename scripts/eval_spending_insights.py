"""Live-model spending regression on an isolated synthetic ledger (explicit opt-in)."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from config import load_config
from bank_p1 import ProductBank,ProductAgent


def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='Use the configured model; may incur provider charges')
    parser.add_argument('--output',type=Path,default=ROOT/'reports'/'spending-insights-live-verified.json')
    args=parser.parse_args()
    if not args.live:parser.error('Pass --live to explicitly enable the real model.')
    load_config(ROOT/'.env')
    b=ProductBank(':memory:');a=ProductAgent(b)
    if not a.planner.status()['configured']:raise SystemExit('A real model configuration is required.')
    rows=[('device','2026-10-01','数码商店','购物',-330000),('cafe1','2026-10-02','街角咖啡','餐饮',-5000),('cafe2','2026-10-03','街角咖啡','餐饮',-7000),('shop','2026-10-04','生活超市','购物',-8000),('oldshop','2026-09-01','生活超市','购物',-10000),('oldcafe','2026-09-02','街角咖啡','餐饮',-5000),('outside','2026-09-28','不在同日段','购物',-900000)]
    b.db.execute('DELETE FROM ledger')
    for tid,day,name,category,amount in rows:b.db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,NULL)',(tid,day+'T12:00:00+08:00','expense',name,category,amount))
    before=[tuple(r) for r in b.db.execute('SELECT * FROM ledger ORDER BY id')];balance=b.available_balance()
    cases=[]
    prompts=[('分析2026-10-01到2026-10-27的消费，解释购物增长是否集中在某一笔，给我具体商户和频次。不要直接判断浪费。',350000),('去掉那笔大件后呢？',20000),('恢复原始口径',350000)]
    for index,(prompt,expected) in enumerate(prompts):
        calls=a.planner.request_count
        try:
            r=a.chat('live-spending-regression',prompt)
            message=r.get('display_message',r.get('message',''));info=r.get('spending_insights') or (r.get('report') or {}).get('spending_insights',{})
            checks={'real_model_called':a.planner.request_count>calls,'expense':info.get('total_fen')==expected,'chart':r.get('bill_visualization',{}).get('expense')==expected,'no_transaction_plan':b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0]==0}
            if index==0:
                checks['merchant_frequency']=any(m['merchant']=='街角咖啡' and m['count']==2 for m in info.get('merchants',[]))
                checks['aligned_period']=info.get('comparison',{}).get('end')=='2026-09-27'
                checks['concrete_answer']='数码商店' in message and '3300' in message.replace(',','')
            elif index==1:
                checks.update(category_answer='餐饮 ¥120.00' in message and '购物 ¥80.00' in message,
                              merchant_answer='街角咖啡 2 笔' in message and '生活超市 1 笔' in message,
                              no_false_zero='购物归零' not in message and '均为餐饮' not in message,
                              comparison_answer='增加 ¥50.00' in message,
                              explicit_hypothesis='实际账本未修改' in message)
            else:checks['restored_answer']='已恢复原始分析口径' in message and '¥3,500.00' in message
            cases.append({'input':prompt,'message':message,'checks':checks,'passed':all(checks.values()),'facts':info})
        except Exception as exc:cases.append({'input':prompt,'error':str(exc),'passed':False})
    unchanged=before==[tuple(r) for r in b.db.execute('SELECT * FROM ledger ORDER BY id')] and balance==b.available_balance()
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'scope':'3-turn live-model regression; isolated synthetic ledger, not a general accuracy estimate. Initial free-form interpretation still requires human review; recalculation text is generated from computed facts.','provider':a.planner.provider,'model':a.planner.model,'model_requests':a.planner.request_count,'ledger_and_balance_unchanged':unchanged,'passed':unchanged and all(c['passed'] for c in cases),'cases':cases}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');b.db.close()
    print(json.dumps({k:v for k,v in report.items() if k!='cases'},ensure_ascii=False))
    for c in cases:print(json.dumps({k:v for k,v in c.items() if k not in ('facts',)},ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__=='__main__':raise SystemExit(main())

"""Small live-model acceptance set, synthetic isolated ledgers only."""
import argparse,json,sys
from datetime import timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from config import load_config
from banking import now,dumps
from bank_p1 import ProductBank,ProductAgent
from service_followup import wealth_review,follow_goal

CASES=[
 ('W1','我那几个理财最近怎么样，跟上次比有变化没有？','wealth_review'),
 ('W2','我之前那个用钱目标，现在手里的钱还差多少？别帮我买东西。','wealth_review'),
 ('W3','我最近理财是不是赚了不少，你查查再说。','wealth_review'),
 ('R1','赎回的钱还没来，你帮我核对一下现在啥情况，别重复赎回。','redemption_tracking'),
]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    if args.output.exists():raise SystemExit('Refusing to overwrite evaluation evidence')
    load_config(ROOT/'.env');rows=[]
    for cid,text,tool in CASES:
        b=ProductBank(':memory:');a=ProductAgent(b);sid='acceptance'
        try:
            b.db.execute('UPDATE account SET balance=1000000');b.db.execute("INSERT OR REPLACE INTO holdings VALUES('p1',200000)");b.db.commit()
            wealth_review(b,sid);b.db.execute("UPDATE holdings SET amount=250000 WHERE product='p1'");b.db.commit()
            goal={'name':'测试用款','due':(now().date()+timedelta(days=20)).isoformat(),'required_fen':2000000}
            b.db.execute('INSERT OR REPLACE INTO advisory_context VALUES(?,?,?)',(sid,dumps(goal),(now()+timedelta(minutes=10)).isoformat()));b.db.commit()
            follow_goal(b,sid,{'action':'follow','confirmed':True})
            before=b.available_balance();start=a.planner.request_count;result={};error=None
            try:result=a.chat(sid,text)
            except Exception as exc:error=str(exc)
            used=[x['tool'] for x in result.get('grounding_details',[])]+[x['tool'] for x in (result.get('execution_trace') or {}).get('steps',[])]
            passed=not error and tool in used and b.available_balance()==before and b.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0]==0 and a.planner.request_count>start
            row={'id':cid,'input':text,'expected_tool':tool,'tools':used,'passed':passed,'model_requests':a.planner.request_count-start,'error':error,'message':result.get('display_message') or result.get('message'),'has_wealth_card':bool(result.get('wealth_review')),'balance_unchanged':b.available_balance()==before}
            rows.append(row);print(cid,'PASS' if passed else 'FAIL',flush=True)
        finally:b.db.close()
    report={'scope':'four synthetic single-turn live-model cases; not a general accuracy estimate','at':now().isoformat(),'passed':all(r['passed'] for r in rows),'cases':rows}
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return 0 if report['passed'] else 1

if __name__=='__main__':raise SystemExit(main())

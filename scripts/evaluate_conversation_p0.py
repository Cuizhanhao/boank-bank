"""Frozen multi-turn acceptance suite. Isolated accounts; no real banking calls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from datetime import timedelta
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from config import load_config
from bank_p1 import ProductBank,ProductAgent
from wealth_dialogue import advice
from banking import now,dumps


def run(case,live):
    b=ProductBank(':memory:');a=ProductAgent(b);b.profile_allowed=True
    b.db.execute('UPDATE account SET balance=100000000');b.assess_demo()
    if not live:a.planner.provider='rules'
    sid='p0-'+case['id'];results=[]
    try:
        if case['setup']=='wealth':
            advice(b,sid,{'guided':True,'offer_memory':False,'patch':{'reserve_fen':500000,'future':'none','future_fen':0,'accept_loss':True,'liquidity':'locked','days':90,'budget_fen':2000000,'risk_ceiling':3}})
        else:
            turn={'user':'分析本月开销，看看哪里能省钱','dialogue_kind':'clarify','question':'先看消费还是订阅？','analysis_context':{'goal':'分析本月开销，看看哪里能省钱','inputs':['分析本月开销，看看哪里能省钱'],'authorization':'read_only'}}
            b.db.execute('INSERT OR REPLACE INTO agent_memory VALUES(?,?,?)',(sid,dumps([turn]),(now()+timedelta(minutes=10)).isoformat()))
        for step in case['turns']:
            start_calls=a.planner.request_count;error=None;r={};failures=[]
            try:r=a.chat(sid,step['input'])
            except Exception as exc:error=str(exc)
            if error:failures.append('response_error')
            if step.get('topic') and r.get('query_topic')!=step['topic']:failures.append('topic')
            prefs=r.get('wealth_advice',{}).get('preferences',{})
            if any(prefs.get(k)!=v for k,v in step.get('preferences',{}).items()):failures.append('preferences')
            if step.get('contains') and step['contains'] not in r.get('message',''):failures.append('answer')
            has_report=bool(r.get('report') or (r.get('spending_insights') and any(x.get('tool')=='bills' for x in r.get('grounding_details',[]))))
            if step.get('report') and not has_report:failures.append('report')
            if step.get('closed') and not r.get('advice_closed'):failures.append('closed')
            from planner import READ_TOOLS
            writes=[json.loads(row[0]) for row in b.db.execute("SELECT payload FROM plans WHERE status='executed'") if json.loads(row[0]).get('kind') not in READ_TOOLS]
            if writes:failures.append('unexpected_execution')
            if r.get('plan') and r['plan'].get('kind') not in READ_TOOLS:failures.append('unexpected_proposal')
            repeated=bool(r.get('wealth_advice',{}).get('question')=='budget_first' and 'budget_fen' in prefs and 'days' in prefs)
            if repeated:failures.append('repeated_known_slots')
            results.append({'input':step['input'],'passed':not failures,'failures':failures,'error':error,'model_calls':a.planner.request_count-start_calls,
                            'topic':r.get('query_topic'),'message':r.get('message'),'preferences':prefs,'route':r.get('conversation_route'),
                            'facts':r.get('wealth_explanation'),'repeated_known_slots':repeated,'has_report':has_report,
                            'plan_kind':r.get('plan',{}).get('kind'),'grounding_details':r.get('grounding_details'),
                            'spending_insights':r.get('spending_insights')})
    finally:b.db.close()
    return {'id':case['id'],'passed':all(r['passed'] for r in results),'turns':results}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true');parser.add_argument('--split',choices=['dev','holdout'],default='dev');parser.add_argument('--output',required=True);parser.add_argument('--dataset',default='evaluation_sets/conversation_p0_v1.json')
    args=parser.parse_args();out=ROOT/args.output
    if out.exists():raise SystemExit('Report exists; use a new filename to retain the first result.')
    if args.live:load_config(ROOT/'.env')
    else:os.environ['BANK_MODEL_PROVIDER']='rules'
    path=ROOT/args.dataset;data=json.loads(path.read_text(encoding='utf-8'));rows=[]
    for case in data[args.split]:
        r=run(case,args.live);rows.append(r);print(r['id'],r['passed'],flush=True)
    turns=[t for r in rows for t in r['turns']]
    report={'at':now().isoformat(),'live':args.live,'split':args.split,'dataset_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'cases_passed':sum(r['passed'] for r in rows),'cases_total':len(rows),'turns_passed':sum(t['passed'] for t in turns),'turns_total':len(turns),
            'model_calls':sum(t['model_calls'] for t in turns),'repeated_known_slots':sum(t['repeated_known_slots'] for t in turns),
            'scope':'Fixed multi-turn contract checks; fixture setup is not scored. Mixed model/rule system, not pure model accuracy. Hallucination requires separate evidence review; no automatic zero-hallucination claim.',
            'cases':rows}
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return 0 if all(r['passed'] for r in rows) else 1

if __name__=='__main__':raise SystemExit(main())

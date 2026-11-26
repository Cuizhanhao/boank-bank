"""Live model smoke evaluation in a disposable in-memory bank; never main data."""
import json
import os
from pathlib import Path
import sys
import time
from datetime import timedelta

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from config import load_config
from banking import now
from bank_p1 import ProductBank,ProductAgent
from funding_dialogue import read


def main():
    load_config(ROOT/'.env')
    bank=ProductBank(':memory:');agent=ProductAgent(bank);sid='funding-live-isolated'
    if not agent.planner.status()['configured']:raise RuntimeError('No configured live model')
    bank.db.execute('UPDATE account SET balance=500000')
    for product,amount in [('p1',1000000),('p2',2000000)]:
        bank.db.execute('INSERT OR REPLACE INTO holdings VALUES(?,?)',(product,amount))
        bank.db.execute('INSERT OR REPLACE INTO position_unlock VALUES(?,?)',(product,(now()-timedelta(days=60)).isoformat()))
    report={'scope':'real model; isolated in-memory simulation; no real bank','provider':agent.planner.provider,'model':agent.planner.model,'at':now().isoformat(),'turns':[]}
    cases=[('goal','下个月15号要交8000元房租，另外留5000元生活费，帮我安排一下。'),('amend','如果提前三天要用呢？长期的那笔先别动。'),('select','选第一个，赎回缺的部分。')]
    for name,text in cases:
        started=time.monotonic()
        try:
            output=agent.chat(sid,text);case=read(bank,sid) or {};data=output.get('funding_advice') or case.get('advice',{})
            expected=(data.get('goal',{}).get('need_fen')==800000 and data.get('goal',{}).get('reserve_fen')==500000 and data.get('gap_fen')==800000)
            if name=='amend':expected=expected and data['goal'].get('protect_term') is True and len(data['options'])==1 and data['options'][0]['product']=='p1'
            if name=='select':expected=output.get('plan',{}).get('kind')=='redeem' and output['plan']['amount']==800000 and output['plan']['status']=='pending'
            report['turns'].append({'name':name,'input':text,'passed':bool(expected),'seconds':round(time.monotonic()-started,2),'message':output.get('message'),'goal':data.get('goal'),'gap_fen':data.get('gap_fen'),'option_products':[o['product'] for o in data.get('options',[])],'model_requests':len(output.get('model_data_usage',{}).get('requests',[])),'trace':output.get('execution_trace')})
            print(name+': '+('PASS' if expected else 'FAIL'),flush=True)
            if not expected:break
        except Exception as exc:
            report['turns'].append({'name':name,'input':text,'passed':False,'error':str(exc),'seconds':round(time.monotonic()-started,2)});print(name+': FAIL '+str(exc),flush=True);break
    if len(report['turns'])==3 and all(t['passed'] for t in report['turns']):
        pid=read(bank,sid)['proposal']['id'];code=bank.challenge(sid,pid)['demo_code'];agent.confirm(sid,pid,True,code)
        try:
            started=time.monotonic();output=agent.chat(sid,'这笔赎回现在到账了吗？');rows=output.get('redemption_tracking',{}).get('items',[])
            report['turns'].append({'name':'tracking','input':'这笔赎回现在到账了吗？','passed':len(rows)==1 and rows[0]['state']=='processing','message':output.get('message'),'seconds':round(time.monotonic()-started,2),'model_requests':len(output.get('model_data_usage',{}).get('requests',[]))})
        except Exception as exc:report['turns'].append({'name':'tracking','passed':False,'error':str(exc)})
    report['no_cash_credit_before_settlement']=bank.account()['balance']==500000
    report['job_count']=bank.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]
    report['passed']=len(report['turns'])==4 and all(t['passed'] for t in report['turns']) and report['no_cash_credit_before_settlement'] and report['job_count']==1
    path=ROOT/'reports'/'funding-dialogue-live.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');bank.db.close()
    print('Report: '+str(path),flush=True)
    return 0 if report['passed'] else 1


if __name__=='__main__':raise SystemExit(main())

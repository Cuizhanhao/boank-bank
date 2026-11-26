"""Explicit live model smoke test, synthetic in-memory data only; never confirms writes."""
import argparse
import json
from pathlib import Path
from config import load_config
from bank_p1 import ProductBank
from agent import Agent
from banking import BankError


def run():
    load_config(Path(__file__).resolve().parent/'.env')
    bank=ProductBank(':memory:')
    agent=Agent(bank)
    if not agent.planner.status()['configured']:
        bank.db.close();raise BankError('请先配置模型。')
    checks=[]
    def ask(session,text):
        try:return agent.chat(session,text)
        except BankError:
            checks.append({'case':session+'_response_validation','passed':False,'status':agent.planner.last_status})
            return {'message':''}
    try:
        r=ask('query','银行卡限额多少')
        checks.append({'case':'limit_query','passed':'模拟交易限额' in r['message'] and 'plan' not in r})
        r=ask('transfer','给房东转钱')
        checks.append({'case':'specific_clarification','passed':r.get('dialogue')=='clarify' and 'plan' not in r})
        r=ask('transfer','500元')
        checks.append({'case':'followup_amount','passed':r.get('plan',{}).get('amount')==50000 and r.get('plan',{}).get('target')=='c1'})
        r=ask('transfer','银行卡限额多少')
        checks.append({'case':'query_while_pending','passed':'原待办保留' in r['message'] and 'plan' not in r})
        r=ask('explain','你能帮我做什么？')
        checks.append({'case':'explanation','passed':r.get('dialogue')=='explain' and 'plan' not in r})
        with bank.db:bank.db.execute("UPDATE cards SET status='lost' WHERE id='card1'")
        r=ask('unlock','取消挂失')
        checks.append({'case':'unlock_lost_card','passed':r.get('plan',{}).get('kind')=='card_unlock' and r['plan']['level']=='red'})
        checks.append({'case':'no_write_executed','passed':bank.daily()==0 and bank.db.execute("SELECT COUNT(*) FROM plans WHERE status='executed'").fetchone()[0]==0})
        return checks
    finally:bank.db.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='Send six synthetic prompts to configured model; API usage may incur charges.')
    args=parser.parse_args()
    if not args.live:parser.error('需显式传入 --live；不会读取用户银行数据库。')
    try:
        result=run();print(json.dumps(result,ensure_ascii=False));raise SystemExit(0 if all(x['passed'] for x in result) else 1)
    except BankError as exc:
        print(json.dumps({'ok':False,'message':str(exc)},ensure_ascii=False));raise SystemExit(1)

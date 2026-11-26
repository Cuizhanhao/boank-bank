"""Small live smoke evaluation on isolated synthetic accounts, never confirms writes."""
import json
from pathlib import Path
from config import load_config
from agent import Agent
from bank_v2 import ServiceBank
from planner import Planner


def run():
    load_config(Path(__file__).parent/'.env')
    results=[]
    for text,expected in [('先查可用余额，把其中的十分之一转给房东','transfer'),
                          ('请先查询近三个月消费和已确认的用款目标，再告诉我安排闲钱还缺什么条件','clarify')]:
        bank=ServiceBank(':memory:');planner=Planner();agent=Agent(bank,planner)
        before=bank.available_balance()
        try:
            if planner.provider=='rules':raise RuntimeError('未配置真实模型')
            response=agent.chat('loop-eval',text)
            trace=response.get('execution_trace') or {};plan=response.get('plan') or {}
            tools=[s['tool'] for s in trace.get('steps',[])]
            correct=(plan.get('kind')=='transfer' and plan.get('amount')==before//10 and plan.get('status')=='pending') if expected=='transfer' else (not plan and 'cashflow_query' in tools and 'goal_context' in tools and response.get('dialogue') in ('clarify','explain'))
            results.append({'prompt':text,'passed':correct and bank.available_balance()==before,'model_calls':planner.request_count,'tools':tools,'dialogue':response.get('dialogue'),'message':response['message']})
        except Exception as exc:
            results.append({'prompt':text,'passed':False,'error':str(exc)})
        finally:bank.db.close()
    return {'scope':'两例真实模型冒烟验证，不代表泛化准确率；独立内存账户，无交易确认','results':results}


if __name__=='__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(run(),ensure_ascii=False,indent=2))

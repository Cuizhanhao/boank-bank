"""Grounded local read-only analysis, including a bounded period follow-up."""
import json
import re
from datetime import timedelta
from banking import now,dumps
from planner import period,RELATIVE_PERIOD,simple_bill_query
from savings_actions import is_savings_request
from intent_conditions import readonly_analysis_request
from spending_insights import enrich,facts,apply_view
from answer_grounding import fallback

MARKER='待补充消费分析：'


def analyze(agent,session,text):
    if re.search(r'转账|转给|申购|赎回|购买|买入|挂失|取消订阅|修改|验证码|密码',text):return None
    bank=agent.bank
    with bank.lock,bank.db:
        row=bank.db.execute('SELECT payload FROM dialogue_context WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
        memory=json.loads(row[0]) if row else []
        previous=memory[0][len(MARKER):] if memory and memory[0].startswith(MARKER) else None
        follow=bool(previous and re.fullmatch(r'(?:就|先|先看|看看|看|只看)?(?:消费|支出|账单|'+RELATIVE_PERIOD+r')(?:呢|吧|的)?[。？?]?',text))
        intent=is_savings_request(text) or (readonly_analysis_request(text) and not simple_bill_query(text)) or bool(re.search(r'钱都花(?:到)?哪(?:儿|里)|吃饭花了多少',text))
        if not intent and not follow:
            if previous:bank.db.execute('DELETE FROM dialogue_context WHERE session=?',(session,))
            return None
        request=previous+' '+text if follow else text
        if not re.search(RELATIVE_PERIOD,request):
            bank.db.execute('INSERT OR REPLACE INTO dialogue_context VALUES(?,?,?)',(session,dumps([MARKER+request]),(now()+timedelta(minutes=10)).isoformat()))
            return {'message':'希望查看哪段时间的消费？可以选择今天、本周、本月或上个月。','dialogue':'clarify'}
        bounds=period(request)
        if bounds['end']>now().date().isoformat() and bounds['start']<=now().date().isoformat():bounds['end']=now().date().isoformat()
        result=agent.tool(session,'bills',bounds);report=result['report']
        if re.search(r'吃饭|饭钱|餐饮',request) and re.search(r'花了多少|花费|支出|只看|仅看',request):
            report=apply_view(bank,report,{'categories':['餐饮'],'excluded_ids':[],'kind':'category_filter'})
            result['report']=report
        enrich(bank,report);result['message']=fallback([{'tool':'bills','facts':facts(report)}])
        if report.get('analysis_view',{}).get('categories'):
            largest=report['spending_insights']['largest_purchases'][:3]
            result['message']='餐饮已记录消费 **¥'+f"{report['expense']/100:,.2f}"+'**。\n'+'\n'.join(f"- {p['date']} {p['merchant']}：¥{p['amount_fen']/100:,.2f}。" for p in largest)+'\n仅统计已有记录，不据此判断浪费。'
        result['execution_trace']={'planner_source':'local-grounded-analysis','status':'completed','steps':[{'id':'n1','tool':'bills','status':'done'}],'next_action':'继续核对消费或调整分析范围'}
        bank.db.execute('DELETE FROM dialogue_context WHERE session=?',(session,))
        return result

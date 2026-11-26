"""Readonly, catalog-grounded explanations of the current wealth shortlist."""
import re
from datetime import timedelta
from banking import BankError, dumps, now
from wealth_dialogue import advice, read_draft


def explain(bank,session,text):
    old=read_draft(bank,session)
    if not old:return {'message':'还没有可承接的理财方案。先告诉我预算和大概多久不用，我们再比较。','dialogue':'clarify','query_topic':'wealth_explanation'}
    fresh=advice(bank,session,{'offer_memory':False},persist=False)['wealth_advice']
    products=list(bank.PRODUCTS)
    mentioned=sorted([p for p in products if p['name'] in text],key=lambda p:text.index(p['name']))
    prior=old.get('focused_products',[])
    if not mentioned and re.search(r'后面那个|后者|第二(?:个|款)',text) and len(prior)>=2:mentioned=[p for p in products if p['id']==prior[-1]]
    elif not mentioned and re.search(r'前面那个|前者|第一(?:个|款)',text) and prior:mentioned=[p for p in products if p['id']==prior[0]]
    elif not mentioned and re.search(r'这款|那款|它|这个产品',text):
        if len(prior)==1:mentioned=[p for p in products if p['id']==prior[0]]
        else:return {'message':'你指哪一款？选一下产品名称，我会沿用刚才的预算和期限。','dialogue':'clarify','query_topic':'wealth_explanation','clarification_options':[p['name'] for p in products if p['id'] in [m['id'] for m in fresh['matches']]][:3]}
    selected=mentioned or [p for p in products if p['id'] in [m['id'] for m in fresh['matches']]]
    if not selected:return {'message':'当前还没有满足条件的产品。可以先补齐用款条件，或查看不匹配原因。','query_topic':'wealth_explanation'}
    exclusions={p['id']:p['reasons'] for p in fresh['excluded']}
    matches={p['id']:p['reasons'] for p in fresh['matches']}
    lines=[];facts=[]
    if re.search(r'保证|保本|稳赚',text):lines.append('这些模拟理财产品不保本，也不保证赚钱；成立以来年化收益率不能预测未来收益。')
    else:lines.append('按刚才的预算、期限和风险条件，重新核对如下：')
    for p in selected[:3]:
        perf=p.get('performance');reasons=exclusions.get(p['id']) or matches.get(p['id'])
        if not reasons:reasons=['通过当前硬性条件筛选，但本次只展示按风险和持有期排序的前三款；不是收益排名']
        line=f"**{p['name']} · R{p['risk']}**："+'；'.join(reasons)+'。'
        if perf:line+=f"成立以来年化 {float(perf['annualized_percent']):+.2f}%（虚构演示，统计截至{perf['end']}）。"
        line+=f"最低持有{p['holding_days']}天，模拟赎回等待{p['settlement_days']}个自然日；{p['fee_note']}。"
        earliest=(now().date()+timedelta(days=p['holding_days']+p['settlement_days'])).isoformat()
        if re.search(r'多久|什么时候|到账|拿回|用钱',text):line+=f'若今天申购、达到最低持有期即赎回，按本地模拟规则最早预计{earliest}到账；不是已提交或已到账，真实银行工作日规则未接入。'
        lines.append(line)
        facts.append({**p,'match_reasons':reasons,'excluded':p['id'] in exclusions,'hypothetical_earliest_date':earliest})
    if fresh['question']:lines.append('方案仍有待核对条件，当前解释不代表可以购买。')
    lines.append('可以继续问“为什么不是另一款”，或直接调整预算、期限。没有创建申购或赎回。')
    old['focused_products']=[p['id'] for p in selected[:3]];old['focused']=True
    bank.db.execute('UPDATE wealth_dialogue SET payload=? WHERE session=?',(dumps(old),session))
    bank.audit('WEALTH_EXPLAINED',{'session':session,'products':old['focused_products'],'source':'product_catalog_and_current_conditions','authorization':'none'})
    return {'message':'\n'.join(lines),'query_topic':'wealth_explanation','hide_related_questions':True,
            'wealth_explanation':{'products':facts,'preferences':fresh['preferences'],'observed_at':now().isoformat(),'simulated':True}}

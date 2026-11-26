"""Render monetary facts from typed observations, never from model arithmetic.

Models may cite [[M1]] references; literal currency claims in explanations are
replaced with a bounded fact-based answer. This is not a proof of all semantics.
"""
import re
from banking import money


def money_references(observations):
    refs={}
    def add(label,value):
        if type(value) is int and len(refs)<50:
            refs['M'+str(len(refs)+1)]={'label':label,'fen':value,'display':label+' ¥'+money(value)}
    for item in observations or []:
        facts=item.get('facts',{});tool=item['tool']
        if tool=='bills':
            add('本期已记录消费',facts.get('expense'))
            for category,value in facts.get('categories',{}).items():add(category+'合计',value)
            details=facts.get('spending_insights') or {}
            for p in details.get('largest_purchases',[]):add(p['date']+' '+p['merchant'],p['amount_fen'])
            for m in details.get('merchants',[]):add(m['merchant']+'合计',m['amount_fen'])
            previous=details.get('comparison') or {};add('对比期间已记录消费',previous.get('expense'));add('与对比期间差额',previous.get('change'))
        elif tool=='funding_options':
            for k,label in [('available_fen','当前可用现金'),('gap_fen','不依赖预计收入的缺口'),('reference_gap_fen','含预计收入的参考缺口')]:add(label,facts.get(k))
            for k,label in [('need_fen','本次用款'),('reserve_fen','另外保留的备用金')]:add(label,facts.get('goal',{}).get(k))
            for o in facts.get('options',[]):add(o['id']+' '+o['name']+'备选赎回金额',o['amount_fen'])
        elif tool=='redemption_tracking':
            for r in facts.get('items',[]):add(r['name']+'申请本金',r['amount_fen']);add(r['name']+'已核验入账',r['credited_fen'])
        elif tool=='wealth_review':
            for k,label in [('principal_fen','当前持仓本金'),('available_fen','当前可用现金'),('principal_change_fen','较首次跟进的本金变化')]:add(label,facts.get(k))
            for k,label in [('required_fen','目标金额'),('shortfall_fen','目标现金参考缺口')]:add(label,(facts.get('goal') or {}).get(k))
        elif tool=='balance':add('当前可用余额',facts.get('available_fen'))
        elif tool=='products':
            for p in facts.get('products',[]):add(p['name']+'起购金额',p.get('min'))
        elif tool=='holdings_query':
            for p in facts.get('holdings',[]):add(p['name']+'持仓本金',p.get('amount_fen'))
        elif tool=='cashflow_query':
            for k,label in [('expense_fen','近期已记录消费'),('available_fen','当前可用余额'),('monthly_reference_fen','月均消费参考')]:add(label,facts.get(k))
    return refs


def fallback(observations):
    review=next((o['facts'] for o in reversed(observations) if o['tool']=='wealth_review'),None)
    if review is not None:
        message='当前持仓本金 ¥'+money(review['principal_fen'])+'。'
        message+='已建立首次跟进基线，暂不能比较历史变化。' if review.get('first_observation') else '较首次跟进的本金变化 ¥'+money(review['principal_change_fen'])+'。'
        if review.get('goal'):message+='目标现金参考缺口 ¥'+money(review['goal']['shortfall_fen'])+'，尚未为目标专门预留。'
        else:message+='暂无有效的已确认目标。'
        return message+'本金变化不是投资盈亏，没有实时净值，无法核算实际赚亏。可在下方继续核对持仓或用款安排。'
    funding=next((o['facts'] for o in reversed(observations) if o['tool']=='funding_options'),None)
    if funding:
        if funding.get('missing'):return '已查询当前资金和持仓，需补充本次用款条件；尚未创建资金业务。'
        return '当前可用现金 ¥'+money(funding['available_fen'])+'；本次用款 ¥'+money(funding['goal']['need_fen'])+'，另保留备用金 ¥'+money(funding['goal']['reserve_fen'])+'。保守口径缺口 ¥'+money(funding['gap_fen'])+'。请核对下方路径；预计到账不是可用现金，未提交赎回。'
    track=next((o['facts'] for o in reversed(observations) if o['tool']=='redemption_tracking'),None)
    if track is not None:return '；'.join(r['name']+'：'+r['status_label'] for r in track.get('items',[])) or '当前没有已受理的赎回记录，未创建新业务。'
    bill=next((o['facts'] for o in reversed(observations) if o['tool']=='bills'),None)
    if bill:
        details=bill.get('spending_insights') or {};top=details.get('largest_purchases') or []
        lines=['本期已记录消费 **¥'+money(bill['expense'])+'**。先核对用途，再决定哪些支出可以调整。']
        if top:
            p=top[0];lines.append('1. **核对较大消费**：'+p['date']+' '+p['merchant']+'，¥'+money(p['amount_fen'])+'。请先确认是否计划内支出，单笔记录不能证明是一次性或浪费。')
        subscriptions=bill.get('categories',{}).get('订阅')
        if subscriptions:
            lines.append('2. **核对订阅使用情况**：已记录订阅支出 ¥'+money(subscriptions)+'，可以查看是否仍在使用，再选择保留或申请取消；当前没有取消。')
        else:lines.append('2. **复核日常预算**：结合实际用途检查可选支出，房租、餐饮和交通不能仅凭分类就认定为浪费。')
        lines.append('提示：数据完整性尚未确认，实际账本未修改。')
        return '\n'.join(lines)
    products=next((o['facts'].get('products',[]) for o in reversed(observations) if o['tool']=='products'),[])
    if products:
        return '\n'.join('**'+p['name']+'**：风险 R'+str(p['risk'])+'，持有期 '+str(p.get('holding_days','待核对'))+' 天，模拟结算 '+str(p.get('settlement_days','待核对'))+' 天；'+p.get('fee_note','费用资料待核对')+'。'+('成立以来年化 '+p['performance']['annualized_percent']+'%（虚构演示，截至'+p['performance']['end']+'）。' if p.get('performance') else '') for p in products[:3])+'\n具体以当前产品规则为准，不承诺保本或收益。'
    return '请核对下方工具查询依据。现有事实不足以可靠引用这项金额，没有办理资金业务。'


def render(message,observations):
    if not observations:return message,False
    if any(o['tool']=='wealth_review' for o in observations):
        review=next(o['facts'] for o in reversed(observations) if o['tool']=='wealth_review')
        percentages=[float(v) for v in re.findall(r'(?<![\d.])([+-]?\d+(?:\.\d+)?)\s*[%％]',message)]
        goal=review.get('goal') or {}
        if any(value!=goal.get('percent') for value in percentages):return fallback(observations),True
        # No NAV/P&L feed is present. Reject unsupported positive profit claims.
        for claim in re.finditer(r'盈利|亏损|赚了|亏了|赚到|收益率|回报率',message):
            if not re.search(r'不|无|未|不能|无法|没有|缺少',message[max(0,claim.start()-16):claim.start()]):return fallback(observations),True
    if any(o['tool']=='bills' for o in observations):
        bill=next(o['facts'] for o in reversed(observations) if o['tool']=='bills')
        coverage=(bill.get('spending_insights') or {}).get('coverage',{})
        actual_days=(coverage.get('analysis') or coverage.get('current') or {}).get('days_with_records')
        for claim in re.finditer(r'([零一二两三四五六七八九十百\d]+)\s*(?:个)?(?:天|日)(?:有)?(?:消费)?记录',message):
            raw=claim[1]
            if raw.isdigit():count=int(raw)
            else:
                count=0;digit=0
                for char in raw:
                    if char in '十百':count+=(digit or 1)*({'十':10,'百':100}[char]);digit=0
                    else:digit={'零':0,'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}[char]
                count+=digit
            if actual_days is None or count!=actual_days:return fallback(observations),True
        for claim in re.finditer(r'(?:是|属于|属|为)(?:日常采买|必要(?:消费|开支)|非必要(?:消费|开支)|浪费)',message):
            qualifier=message[max(0,claim.start()-14):claim.start()]
            if not re.search(r'可能|不能|不代表|无法|是否|核实|核对',qualifier):return fallback(observations),True
    products=next((o['facts'].get('products',[]) for o in reversed(observations) if o['tool']=='products'),[])
    if products:
        percentages={round(float(p['performance']['annualized_percent']),2) for p in products if p.get('performance')}
        rates=[float(v) for v in re.findall(r'(?<![\d.])([+-]?\d+(?:\.\d+)?)\s*[%％]',message)]
        if any(round(v,2) not in percentages for v in rates) or (rates and not re.search(r'虚构|模拟|演示',message)):
            return fallback(observations),True
    refs=money_references(observations)
    tokens=re.findall(r'\[\[(M\d+)\]\]',message)
    without=re.sub(r'\[\[M\d+\]\]','',message)
    literal=re.search(r'[¥￥]\s*[-+]?\d|[-+]?\d[\d,.]*(?:万|千)?\s*(?:元|块)|[零一二两三四五六七八九十百千万]+(?:元|块)',without)
    literal=literal or re.search(r'(?:金额|费用|支出|消费|本金|房租|预算|备用金|工资|会员费|余额)(?:是|为|共|合计|约|从|到|降到|调整到|增加至|减少至|[:：\s])*\d[\d,.]*(?![%笔天月])',without)
    if literal or any(t not in refs for t in tokens):return fallback(observations),True
    def replace(m):
        ref=refs[m[1]];label=re.sub(r'^\d{4}-\d{2}-\d{2}\s*','',ref['label']).replace('模拟·','').removesuffix('合计')
        preceding=message[max(0,m.start()-25):m.start()]
        repeated=label in preceding or (label=='本期已记录消费' and re.search(r'本(?:期|月).*消费$',preceding))
        funding_label=re.fullmatch(r'F[123] (.+)备选赎回金额',label)
        if funding_label and funding_label[1] in preceding:repeated=True
        if label=='另外保留的备用金' and re.search(r'(?:保留|预留|留).*(?:备用金|生活费)',preceding):repeated=True
        if label=='较首次跟进的本金变化' and re.search(r'变化|增加|减少|首次跟进',preceding):repeated=True
        if label=='目标现金参考缺口' and re.search(r'缺口|还差',preceding):repeated=True
        if label=='目标金额' and re.search(r'目标|备足|需要',preceding):repeated=True
        if label.endswith('已核验入账') and '已核验入账' in preceding:repeated=True
        # The monetary value is always formatted here, even when the prose
        # already provides its entity name. No model digits are accepted.
        return '¥'+money(ref['fen']) if repeated else ref['display']
    return re.sub(r'\[\[(M\d+)\]\]',replace,message),False

"""Deterministic spending evidence and session-bound, read-only what-if views."""
import calendar
from copy import deepcopy
from datetime import date, timedelta
import hashlib
import json
import re
from banking import BankError, dumps, now


def reference(row):
    return 'E-'+hashlib.sha256(str(row['id']).encode()).hexdigest()[:12]


def safe_name(value):
    return re.sub(r'\d{6,}','[已脱敏]',re.sub(r'[\x00-\x1f]',' ',str(value)))[:60]


def comparison_period(start,end):
    lo,hi=date.fromisoformat(start),date.fromisoformat(end)
    if lo.day==1 and lo.year==hi.year and lo.month==hi.month:
        month=lo.year*12+lo.month-2;year,number=month//12,month%12+1
        if year<1:raise BankError('日期过早，无法比较。')
        last=calendar.monthrange(year,number)[1]
        full=hi.day==calendar.monthrange(hi.year,hi.month)[1]
        return date(year,number,1),date(year,number,last if full else min(hi.day,last)),'previous_calendar_month' if full else 'previous_month_same_days'
    count=(hi-lo).days+1
    try:return lo-timedelta(days=count),lo-timedelta(days=1),'previous_equal_days'
    except OverflowError:raise BankError('日期过早，无法比较。') from None


def coverage(rows,start,end):
    days=sorted({r['at'][:10] for r in rows});expected=(date.fromisoformat(end)-date.fromisoformat(start)).days+1
    return {'record_count':len(rows),'days_with_records':len(days),'calendar_days':expected,
            'first_record':days[0] if days else None,'last_record':days[-1] if days else None,
            'completeness':'unverified','note':'有记录天数不是完整率。没有消费记录可能是未消费，也可能是未导入；不含其他银行、现金及未记录开支。'}


def enrich(bank,report,categories=None):
    rows=[r for r in report['transactions'] if r['kind']=='expense' and r['amount']<0]
    previous_start,previous_end,kind=comparison_period(report['start'],report['end'])
    prior=[dict(r) for r in bank.db.execute("SELECT * FROM ledger WHERE kind='expense' AND amount<0 AND substr(at,1,10) BETWEEN ? AND ? ORDER BY at",(previous_start.isoformat(),previous_end.isoformat()))]
    if categories:prior=[r for r in prior if r['category'] in categories]
    current_total=sum(-r['amount'] for r in rows);previous_total=sum(-r['amount'] for r in prior)
    def group(data,key):
        result={}
        for row in data:result.setdefault(row[key],[]).append(row)
        return result
    by_category=group(rows,'category');previous_category=group(prior,'category')
    by_merchant=group(rows,'name');previous_merchant=group(prior,'name')
    compare={'start':previous_start.isoformat(),'end':previous_end.isoformat(),'kind':kind,'expense':previous_total,
             'has_records':bool(prior),'change':current_total-previous_total if prior else None,
             'percent':round((current_total-previous_total)*100/previous_total,2) if previous_total else None,
             'current_days':(date.fromisoformat(report['end'])-date.fromisoformat(report['start'])).days+1,
             'previous_days':(previous_end-previous_start).days+1,
             'note':'按所示日期比较已记录消费；月初至今匹配上月同日段，完整自然月匹配上个自然月，其余使用前一等长期间。数据完整性未确认，不能断言实际消费增减。'}
    report['comparison']=compare
    report['anomaly_details']=[{'transaction':r,'reason':'单笔消费达到 ¥3,000 的规则阈值；需核对用途，不代表欺诈或浪费。'} for r in rows if r['amount']<=-300000]
    report['insights']=[{'category':c,'amount':sum(-r['amount'] for r in by_category.get(c,[])),
                         'share':round(sum(-r['amount'] for r in by_category.get(c,[]))*100/current_total,1) if current_total else 0,
                         'change':sum(-r['amount'] for r in by_category.get(c,[]))-sum(-r['amount'] for r in previous_category.get(c,[])) if prior else None,
                         'evidence':by_category.get(c,[]),'previous_evidence':previous_category.get(c,[])}
                        for c in sorted(set(by_category)|set(previous_category),key=lambda c:(-sum(-r['amount'] for r in by_category.get(c,[])),c))]
    purchases=sorted(rows,key=lambda r:(r['amount'],r['id']))
    def item(row):return {'ref':reference(row),'date':row['at'][:10],'merchant':safe_name(row['name']),'category':row['category'],'amount_fen':-row['amount']}
    top=[{**item(r),'share_percent':round(-r['amount']*100/current_total,1) if current_total else 0} for r in purchases[:5]]
    primary=None
    if purchases:
        first=-purchases[0]['amount'];second=-purchases[1]['amount'] if len(purchases)>1 else 0
        if first>=100000 and first*2>=current_total and first>=2*second:primary=reference(purchases[0])
    merchants=[]
    for merchant,items in sorted(by_merchant.items(),key=lambda p:(-sum(-r['amount'] for r in p[1]),p[0]))[:8]:
        amount=sum(-r['amount'] for r in items);old=previous_merchant.get(merchant,[])
        merchants.append({'merchant':safe_name(merchant),'amount_fen':amount,'count':len(items),'active_days':len({r['at'][:10] for r in items}),
                          'largest_fen':max(-r['amount'] for r in items),'previous_count':len(old),'previous_amount_fen':sum(-r['amount'] for r in old) if prior else None,
                          'interpretation':'出现一次不证明一次性消费；同名商户不代表同一商品或用途。'})
    category_details=[]
    for category in sorted(set(by_category)|set(previous_category),key=lambda c:(-max(sum(-r['amount'] for r in by_category.get(c,[])),sum(-r['amount'] for r in previous_category.get(c,[]))),c))[:8]:
        items=by_category.get(category,[]);total=sum(-r['amount'] for r in items);largest=min(items,key=lambda r:r['amount']) if items else None;old=previous_category.get(category,[])
        previous_amount=sum(-r['amount'] for r in old) if prior else None
        category_details.append({'category':category,'amount_fen':total,'count':len(items),'merchant_count':len({r['name'] for r in items}),
                                 'largest_purchase':item(largest) if largest else None,'largest_share_percent':round(-largest['amount']*100/total,1) if largest and total else 0,
                                 'previous_amount_fen':previous_amount,'change_fen':total-previous_amount if previous_amount is not None else None,
                                 'without_largest_fen':total+largest['amount'] if largest else total,
                                 'change_without_largest_fen':total+(largest['amount'] if largest else 0)-previous_amount if previous_amount is not None else None})
    report['spending_insights']={'total_fen':current_total,'count':len(rows),'merchant_count':len(by_merchant),
                                 'merchants':merchants,'categories':category_details,'largest_purchases':top,'primary_purchase_ref':primary,
                                 'comparison':compare,'coverage':{'current':coverage(rows,report['start'],report['end']),
                                                                'previous':coverage(prior,previous_start.isoformat(),previous_end.isoformat())},
                                 'limits':'商户最多8项、类别最多8项、大额明细最多5笔；总额覆盖本次范围全部已记录消费。不能据单次或分类推断浪费、必要性或一次性。'}
    return report


def facts(report):
    return {**{k:report[k] for k in ('start','end','expense','categories','monthly')},
            'expense_samples':[{'date':r['at'][:10],'category':r['category'],'amount_fen':-r['amount']} for r in report['transactions'] if r['kind']=='expense'][:20],
            'spending_insights':report.get('spending_insights'), 'analysis_view':{k:v for k,v in (report.get('analysis_view') or {}).items() if k!='excluded_ids'},
            'scope':'来自所选日期的已记录消费，明细为有上限样本；完整性未经证实，禁止把缺失数据当作零或把集中消费判作浪费。'}


def view_summary(report):
    """Render recalculation facts without allowing free-form prose to change them.

    The planner still resolves the question and reads fresh tools. Numeric what-if
    answers use the ledger calculation directly, including categories omitted from
    the model's bounded evidence samples.
    """
    view=report.get('analysis_view') or {}
    if not view or view.get('kind')=='category_filter':return None
    info=report['spending_insights'];excluded=view.get('excluded',[])
    money=lambda value:f'¥{value/100:,.2f}'
    lines=['**临时剔除后，支出结构怎样变化？**' if excluded else '**已恢复原始分析口径**']
    if excluded:
        names='、'.join(safe_name(r['merchant']) for r in excluded[:2])
        lines.append(f"- 仅在分析中剔除 {len(excluded)} 笔（{names}{'等' if len(excluded)>2 else ''}），合计 {money(sum(r['amount_fen'] for r in excluded))}。")
        lines.append(f"- 已记录消费从 {money(view['baseline_expense_fen'])} 调整为 **{money(report['expense'])}**，剩余 {info['count']} 笔。")
    else:lines.append(f"- 本期已记录消费 **{money(report['expense'])}**，共 {info['count']} 笔。")
    categories=sorted(((c,a) for c,a in report['categories'].items() if a>0),key=lambda item:(-item[1],item[0]))
    if categories:
        parts=[f'{safe_name(c)} {money(a)}' for c,a in categories[:4]]
        if len(categories)>4:parts.append('其他类别合计 '+money(sum(a for _,a in categories[4:])))
        lines.append('- 分类构成：'+'；'.join(parts)+'。')
        merchants=info['merchants'][:2]
        lines.append('- 商户依据：'+'；'.join(f"{m['merchant']} {m['count']} 笔、{m['active_days']} 个消费日，共 {money(m['amount_fen'])}" for m in merchants)+'。')
    else:lines.append('- 本次口径下没有剩余消费记录，不能据此判断实际没有消费。')
    c=info['comparison']
    if c['has_records']:
        delta=report['expense']-c['expense'];direction='增加' if delta>0 else '减少'
        change=f"{direction} {money(abs(delta))}" if delta else '持平'
        lines.append(f"- 与 {c['start']} 至 {c['end']} 的已记录消费 {money(c['expense'])} 相比，{change}。"+('前期没有同步剔除。' if excluded else ''))
    else:lines.append(f"- {c['start']} 至 {c['end']} 缺少可比消费记录，暂不判断增减。")
    lines.append('实际账本未修改；数据完整性尚未确认。请先核对大额消费是否一次性、日常消费是否必要，再决定是否调整预算。' if excluded else '数据完整性尚未确认；仅出现一笔不能证明是一次性消费，也不能直接判断为浪费。')
    return '\n'.join(lines)


def remember(bank,session,report):
    rows=[r for r in report['transactions'] if r['kind']=='expense' and r['amount']<0]
    previous=bank.db.execute('SELECT payload FROM bill_analysis_context WHERE session=?',(session,)).fetchone()
    old=json.loads(previous[0]) if previous else {}
    view=report.get('analysis_view') or {}
    excluded=view.get('excluded_ids',[])
    mapping={reference(r):{'id':r['id'],'date':r['at'][:10],'merchant':safe_name(r['name']),'amount_fen':-r['amount'],'category':r['category']} for r in sorted(rows,key=lambda r:(r['amount'],r['id']))[:20]}
    if excluded and old.get('start')==report['start'] and old.get('end')==report['end']:
        mapping={**old.get('references',{}),**mapping}
    payload={'start':report['start'],'end':report['end'],'categories':view.get('categories',[]),'excluded_ids':excluded,
             'references':mapping,'primary':report.get('spending_insights',{}).get('primary_purchase_ref')}
    bank.db.execute('INSERT OR REPLACE INTO bill_analysis_context VALUES(?,?,?)',(session,dumps(payload),(now()+timedelta(minutes=30)).isoformat()))


def resolve(bank,session,text):
    value=text.strip();explicit=re.fullmatch(r'分析时排除\s+(E-[a-f0-9]{12})',value)
    restore=bool(re.fullmatch(r'(?:请|那)?(?:恢复原始(?:分析|口径)|恢复全部消费|加回那笔(?:大件)?)(?:吧|呢)?[。？?]?',value))
    exclude=bool(explicit or re.match(r'^(?:(?:如果|假如|那么|那|请|帮我|先|能不能|能否)\s*)*(?:去掉|剔除|排除|不计入|不算|扣除)',value))
    if not restore and not exclude:return None
    if re.search(r'密码|验证码|转账|转给|申购|赎回|取消订阅|删除记录',value):return None
    row=bank.db.execute('SELECT payload FROM bill_analysis_context WHERE session=? AND expires>?',(session,now().isoformat())).fetchone()
    if not row:return {'clarification':'请先查询要分析的账单期间，再选择临时剔除的消费；账本记录不会删除。','choices':[]}
    c=json.loads(row[0]);refs=c['references'];ids=list(c.get('excluded_ids',[]))
    if restore:return {**c,'excluded_ids':[],'request':'恢复原始分析口径'}
    candidates=[]
    if explicit:candidates=[explicit[1]] if explicit[1] in refs else []
    else:
        named=[ref for ref,r in refs.items() if r['merchant'] and r['merchant'] in value and r['id'] not in ids]
        if named:candidates=named
        elif re.search(r'最大|最高',value):
            remaining=[(ref,r) for ref,r in refs.items() if r['id'] not in ids]
            maximum=max((r['amount_fen'] for _,r in remaining),default=None)
            candidates=[ref for ref,r in remaining if r['amount_fen']==maximum]
        elif c.get('primary') and refs.get(c['primary'],{}).get('id') not in ids:candidates=[c['primary']]
    if len(candidates)!=1:
        options=sorted(candidates or [ref for ref,r in refs.items() if r['id'] not in ids],key=lambda ref:(-refs[ref]['amount_fen'],refs[ref]['date'],ref))
        return {'clarification':'无法唯一确定你指的是哪笔消费，请选择要临时剔除的记录。仅改变分析，不删除流水。',
                'choices':[{'ref':ref,'label':f"{refs[ref]['date']} · {refs[ref]['merchant']} · ¥{refs[ref]['amount_fen']/100:,.2f}"} for ref in options[:5]]}
    target=refs[candidates[0]]
    if target['id'] not in ids:ids.append(target['id'])
    return {**c,'excluded_ids':ids,'request':'仅分析时剔除 '+target['date']+' '+target['merchant']+' '+str(target['amount_fen'])+'分'}


def apply_view(bank,report,view):
    r=deepcopy(report);categories=view.get('categories',[]);excluded=set(view.get('excluded_ids',[]))
    baseline=[t for t in r['transactions'] if t['kind']=='expense' and t['amount']<0 and (not categories or t['category'] in categories)]
    removed=[t for t in baseline if t['id'] in excluded]
    if excluded-set(t['id'] for t in r['transactions'] if t['kind']=='expense'):raise BankError('要剔除的记录已变化或不在本次范围，请重新查询账单。')
    r['transactions']=[t for t in r['transactions'] if t['kind']!='expense' or ((not categories or t['category'] in categories) and t['id'] not in excluded)]
    r['categories']={};r['monthly']={}
    for row in r['transactions']:
        if row['kind']=='expense' and row['amount']<0:
            r['categories'][row['category']]=r['categories'].get(row['category'],0)-row['amount']
            month=row['at'][:7];r['monthly'][month]=r['monthly'].get(month,0)-row['amount']
    r['expense']=sum(r['categories'].values());r['anomalies']=[t for t in r['transactions'] if t['kind']=='expense' and t['amount']<=-300000]
    r['analysis_view']={'kind':view.get('kind','exclusion'),'categories':categories,'excluded_ids':list(excluded),'excluded':[{'ref':reference(t),'date':t['at'][:10],'merchant':safe_name(t['name']),'amount_fen':-t['amount']} for t in removed],
                        'baseline_expense_fen':sum(-t['amount'] for t in baseline),'adjusted_expense_fen':r['expense'],'baseline_count':len(baseline),'adjusted_count':sum(t['kind']=='expense' for t in r['transactions']),
                        'note':'仅为临时分析口径，实际账本没有删除、退款或改账；前期消费未同步剔除。'}
    enrich(bank,r,categories)
    r['spending_insights']['coverage']['analysis']=r['spending_insights']['coverage']['current']
    r['spending_insights']['coverage']['current']=coverage(baseline,r['start'],r['end'])
    r['spending_insights']['coverage']['note']='current为剔除前原账本覆盖；analysis为临时口径覆盖。临时剔除不会改变原账本的数据完整性。'
    return r

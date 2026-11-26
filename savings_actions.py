"""Session-bound follow-through for spending advice; never grants payment authority."""
import json
import re
import secrets
from datetime import date, timedelta
from banking import BankError, dumps, now
from bill_visuals import visualization


def is_savings_request(text):
    if not isinstance(text,str):return False
    affirmative=[s for s in re.split(r'[，,。；;\n]',text) if not re.match(r'\s*(?:不要|先别|不想|暂不)',s)]
    if any(re.search(r'转账|转给|申购|赎回|购买|买入|取消.{0,12}订阅|挂失|修改密码',s) for s in affirmative):return False
    return bool(re.search(r'省(?:点|点儿|些)?钱|节省|减少开支|优化支出|调整支出|花得.{0,8}多|花.{0,12}怎么调整|开销.{0,12}(?:大|多|调整)',text))


def create_context(bank,session,report,request):
    if not is_savings_request(request):return None
    chart=visualization(report,request);categories=chart['category_filter']
    rows=[r for r in report['transactions'] if r['kind']=='expense' and r['amount']<0 and (not categories or r['category'] in categories)]
    focus=sorted(rows,key=lambda r:(r['amount'],r['id']))[:5]
    payload={'start':report['start'],'end':report['end'],'categories':categories,
             'available_categories':sorted({r['category'] for r in rows if r['category']}),
             'analysis_exclusion':bool(report.get('analysis_view',{}).get('excluded')),
             'subscription_hint':any(r['category'] in ('订阅','代扣','会员') or re.search(r'会员|订阅|云盘|续费|流媒体',r['name']) for r in rows),
             'transaction_ids':[r['id'] for r in focus], 'count':len(rows)}
    cid='SV-'+secrets.token_hex(10);expires=(now()+timedelta(minutes=30)).isoformat()
    with bank.lock,bank.db:
        bank.db.execute('DELETE FROM savings_contexts WHERE expires<?',(now().isoformat(),))
        bank.db.execute('INSERT INTO savings_contexts VALUES(?,?,?,?)',(cid,session,dumps(payload),expires))
        bank.audit('SAVINGS_ACTION_CONTEXT',{'session':session,'context_id':cid,'start':payload['start'],'end':payload['end'],'focus_count':len(focus),'authorization':'none'})
    return {'id':cid,**{k:payload[k] for k in ('start','end','categories','available_categories','count','subscription_hint','analysis_exclusion')},'expires':expires}


def context(bank,session,cid):
    if not isinstance(cid,str):raise BankError('请先完成一次省钱分析。')
    row=bank.db.execute('SELECT payload FROM savings_contexts WHERE id=? AND session=? AND expires>?',(cid,session,now().isoformat())).fetchone()
    if not row:raise BankError('这次分析已过期或不属于当前会话，请重新分析后继续。')
    return json.loads(row[0])


def transactions(bank,session,cid):
    c=context(bank,session,cid);rows=[]
    for tid in c['transaction_ids']:
        r=bank.db.execute("SELECT id,at,name,category,amount FROM ledger WHERE id=? AND kind='expense' AND amount<0 AND substr(at,1,10) BETWEEN ? AND ?",(tid,c['start'],c['end'])).fetchone()
        if r and (not c['categories'] or r['category'] in c['categories']):rows.append(dict(r))
    bank.audit('SAVINGS_TRANSACTIONS_READ',{'session':session,'context_id':cid,'count':len(rows)})
    return {'message':'已展开本次分析范围内金额较高的消费，供你核对用途。',
            'savings_transactions':{'start':c['start'],'end':c['end'],'rows':rows,'note':'最多展示5笔金额较高的已记录消费，不代表这些消费浪费或应取消。'}}


def subscriptions(bank,agent,session,cid):
    c=context(bank,session,cid)
    result=agent.chat(session,'规则：查询订阅')
    p=result.get('plan')
    if p and p['kind']=='subscription_list' and p['status']=='pending':
        with bank.db:
            bank.db.execute('INSERT OR REPLACE INTO savings_subscription_scopes VALUES(?,?,?)',(p['id'],session,dumps(c)))
        result['plan']=bank.public_plan(bank.get_pending(session,p['id']))
        result['message']=f"核对 {c['start']} 至 {c['end']} 相关订阅及重复扣费候选，需要你先确认查询。不会自动取消。"
    return result


def confirmed_subscriptions(bank,session,pid,result):
    scope=bank.db.execute('SELECT payload FROM savings_subscription_scopes WHERE plan_id=? AND session=?',(pid,session)).fetchone()
    plan=bank.get_pending(session,pid)
    if not scope or plan['status']!='executed':return result
    c=json.loads(scope[0]);selected=c['categories']
    period_rows=[dict(r) for r in bank.db.execute("SELECT * FROM ledger WHERE kind='expense' AND amount<0 AND substr(at,1,10) BETWEEN ? AND ?",(c['start'],c['end']))]
    names={r['name'] for r in period_rows if not selected or r['category'] in selected}
    protocol_rows=[dict(r) for r in bank.db.execute('SELECT * FROM subscriptions')]
    protocol_names={r['name'] for r in protocol_rows}
    candidate_names={r['name'] for r in period_rows if r['name'] in names and (r['name'] in protocol_names or r['category'] in ('订阅','代扣','会员') or re.search(r'会员|订阅|云盘|续费|流媒体',r['name']))}
    c['confirmed_merchant_names']=sorted(names)
    bank.db.execute('UPDATE savings_subscription_scopes SET payload=? WHERE plan_id=? AND session=?',(dumps(c),pid,session))
    first=date.fromisoformat(c['start']);month=first.year*12+first.month-1-2;history_start=date(month//12,month%12+1,1).isoformat()
    grouped={}
    for row in bank.db.execute("SELECT name,at,amount FROM ledger WHERE kind='expense' AND amount<0 AND substr(at,1,10) BETWEEN ? AND ?",(history_start,c['end'])):
        if row['name'] in candidate_names:grouped.setdefault(row['name'],[]).append(dict(row))
    candidates=[]
    for name,rows in grouped.items():
        amounts=[-r['amount'] for r in rows];months={r['at'][:7] for r in rows}
        if len(months)>=2 and max(amounts)*10<=min(amounts)*11:
            candidates.append({'name':name,'occurrences':len(rows),'months':len(months),'minimum':min(amounts),'maximum':max(amounts)})
    candidates=sorted(candidates,key=lambda r:(-r['months'],r['name']))[:10]
    protocols=[r for r in bank.public_plan(plan)['result'].get('subscriptions',[]) if r['name'] in names]
    result['savings_subscriptions']={'start':c['start'],'end':c['end'],'history_start':history_start,'candidates':candidates,'subscriptions':protocols,
                                      'note':'仅核对本次范围内出现的商户，参考此前两个月至本期末的记录。跨月金额相近只是周期扣费候选，不能据此认定重复订阅；取消需另行确认。'}
    if result.get('plan') and result['plan']['id']==pid:
        result['plan']['result']={**(result['plan'].get('result') or {}),'subscriptions':protocols}
        result['plan']=scoped_subscription_plan(bank,plan,result['plan'])
    result['message']=f"已确认核对 {c['start']} 至 {c['end']} 的相关订阅：{len(protocols)} 项协议、{len(candidates)} 个跨月金额相近的扣费候选。没有取消任何订阅。"
    bank.audit('SAVINGS_SUBSCRIPTIONS_READ',{'session':session,'plan_id':pid,'start':c['start'],'end':c['end'],'candidates':len(candidates)})
    return result


def scoped_subscription_plan(bank,row,result):
    if result.get('kind')!='subscription_list':return result
    stored=bank.db.execute('SELECT payload FROM savings_subscription_scopes WHERE plan_id=? AND session=?',(row['id'],row['session'])).fetchone()
    if not stored:return result
    c=json.loads(stored[0]);result['details']=f"核对 {c['start']} 至 {c['end']} 出现的商户；参考此前两个月的扣费记录识别周期候选。只查询，不取消订阅。"
    if result.get('result') and 'confirmed_merchant_names' in c:
        protocols=[p for p in result['result'].get('subscriptions',[]) if p['name'] in c['confirmed_merchant_names']]
        result['result']={**result['result'],'subscriptions':protocols,'summary':f"已确认查询本次范围涉及的 {len(protocols)} 项订阅协议。没有取消任何订阅。"}
    return result


def save_reminder(bank,session,body):
    if body.get('confirmed') is not True:raise BankError('请核对消费提醒范围和金额后确认保存。')
    c=context(bank,session,body.get('context_id'));limit=body.get('limit_fen');category=body.get('category','')
    if type(limit) is not int or not 1<=limit<=10000000000:raise BankError('提醒金额须为0.01元至一亿元。')
    if not isinstance(category,str) or (category and category not in c['available_categories']):raise BankError('请选择这次分析中的消费类别。')
    categories=[category] if category else c['categories'];mode=body.get('mode','fixed')
    if mode not in ('fixed','rolling','monthly'):raise BankError('请选择提醒统计方式。')
    payload={'start':c['start'],'end':c['end'],'categories':categories,'limit_fen':limit,'mode':mode,
             'days':(date.fromisoformat(c['end'])-date.fromisoformat(c['start'])).days+1}
    existing=bank.db.execute("SELECT id FROM spending_reminders WHERE session=? AND payload=? AND status='active'",(session,dumps(payload))).fetchone()
    if existing:rid=existing[0]
    else:
        if bank.db.execute("SELECT COUNT(*) FROM spending_reminders WHERE session=? AND status='active'",(session,)).fetchone()[0]>=10:raise BankError('最多保存10项有效提醒，请先关闭不再需要的提醒。')
        rid='RM-'+secrets.token_hex(10)
        bank.db.execute('INSERT INTO spending_reminders VALUES(?,?,?,?,?)',(rid,session,dumps(payload),'active',now().isoformat()))
        bank.audit('SPENDING_REMINDER_SAVED',{'session':session,'id':rid,**payload,'delivery':'local_page_state_refresh'})
    item=next(r for r in reminder_status(bank,session) if r['id']==rid)
    return {'message':'消费提醒已保存。网站打开并更新状态时，会核对这个范围的已记录消费；不发送短信，也不会自动交易。','spending_reminder':item}


def reminder_status(bank,session):
    items=[]
    for row in bank.db.execute("SELECT * FROM spending_reminders WHERE session=? AND status='active' ORDER BY created DESC LIMIT 10",(session,)):
        p=json.loads(row['payload']);total=0
        start,end=p['start'],p['end'];today=now().date()
        if p.get('mode')=='rolling':start,end=(today-timedelta(days=p['days']-1)).isoformat(),today.isoformat()
        elif p.get('mode')=='monthly':start,end=today.replace(day=1).isoformat(),today.isoformat()
        for r in bank.db.execute("SELECT category,amount FROM ledger WHERE kind='expense' AND amount<0 AND substr(at,1,10) BETWEEN ? AND ?",(start,end)):
            if not p['categories'] or r['category'] in p['categories']:total-=r['amount']
        items.append({'id':row['id'],**p,'start':start,'end':end,'total_fen':total,'triggered':total>=p['limit_fen'],'period_ended':end<today.isoformat(),'status':'active'})
    return items


def disable_reminder(bank,session,body):
    if body.get('confirmed') is not True:raise BankError('请确认关闭这项消费提醒。')
    cursor=bank.db.execute("UPDATE spending_reminders SET status='disabled' WHERE id=? AND session=? AND status='active'",(body.get('id'),session))
    if not cursor.rowcount:raise BankError('提醒不存在或已关闭。')
    bank.audit('SPENDING_REMINDER_DISABLED',{'session':session,'id':body['id']})
    return {'message':'这项消费提醒已关闭。'}

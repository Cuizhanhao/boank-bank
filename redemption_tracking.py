"""Ledger-grounded redemption state; querying never retries settlement."""
import hashlib
import json
from banking import BankError,now,dumps
from settlement_rules import arrival
from record_queries import holding_facts

SCHEMA='''CREATE TABLE IF NOT EXISTS redemption_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT,job TEXT NOT NULL,state TEXT NOT NULL,at TEXT NOT NULL,source TEXT NOT NULL,digest TEXT NOT NULL,
 UNIQUE(job,digest));'''


def record(bank,jid,source='engine'):
    # Called inside the execution transaction; no commits and no network.
    row=bank.db.execute('SELECT * FROM jobs WHERE id=? AND kind=\'redeem\'',(jid,)).fetchone()
    if not row:return
    receipts=[dict(r) for r in bank.db.execute("SELECT id,amount,at FROM ledger WHERE plan_id=? AND kind='redeem'",(jid,))]
    digest=hashlib.sha256(dumps({'status':row['status'],'due':row['due'],'result':row['result'],'receipts':receipts}).encode()).hexdigest()
    bank.db.execute('INSERT OR IGNORE INTO redemption_events(job,state,at,source,digest) VALUES(?,?,?,?,?)',(jid,row['status'],now().isoformat(),source,digest))


def records(bank):
    out=[]
    for row in bank.db.execute("SELECT * FROM jobs WHERE kind='redeem' ORDER BY due DESC,id"):
        p=json.loads(row['payload']);amount=p['amount'];receipts=bank.db.execute("SELECT id,amount,at FROM ledger WHERE plan_id=? AND kind='redeem'",(row['id'],)).fetchall()
        receipt=receipts[0] if len(receipts)==1 else None
        credited=receipt['amount'] if receipt and receipt['at']<=now().isoformat() and receipt['amount']>0 else 0
        state='processing';label='已受理，等待结算';reason=''
        if credited==amount:
            state='arrived';label='已到账（模拟账本）'
        elif credited or receipts or row['status']=='completed':
            state='unknown';label='结果待核实';reason='结算状态与入账凭证不一致，不能重复提交或推测补款。'
        elif row['status']=='cancelled':state='cancelled';label='已撤销，持仓恢复以账本为准'
        elif row['status'] in ('blocked','failed','expired'):
            state='blocked';label='结算受阻';reason=(json.loads(row['result'] or '{}')).get('reason','请核对原办理状态。')
        elif row['status']!='scheduled':state='unknown';label='结果待核实'
        elif row['due']<=now().isoformat():state='overdue';label='预计时间已过，尚未查到入账'
        out.append({'id':row['id'],'source_plan':row['source_plan'],'name':p.get('name','理财赎回'),'amount_fen':amount,'credited_fen':credited,
            'due':row['due'],'state':state,'status_label':label,'reason':reason,'receipt':receipt['id'] if credited else None,
            'arrived_at':receipt['at'] if credited else None,'owner':row['session']})
    return out


def query(bank,session,body=None):
    body={} if body is None else body
    if not isinstance(body,dict) or set(body)-{'job_id'} or ('job_id' in body and (not isinstance(body['job_id'],str) or len(body['job_id'])>100)):raise BankError('请选择有效赎回申请。')
    items=records(bank)
    if 'job_id' in body:
        items=[r for r in items if r['id']==body['job_id']]
        if not items:raise BankError('未找到该演示账户的赎回申请。')
    counts={s:sum(r['state']==s for r in items) for s in ('processing','arrived','overdue','blocked','unknown','cancelled')}
    for item in items[:30]:
        record(bank,item['id'],'query-check')
        item['history']=[dict(r) for r in bank.db.execute('SELECT state,at,source FROM redemption_events WHERE job=? ORDER BY id DESC LIMIT 10',(item['id'],))]
        item['can_cancel']=item['owner']==session and item['state'] in ('processing','blocked','overdue')
        item.pop('owner',None)
    return {'message':'已按结算任务与入账凭证核对；提交成功不等于到账成功。' if items else '当前没有已受理的赎回申请。可以先查看持仓。',
        'query_topic':'redemption_tracking','hide_related_questions':True,'redemption_tracking':{'items':items[:30],'counts':counts,'total':len(items),'truncated':len(items)>30,
        'as_of':now().isoformat(),'notice':'仅本地模拟；预计时间不是到账保证。查询不重复赎回、不补记资金。'}}


def preview(bank,session,body=None):
    from fund_calendar import context
    from datetime import date
    body={} if body is None else body
    if not isinstance(body,dict) or set(body)-{'context_id'}:raise BankError('赎回测算参数无效。')
    c=context(bank,session,body['context_id']) if body.get('context_id') else None
    target=(c or {}).get('body',{}).get('move_to') or (c or {}).get('body',{}).get('by_date')
    if c and c['body'].get('target_id'):
        event=bank.db.execute('SELECT due FROM fund_plans WHERE id=? AND status=\'active\'',(c['body']['target_id'],)).fetchone()
        if not event:raise BankError('用款计划已变化，请重新查询。')
        target=target or event['due']
    catalog={p['id']:p for p in bank.PRODUCTS};items=[]
    for h in holding_facts(bank)['holdings']:
        p=catalog.get(h['product']);eta=None
        if p and h['unlock_at']:
            try:eta=arrival(p,now(),h['unlock_at'])
            except BankError:pass
        can=bool(p and h['can_apply_redeem'] and not bank.account()['locked'])
        items.append({**h,'can_apply_now':can,'estimated_at':eta.isoformat() if eta else None,
            'before_deadline':bool(eta and target and eta.date()<date.fromisoformat(target)),
            'same_day_uncertain':bool(eta and target and eta.date()==date.fromisoformat(target))})
    return {'message':'已重新查询持仓与到账规则，以下只是测算；尚未提交赎回。','query_topic':'redemption_preview','hide_related_questions':True,
        'redemption_preview':{'items':items,'by_date':target,'notice':'预计按模拟自然日规则计算，同日预计到账不能保证赶上付款。选择产品后仍须核对金额及模拟强验证。'}}

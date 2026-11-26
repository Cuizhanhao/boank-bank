"""Parameterized session-scoped transaction lookup, never payment execution."""
import json
import re
from datetime import date
from banking import BankError, now

FILTERS={'recipient','start','end','amount','status','plan_id'}


def validate_filters(args):
    if set(args)-FILTERS:raise BankError('交易查询字段不合法。')
    for k in ('recipient','plan_id'):
        if k in args and (not isinstance(args[k],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',args[k])):raise BankError('交易查询标识不合法。')
    for k in ('start','end'):
        if k in args:
            if not isinstance(args[k],str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',args[k]):raise BankError('查询日期须为YYYY-MM-DD。')
            try:date.fromisoformat(args[k])
            except (ValueError,TypeError):raise BankError('查询日期须为YYYY-MM-DD。')
    if args.get('start','0000')>args.get('end','9999'):raise BankError('开始日期不能晚于结束日期。')
    if 'status' in args and args['status'] not in ('pending','executed','cancelled','expired','superseded'):raise BankError('查询状态不合法。')
    if 'amount' in args and (type(args['amount']) is not int or not 0<args['amount']<=100000000):raise BankError('查询金额须为正整数分。')


def parse_filters(text,contacts):
    from planner import period, RELATIVE_PERIOD
    args={}
    selected=re.fullmatch(r'查看转账记录\s+([A-Za-z0-9_-]{1,80})',text)
    if selected:return {'plan_id':selected[1]}
    matches=[c for c in contacts if any(c.get(k) and c[k] in text for k in ('name','alias'))]
    if len(matches)>1:raise BankError('有多个收款人匹配，请明确姓名后再查询。')
    if matches:args['recipient']=matches[0]['id']
    explicit=re.findall(r'\d{4}-\d{2}-\d{2}',text)
    if explicit:
        if len(explicit)>2:raise BankError('请提供一个明确日期范围。')
        args.update(start=explicit[0],end=explicit[-1])
    elif re.search(RELATIVE_PERIOD,text):args.update(period(text))
    elif re.search(r'\d{4}年\d{1,2}月',text):args.update(period(text))
    elif re.search(r'去年|上周|月|日|前|号',text.replace('刚才','')):
        return None  # let model parse or clarify unfamiliar date expressions
    amount=re.search(r'(\d+(?:\.\d{1,2})?)\s*(?:元|块)',text)
    if amount:
        from decimal import Decimal
        args['amount']=int(Decimal(amount[1])*100)
    elif re.search(r'[一二三四五六七八九十百千万两]+(?:元|块)',text):return None
    if re.search(r'(?:给|向)(.+?)(?:的|转|汇)',text) and not matches:return None
    if re.search(r'已取消|已过期|待确认|已执行',text):
        args['status']=next(v for k,v in [('已取消','cancelled'),('已过期','expired'),('待确认','pending'),('已执行','executed')] if k in text)
    validate_filters(args)
    return args


def search_transactions(bank,session,args):
    validate_filters(args)
    from record_queries import STATUS
    where=["session=?", "json_extract(payload,'$.kind') IN ('transfer','schedule_transfer')"]
    values=[session]
    for key,expr in [('recipient',"json_extract(payload,'$.target')"),('amount',"json_extract(payload,'$.amount')"),('plan_id','id')]:
        if key in args:where.append(expr+'=?');values.append(args[key])
    for key,op in [('start','>='),('end','<=')]:
        if key in args:where.append('substr(created,1,10)'+op+'?');values.append(args[key])
    effective="CASE WHEN status='pending' AND expires<=? THEN 'expired' ELSE status END"
    if 'status' in args:where.append(effective+'=?');values.extend([now().isoformat(),args['status']])
    rows=bank.db.execute('SELECT id,payload,status,expires,created FROM plans WHERE '+' AND '.join(where)+' ORDER BY created DESC,rowid DESC LIMIT 21',values).fetchall()
    truncated=len(rows)>20;rows=rows[:20];choices=[];lines=[]
    for r in rows:
        p=json.loads(r['payload']);status='expired' if r['status']=='pending' and r['expires']<=now().isoformat() else r['status']
        ledger=bank.db.execute('SELECT id FROM ledger WHERE plan_id=?',(r['id'],)).fetchone()
        job=bank.db.execute('SELECT id,status FROM jobs WHERE source_plan=? AND session=?',(r['id'],session)).fetchone()
        if job and not ledger:ledger=bank.db.execute('SELECT id FROM ledger WHERE plan_id=?',(job['id'],)).fetchone()
        outcome='已在本地模拟账本记账，回执 '+ledger['id'] if ledger else STATUS.get(status,status)+'；未查到对应记账凭证'
        if job:outcome+='；预约状态：'+STATUS.get(job['status'],job['status'])
        label=f"{r['created'][:19]} · {p.get('name','收款人')} · ¥{p.get('amount',0)/100:,.2f}"
        lines.append(label+'：'+outcome+'。')
        choices.append({'id':r['id'],'label':label+' · '+STATUS.get(status,status)})
    header=f'本会话匹配到{len(rows)}笔转账记录'+('（还有更多，请缩小查询范围）' if truncated else '')+'。'
    if len(rows)>1:header+='请选择要核对的一笔；不会默认选择最近一笔。'
    if not rows:header='本会话没有转账办理记录符合这些条件；无法判断其他会话或外部银行交易。'
    bank.audit('TRANSACTION_QUERY',{'session':session,'filters':args,'count':len(rows),'truncated':truncated})
    return {'message':'\n'.join('- '+x for x in [header,*lines,'模拟记账不等于真实银行到账；查询不会重新发起转账。']),
            'view':'overview','query_topic':'transaction_status','transaction_choices':choices if len(rows)>1 else [],
            'query_filters':args,'query_count':len(rows),'query_truncated':truncated}

"""Bounded, read-only record tools. Session-owned records never cross sessions."""
import json
import re
from banking import now
from bank_v2 import LABELS

TOOLS = {'holdings_query', 'transaction_status', 'task_status', 'recipients_query'}
STATUS = {'pending':'待确认','executed':'已执行','cancelled':'已取消','expired':'已过期',
          'scheduled':'等待到期处理','completed':'已完成','done':'已完成','failed':'失败',
          'running':'办理中','waiting':'等待确认','paused':'已暂停','handoff':'人工处理中'}


def redemption_entry(text,products=()):
    """Only incomplete redemption requests; priced orders and consultations continue normally."""
    value=re.sub(r'[\s，,。！？!?]','',text)
    for p in sorted(products,key=lambda p:-len(p['name'])):value=value.replace(p['name'],'产品')
    before=r'请|麻烦|帮我|帮忙|为我|给我|我想要|我想|我要|我需要|想要|想|需要|办理|申请|发起|进行|把|我的|我持有的|当前|这些|一些|一笔|一部分|一点|部分|全部|理财产品|理财|基金|产品|持仓|的'
    after=r'申请|业务|操作|一下|下|吧|我的|我持有的|这些|一些|一笔|一部分|一点|部分|全部|理财产品|理财|基金|产品|持仓|的'
    return bool(re.fullmatch(r'(?:(?:'+before+r')){0,8}赎回(?:(?:'+after+r')){0,6}',value))


def redemption_view(bank,session):
    products={p['id']:p for p in bank.PRODUCTS};locked=bool(bank.account()['locked']);positions=[]
    for h in holding_facts(bank)['holdings']:
        p=products.get(h['product']);allowed=bool(p and h['can_apply_redeem'] and not locked)
        status='账户已锁定' if locked else '产品资料待核对' if not p else '可申请赎回' if allowed else '持有期内' if h['unlock_at'] else '解锁时间待核对'
        positions.append({**h,'can_apply_redeem':allowed,'available_fen':h['amount_fen'] if allowed else 0,'status_label':status,
                          'holding_days':p.get('holding_days') if p else None,'settlement_days':p.get('settlement_days') if p else None,'fee_note':p.get('fee_note','') if p else ''})
    pending=[]
    for row in bank.db.execute("SELECT payload,due,status FROM jobs WHERE session=? AND kind='redeem' AND status IN ('scheduled','blocked') ORDER BY due LIMIT 5",(session,)):
        p=json.loads(row['payload']);pending.append({'name':p.get('name','理财'),'amount_fen':p.get('amount',0),'due':row['due'],'status_label':'等待结算' if row['status']=='scheduled' else '结算受阻，请核对办理进度'})
    return {'as_of':now().isoformat(),'account_locked':locked,'holdings':positions,'pending':pending,
            'note':'模拟本金，非实时市值。待结算赎回不计入可申请金额，到账前余额不增加。'}


def query_intent(text):
    from knowledge_rag import general_redemption_question
    if general_redemption_question(text):return None
    if len([pattern for pattern in (r'持仓|理财.*赎回',r'风险测评|测评等级|测评结果',r'余额',r'账单',r'转账记录',r'收款人列表') if re.search(pattern,text)])>1:
        return None
    # Do not swallow compound requests or instructions to change records.
    if re.search(r'然后|接着|并且|如果|不要|先别|取消|修改|新增|添加|帮我买|帮我赎回', text):
        return None
    if re.fullmatch(r'(?:请|帮我)?(?:查下|查一下|看看)?(?:刚才|刚刚)?(?:那笔|这笔)?(?:钱|款)(?:转出去没|转出去了没|到账没|到了没)[？?。]?',text):return 'transaction_status'
    if re.search(r'申购|购买|买入|卖出|转给|转出|赎回.*\d|赎回全部|全部赎回', text):
        return None
    if not re.search(r'查|看|哪些|什么|多少|何时|什么时候|能否|可以|了吗|了没|出去没|到了没|到账没|记录|结果|状态|进度|有哪些|有谁|列表|待办',text):
        return None
    if re.search(r'持仓|买了哪些|买过什么|买的.*理财.*(?:多少|什么时候|能取)|理财.*(?:何时|什么时候|能否|可以).*赎回|赎回.*(?:到账|进度|状态)', text):
        return 'holdings_query'
    if re.search(r'(?:转账|交易).*(?:记录|结果|成功|到账|状态)|最近.*转.*钱|(?:刚才|刚刚|那笔|这笔).*(?:钱|款).*(?:转出去没|转出去了没|到账没|到了没)', text):
        return 'transaction_status'
    if re.search(r'(?:办理|预约|任务).*(?:进度|状态|记录)|正在办理|还有什么待办', text):
        return 'task_status'
    if re.search(r'(?:查询|查看|看看|有哪些|有谁).*(?:收款人|联系人)|(?:收款人|联系人).*(?:有哪些|有谁|列表)', text):
        return 'recipients_query'
    return None


def holding_facts(bank):
    products={p['id']:p for p in bank.PRODUCTS}
    rows=bank.db.execute('SELECT h.product,h.amount,u.at FROM holdings h LEFT JOIN position_unlock u ON h.product=u.product WHERE h.amount>0 ORDER BY h.product').fetchall()
    return {'holdings':[{'product':r['product'],'name':products.get(r['product'],{}).get('name',r['product']),
                        'amount_fen':r['amount'],'unlock_at':r['at'],
                        'can_apply_redeem':bool(r['at'] and r['at']<=now().isoformat())} for r in rows]}


def query_records(bank,session,tool):
    lines=[]
    if tool=='holdings_query':
        for h in holding_facts(bank)['holdings']:
            availability='可申请赎回，仍需核对和验证' if h['can_apply_redeem'] else ('预计 '+h['unlock_at'][:19]+' 满足持有期' if h['unlock_at'] else '缺少解锁记录，暂不能确认可赎回时间')
            lines.append(f"{h['name']}：持仓本金 ¥{h['amount_fen']/100:,.2f}；{availability}。")
        if not lines:lines.append('当前没有持仓本金记录；不代表没有待结算赎回。')
        for r in bank.db.execute("SELECT payload,due,status FROM jobs WHERE session=? AND kind='redeem' ORDER BY due DESC LIMIT 5",(session,)):
            p=json.loads(r['payload'])
            lines.append(f"赎回结算：{p.get('name','理财')} ¥{p.get('amount',0)/100:,.2f}；{STATUS.get(r['status'],r['status'])}；计划处理时间 {r['due'][:19]}。")
        lines.append('持仓金额为模拟本金，不是实时市值或收益；到期可申请不等于已到账。')
    elif tool=='transaction_status':
        rows=bank.db.execute("SELECT id,payload,status,expires,result,created FROM plans WHERE session=? ORDER BY created DESC LIMIT 30",(session,)).fetchall()
        rows=[r for r in rows if json.loads(r['payload']).get('kind') in ('transfer','schedule_transfer')][:5]
        lines.append('以下为本会话最近最多5笔转账办理记录，请按对象、金额和时间核对：')
        for r in rows:
            p=json.loads(r['payload']); status=r['status']
            if status=='pending' and r['expires']<=now().isoformat():status='expired'
            ledger=bank.db.execute('SELECT id FROM ledger WHERE plan_id=?',(r['id'],)).fetchone()
            job=bank.db.execute('SELECT id,status FROM jobs WHERE source_plan=? AND session=?',(r['id'],session)).fetchone()
            if job and not ledger:ledger=bank.db.execute('SELECT id FROM ledger WHERE plan_id=?',(job['id'],)).fetchone()
            outcome='已在本地模拟账本记账，回执 '+ledger['id'] if ledger else STATUS.get(status,status)+'；未查到对应记账凭证'
            if job:outcome+='；预约状态：'+STATUS.get(job['status'],job['status'])
            lines.append(f"{r['created'][:19]} · {p.get('name','收款人')} · ¥{p.get('amount',0)/100:,.2f}：{outcome}。")
        if not rows:lines.append('本会话没有转账办理记录，无法判断其他会话或外部银行交易是否成功。')
        lines.append('模拟记账不等于真实银行到账；查询不会重新发起转账。')
    elif tool=='task_status':
        for r in bank.db.execute('SELECT nodes,status,created FROM workflows WHERE session=? ORDER BY created DESC LIMIT 20',(session,)):
            nodes=json.loads(r['nodes'])
            if not any(n['tool'] not in TOOLS|{'balance','bills','products','cards','calculate','assessment_status','cashflow_query','goal_context'} for n in nodes):continue
            steps='、'.join(LABELS.get(n['tool'],n['tool'])+'：'+STATUS.get(n['status'],n['status']) for n in nodes)
            lines.append(f"{r['created'][:19]} · {STATUS.get(r['status'],r['status'])}；{steps}。")
            if len(lines)>=5:break
        for r in bank.db.execute('SELECT kind,due,status FROM jobs WHERE session=? ORDER BY due DESC LIMIT 5',(session,)):
            lines.append(f"{LABELS.get(r['kind'],r['kind'])}：{STATUS.get(r['status'],r['status'])}；计划处理 {r['due'][:19]}。")
        if not lines:lines.append('本会话暂无业务办理或预约记录。')
        lines.append('仅查询状态，不会恢复、取消或执行待办。')
    elif tool=='recipients_query':
        for c in bank.CONTACTS:
            lines.append(c['name']+('（'+c['alias']+'）' if c.get('alias') else '')+'；银行卡尾号 '+c.get('tail','未登记')+'。')
        if not lines:lines.append('尚未登记收款人。')
    else:raise ValueError('Unknown read tool')
    bank.audit('TOOL_RESULT',{'tool':tool,'session':session,'record_lines':len(lines)})
    return {'message':'\n'.join('- '+line for line in lines),'view':'overview','query_topic':tool,
            **({'redemption_holdings':redemption_view(bank,session)} if tool=='holdings_query' else {})}

"""Local reminder lifecycle and continuing wealth observations. No payment authority."""
import hashlib
import json
from datetime import timedelta
from banking import BankError, dumps, money, now

SCHEMA = '''
CREATE TABLE IF NOT EXISTS service_reminders(session TEXT NOT NULL,id TEXT NOT NULL,payload TEXT NOT NULL,status TEXT NOT NULL,until TEXT,updated TEXT NOT NULL,PRIMARY KEY(session,id));
CREATE TABLE IF NOT EXISTS wealth_observations(session TEXT PRIMARY KEY,payload TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wealth_follow_goals(session TEXT PRIMARY KEY,payload TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS support_context(ticket TEXT PRIMARY KEY,payload TEXT NOT NULL);
'''


def reminders(bank, session):
    from fund_calendar import build
    from redemption_tracking import records
    today=now().date(); current=[]
    def add(kind, title, detail, priority, source, action, args=None):
        ident=kind+'-'+hashlib.sha256(dumps(source).encode()).hexdigest()[:20]
        current.append(dict(id=ident,kind=kind,title=title,detail=detail,priority=priority,action=action,args=args or {}))
    calendar=build(bank,session,{'days':3})
    expenses=[e for e in calendar['events'] if e['direction']=='expense' and e['counted']]
    if calendar['first_gap_date']:
        add('funds','近期资金可能不足','预计收入不等于可用现金，请核对用款安排。',0,
            [calendar['first_gap_date'],[(e['id'],e['date'],e['amount_fen']) for e in expenses]],'calendar')
    elif expenses:
        add('funds',f'未来3天有{len(expenses)}项计划支出','核对日期与金额，避免临近用款才赎回。',2,
            [(e['id'],e['date'],e['amount_fen']) for e in expenses],'calendar')
    waiting=[r for r in records(bank) if r['state'] in ('overdue','blocked','unknown')]
    if waiting:add('redemption',f'{len(waiting)}笔赎回需要核对','以实际入账凭证为准，勿重复提交。',0,waiting,'tracking')
    start=(today-timedelta(days=29)).isoformat(); end=today.isoformat()
    bills=[r[0] for r in bank.db.execute("SELECT id FROM ledger WHERE kind='expense' AND amount<=-300000 AND substr(at,1,10) BETWEEN ? AND ? ORDER BY id",(start,end))]
    if bills:add('bills',f'{len(bills)}笔消费待核对','单笔达到3,000元，仅为规则提示，不代表欺诈。',2,bills,'bills',{'start':start,'end':end})
    due=[list(r) for r in bank.db.execute("SELECT id,next_due FROM subscriptions WHERE status='active' AND next_due BETWEEN ? AND ? ORDER BY id",(end,(today+timedelta(days=3)).isoformat()))]
    from merchant_controls import ensure_mappings,insights
    ensure_mappings(bank)
    changed=[]
    for row in bank.db.execute("SELECT id FROM subscriptions WHERE status='active'"):
        info=insights(bank,row['id'])
        if info['warnings']:changed.append([row['id'],info['warnings']])
    if due or changed:
        count=len({x[0] for x in due+changed});parts=[]
        if due:parts.append(f'{len(due)}项未来3天可能扣费')
        if changed:parts.append(f'{len(changed)}项费用或频次变化')
        add('subscription',f'{count}项订阅待核对','；'.join(parts)+'。查看详情需确认，未取消或支付。',1,[due,changed],'subscriptions')
    saved=bank.db.execute('SELECT payload FROM wealth_follow_goals WHERE session=?',(session,)).fetchone()
    if saved:
        goal=json.loads(saved[0])
        if today.isoformat()<=goal['due']<=(today+timedelta(days=7)).isoformat():
            add('goal','跟进的目标即将用款','请核对当前现金与赎回到账时间，跟进目标不等于已预留。',1,[goal['due'],goal['required_fen']], 'wealth')
    for t in bank.db.execute("SELECT id,updated FROM tickets WHERE session=? AND status='reviewed'",(session,)):
        add('support','人工处理已有回复','查看意见后，由你决定是否继续未完成步骤。',1,list(t),'support')
    current.sort(key=lambda x:(x['priority'],x['id']))
    at=now().isoformat(); ids={x['id'] for x in current}
    with bank.db:
        for old in bank.db.execute('SELECT id,status FROM service_reminders WHERE session=?',(session,)).fetchall():
            if old['id'] not in ids and old['status'] not in ('resolved','dismissed'):
                bank.db.execute("UPDATE service_reminders SET status='resolved',updated=? WHERE session=? AND id=?",(at,session,old['id']))
        for item in current:
            old=bank.db.execute('SELECT status,until FROM service_reminders WHERE session=? AND id=?',(session,item['id'])).fetchone()
            status=old['status'] if old else 'active'; until=old['until'] if old else None
            if status=='resolved' or status=='snoozed' and (not until or until<=at):status='active';until=None
            bank.db.execute('INSERT INTO service_reminders VALUES(?,?,?,?,?,?) ON CONFLICT(session,id) DO UPDATE SET payload=excluded.payload,status=excluded.status,until=excluded.until',
                            (session,item['id'],dumps(item),status,until,at))
            item.update(status=status,until=until)
        # Bounded local history; active items are never removed here.
        bank.db.execute("DELETE FROM service_reminders WHERE session=? AND status IN ('resolved','dismissed') AND updated<?",(session,(now()-timedelta(days=90)).isoformat()))
    visible=[x for x in current if x['status']=='active']
    history=[]
    for row in bank.db.execute("SELECT * FROM service_reminders WHERE session=? AND status!='active' ORDER BY updated DESC LIMIT 20",(session,)):
        history.append({**json.loads(row['payload']),'status':row['status'],'until':row['until']})
    return {'active':visible,'history':history,'checked_at':at,'notice':'仅本地模拟提醒；关闭提醒不取消业务。条件消失表示当前不再触发，不代表已由银行处理。'}


def reminder_action(bank, session, body):
    if not isinstance(body,dict) or set(body)!={'id','action'} or body.get('action') not in ('snooze','dismiss','restore'):
        raise BankError('提醒操作无效。')
    data=reminders(bank,session)
    item=next((x for x in data['active']+data['history'] if x['id']==body['id']),None)
    if not item or item['status']=='resolved':raise BankError('提醒已变化，请刷新后核对。')
    status={'snooze':'snoozed','dismiss':'dismissed','restore':'active'}[body['action']]
    until=(now()+timedelta(hours=24)).isoformat() if status=='snoozed' else None
    with bank.db:
        bank.db.execute('UPDATE service_reminders SET status=?,until=?,updated=? WHERE session=? AND id=?',(status,until,now().isoformat(),session,body['id']))
        bank.audit('REMINDER_UPDATED',{'session':session,'id':body['id'],'status':status,'financial_action':False})
    return reminder_result(bank,session,'已'+{'snoozed':'推迟24小时提醒','dismissed':'关闭这条提醒','active':'恢复提醒'}[status]+'，未改变业务状态。')


def reminder_result(bank,session,message='需要关注的事项已按优先级整理。'):
    return {'message':message,'service_reminders':reminders(bank,session),'hide_related_questions':True}


def support_result(bank,session):
    rows=[]
    for t in bank.db.execute('SELECT * FROM tickets WHERE session=? ORDER BY updated DESC LIMIT 10',(session,)):
        rows.append({k:t[k] for k in ('id','status','note','updated','workflow')})
    return {'message':'这里是本机人工处理记录，处理意见不能代替你的确认或验证。','support_tickets':rows,'hide_related_questions':True}


def wealth_review(bank, session):
    from portfolio_travel import portfolio
    from assistant_services import confirmed_goal
    from fund_calendar import build
    p=portfolio(bank,session)['portfolio_analysis']; candidate=confirmed_goal(bank,session)['goal']
    saved=bank.db.execute('SELECT payload FROM wealth_follow_goals WHERE session=?',(session,)).fetchone()
    goal=json.loads(saved[0]) if saved else candidate
    at=now().isoformat(); current={'principal_fen':p['principal_fen'],'available_fen':bank.available_balance(),'positions':p['positions']}
    old=bank.db.execute('SELECT * FROM wealth_observations WHERE session=?',(session,)).fetchone()
    delta=None; changes=[]
    if old:
        previous=json.loads(old['payload']);delta=current['principal_fen']-previous['principal_fen']
        before={x['product']:x['amount_fen'] for x in previous['positions']};after={x['product']:x['amount_fen'] for x in current['positions']}
        names={x['product']:x['name'] for x in previous['positions']+current['positions']}
        changes=[{'name':names[pid],'change_fen':after.get(pid,0)-before.get(pid,0)} for pid in sorted(before.keys()|after.keys()) if after.get(pid,0)!=before.get(pid,0)]
    else:
        with bank.db:bank.db.execute('INSERT INTO wealth_observations VALUES(?,?,?)',(session,dumps(current),at))
    calendar=build(bank,session,{'days':30});progress=None
    if goal and goal.get('required_fen') and goal.get('due'):
        # Cash only. No earmarking or investment return is inferred.
        progress={'name':goal.get('name','用款目标'),'due':goal['due'],'required_fen':goal['required_fen'],
                  'cash_reference_fen':current['available_fen'],'shortfall_fen':max(0,goal['required_fen']-current['available_fen']),
                  'percent':min(100,current['available_fen']*100//goal['required_fen'])}
    assessment=bank.account()['assessment']; warnings=[]
    if not assessment['valid']:warnings.append('风险测评未完成或已过期，申购前需要重新测评。')
    if calendar['first_gap_date']:warnings.append(calendar['first_gap_date']+'起的已知用款可能有资金缺口，先核对到账与支出。')
    if progress:
        progress['can_check_date']=now().date().isoformat()<=progress['due']<=(now().date()+timedelta(days=3650)).isoformat()
        if not progress['can_check_date']:warnings.append('目标用款日期已过或超出测算范围，请重新核对规划。')
    if p['unknown_unlock_fen']:warnings.append('部分持仓缺少解锁资料，不能假定能按时赎回。')
    data={**current,'baseline_at':old['created'] if old else at,'first_observation':old is None,'principal_change_fen':delta,
          'changes':changes,'goal':progress,'goal_followed':bool(saved),'can_follow_goal':bool(candidate),'warnings':warnings,'checked_at':at,'next_gap_date':calendar['first_gap_date'],
          'notice':'本金变化反映本地持仓记录变化，不是投资盈亏；无实时净值。目标进度仅以当前可用现金作参考，未专门预留，也未扣除所有未来生活费。'}
    lines=[f'当前持仓本金 ¥{money(current["principal_fen"])}。']
    lines.append('已建立本次跟进基线，后续可查看持仓本金变化。' if delta is None else f'与首次跟进相比，本金净变化 ¥{money(delta)}，不代表投资收益。')
    if not progress:lines.append('目前没有有效的已确认用款目标，可按需要建立规划。')
    return {'message':'\n'.join(lines),'query_topic':'wealth_review','wealth_review':data,'hide_related_questions':True,
            'evidence':{'source':'本地持仓本金、首次跟进快照、当前现金与已知日历事项','checked_at':at,'scope':'模拟数据；无实时市值或收益'}}


def follow_goal(bank,session,body):
    from assistant_services import confirmed_goal
    if not isinstance(body,dict) or set(body)!={'action','confirmed'} or body.get('confirmed') is not True or body.get('action') not in ('follow','stop'):
        raise BankError('请明确确认目标跟进操作。')
    with bank.db:
        if body['action']=='stop':bank.db.execute('DELETE FROM wealth_follow_goals WHERE session=?',(session,))
        else:
            goal=confirmed_goal(bank,session)['goal']
            if not goal or not goal.get('required_fen') or not goal.get('due'):raise BankError('当前规划已过期或未确认，请先重新核对目标。')
            bank.db.execute('INSERT OR REPLACE INTO wealth_follow_goals VALUES(?,?,?)',(session,dumps(goal),now().isoformat()))
        bank.audit('WEALTH_GOAL_FOLLOWUP',{'session':session,'action':body['action'],'financial_action':False})
    return wealth_review(bank,session)

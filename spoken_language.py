"""Conservative Chinese banking phrasing helpers; never authorization.

Normalize known verbs and exact monetary expressions. Ambiguous short forms,
multiple amounts, conditionals and negative commands are not guessed.
"""
import re
from decimal import Decimal,InvalidOperation

NUM=r'(?:\d+(?:\.\d{1,2})?|[零〇一二两三四五六七八九十百千万亿]+)'


def yuan_number(value):
    if re.fullmatch(r'\d+(?:\.\d{1,2})?',value):return Decimal(value)
    if not re.fullmatch(r'[零〇一二两三四五六七八九十百千万亿]+',value):return None
    if re.search(r'[百千万亿][一二两三四五六七八九]$',value) or re.search(r'两三|三四|四五|五六|六七|七八|八九',value):return None
    digits=dict(zip('零〇一二两三四五六七八九',(0,0,1,2,2,3,4,5,6,7,8,9)))
    total=section=digit=0
    for c in value:
        if c in digits:digit=digits[c]
        elif c in '万亿':total+=(section+digit)*(10000 if c=='万' else 100000000);section=digit=0
        else:section+=(digit or 1)*{'十':10,'百':100,'千':1000}[c];digit=0
    return Decimal(total+section+digit)


def exact_money(value):
    """An entire, exact amount only. Return integer fen or None, never round."""
    value=re.sub(r'\s','',value)
    m=re.fullmatch('('+NUM+r')([万千]?)(?:元|块钱|块)?(?:(?:('+NUM+r')(?:角|毛)(?:('+NUM+r')分)?)|(?:('+NUM+r')分))?',value)
    if not m:return None
    whole=yuan_number(m[1]);fraction=yuan_number(m[3]) if m[3] else Decimal(0);cent=yuan_number(m[4] or m[5]) if m[4] or m[5] else Decimal(0)
    if whole is None or fraction is None or cent is None or fraction>9 or cent>9:return None
    amount=whole*{'':1,'千':1000,'万':10000}[m[2]]*100+fraction*10+cent
    return int(amount) if amount==int(amount) and 0<amount<=100000000 else None


def amount_text(fen):return str(Decimal(fen)/100)+'元'


def normalize(text):
    if not isinstance(text,str):return text
    text=re.sub(r'给([^，,。；;]{1,25}?)(?:打|汇)(?=[零〇一二两三四五六七八九十百千万\d点钱])',r'给\1转账',text)
    text=re.sub(r'往(1\d{10})转',r'给\1转账',text)
    # Currency must have a unit; do not turn dates, phone numbers or product names into money.
    pattern=re.compile(r'(?<![\d.,负−\-零〇一二两三四五六七八九十百千万亿])('+NUM+r'[万千]?(?:元|块钱|块)(?:(?:'+NUM+r'(?:角|毛)(?:'+NUM+r'分)?)|(?:'+NUM+r'分))?)(?![零〇一二两三四五六七八九\d])')
    text=pattern.sub(lambda m:amount_text(n) if (n:=exact_money(m[0])) is not None else m[0],text)
    text=re.sub(r'明早('+NUM+r')点',lambda m:'明天'+str(int(n))+'点' if (n:=yuan_number(m[1])) is not None and n==int(n) and 0<=n<=23 else m[0],text)
    text=re.sub(r'(转账|转|调到|改成|改为|设为|调整到|提高到|降低到|调高到|调低到|降到)('+NUM+r'[万千]?)(?=(?:房租|租金)?(?:吧|就行)?[。！!]?\s*$)',lambda m:m[1]+amount_text(n) if (n:=exact_money(m[2])) is not None else m[0],text)
    bare=exact_money(text)
    if bare is not None:text=amount_text(bare)
    return text


def entry_tool(text):
    if re.search(r'然后|接着|并且|如果|若|购买|转给|转账|修改|取消|不要|先别|密码|验证码',text):return None
    if re.search(r'为什么|怎么|如何|流程|影响|安全吗|需要什么',text):return None
    if re.search(r'卡号',text) and re.search(r'忘|查|看|多少|是什么',text):return 'account_details_entry'
    if re.search(r'开户行|开户支行|哪家支行|哪里开|哪儿开',text) and re.search(r'查|看|哪|是什么',text):return 'account_details_entry'
    if re.search(r'流水',text) and re.search(r'拉份|拉一份|打印|导出|下载|打份|打一份',text):return 'statement_entry'
    return None


def product_comparison(text,products):
    matches=[p for p in products if p['name'] in text]
    return len(matches)>=2 and bool(re.search(r'哪个|哪款|更|相比|对比|比较|区别|差别|方便',text)) and not bool(re.search(r'申购|买入|转账|转给|赎回\s*\d',text))


def pause_or_cancel(text):
    if re.search(r'怎么|如何|会不会|是否|为什么|影响|如果|假如|然后|接着|改成|改为',text):return None
    value=re.sub(r'[\s，,。！!？?]','',text)
    if re.fullmatch(r'(?:算了|那|这笔|这次|先|请|帮我|等一下)*(?:暂时|暂|先)?(?:不转了|别转了|别转|不要转了|不办了|别办了|不买了|不赎回了|暂停一下|暂停办理|缓缓|缓一缓)(?:吧)?',value):return 'pause'
    if re.fullmatch(r'(?:算了|请|帮我|这笔|这次)*(?:取消办理|取消这笔转账|取消本次操作|不办了取消吧)',value):return 'cancel'
    return None


def hide_internal_contacts(message,contacts):
    for c in contacts:
        label=c['name']+('（'+c['alias']+'）' if c.get('alias') else '')
        message=re.sub(r'(?<![A-Za-z0-9])'+re.escape(c['id'])+r'(?![A-Za-z0-9])',label,message)
    return message


def balance_question(text):
    value=re.sub(r'[\s？?。！!]','',text)
    return bool(re.fullmatch(r'(?:请|麻烦)?(?:帮我|替我)?(?:查一下|查下|查|看看|看下)?(?:我(?:的)?(?:这张)?)?(?:银行卡|这张卡|卡|账户)(?:里|上)?(?:现在)?(?:还剩下|还剩|还有|剩余|剩|能动用的钱|可用余额)(?:多少钱|多少|的钱有多少|有多少|多少余额)(?:了|呢)?',value))


def first_question(message):
    lines=[line.strip() for line in message.splitlines() if line.strip()]
    if len(lines)>1 and all(line.endswith(('？','?')) for line in lines):return lines[0]
    return message


def spending_period(text):
    from planner import RELATIVE_PERIOD,period
    from banking import now
    if not re.search(r'消费|花了|花销|花费|开销|账单|钱都花|伙食',text):return None
    if re.search(r'转账|转给|转出|申购|购买|买入|赎回|挂失|取消订阅|修改|不要查询|先别查询',text):return None
    periods=set(re.findall(RELATIVE_PERIOD,text));explicit=re.findall(r'\d{4}-\d{2}-\d{2}',text)
    if len(periods)>1 or not periods and len(explicit) not in (1,2):return None
    bounds=period(text)
    if bounds['end']>now().date().isoformat() and bounds['start']<=now().date().isoformat():bounds['end']=now().date().isoformat()
    return bounds


def funds_equivalent_condition(text,contacts):
    """Only 'enough X, transfer X' equals the bank's live balance check.

    Other thresholds, branches, unknown recipients and different amounts are
    deliberately unsupported; they cannot silently become unconditional writes.
    """
    m=re.fullmatch(r'(?:先(?:查|查询|看看)(?:一下)?(?:能用的钱|可用余额|余额)[，,；;])?够('+NUM+r')(?:元|块)?就给([\u4e00-\u9fff]{1,20}?)转(?:账)?('+NUM+r')(?:元|块)?[，,；;]不够(?:别动|不转|别转)[。！!]?',text)
    if not m:return None
    threshold,amount=exact_money(m[1]),exact_money(m[3])
    matches=[c for c in contacts if m[2] in (c['name'],c.get('alias'))]
    if threshold is None or amount!=threshold or len(matches)!=1:return None
    return {'amount':amount,'name':matches[0]['name'],'target':matches[0]['id']}


def bind_schedule(proposal,text,contacts):
    """A model cannot drop a supplied future time and propose an instant debit."""
    if not isinstance(proposal,list):return proposal,False
    writes=[n for n in proposal if n.get('tool') in ('transfer','schedule_transfer')]
    if not writes or not re.search(r'预约|定时|(?:明天|明早|后天|下周|下个?月).*(?:转|打|汇)',text):return proposal,False
    from planner import rule_tool
    if re.search(r'然后|接着|最后|并且|[;；]',text):
        chunks=[s.strip(' ，。') for s in re.split(r'然后|接着|[;；]|[，,](?:再|最后|接下来)',text) if s.strip(' ，。')]
        requests=[r for s in chunks if (r:=rule_tool(s,contacts)) and r[0] in ('transfer','schedule_transfer')]
        if len(requests)==len(writes) and any(r[0]=='schedule_transfer' for r in requests):
            ordered=[];done=set()
            while len(done)<len(proposal):
                ready=next(n for n in proposal if n['id'] not in done and all(d in done for d in n['depends_on']))
                done.add(ready['id'])
                if ready in writes:ordered.append(ready)
            for n,(tool,args) in zip(ordered,requests):n['tool']=tool;n['args']={**{k:v for k,v in n['args'].items() if k=='memo'},**args}
            return proposal,True
        if any(n['tool']=='transfer' for n in writes):return {'dialogue':{'kind':'clarify','message':'这条需求包含未来时间和多项操作，请明确各笔转账的日期与时刻，不能按即时转账办理。'}},True
        return proposal,False
    requested=rule_tool(text,contacts)
    if len(writes)==1 and requested and requested[0]=='schedule_transfer':
        node=writes[0];changed=node['tool']!='schedule_transfer' or any(node['args'].get(k)!=v for k,v in requested[1].items())
        node['tool']='schedule_transfer';node['args']={**node['args'],**requested[1]}
        return proposal,changed
    if any(n['tool']=='transfer' for n in writes):
        return {'dialogue':{'kind':'clarify','message':'你提到了未来转账，请明确日期与时刻；未创建即时转账。'}},True
    return proposal,False

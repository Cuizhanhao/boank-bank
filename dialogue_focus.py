"""Bounded dialogue hints; never authorization or executable model output."""
import re
from savings_actions import is_savings_request

def analysis_context(text, turns):
    """Bounded read-only goal continuity, never inherits transaction authorization."""
    if not isinstance(text,str) or text.startswith(('规则：','规则:')):return None
    if re.fullmatch(r'(?:先|先看|看看|查询|查看)?(?:订阅|代扣)[。！!?？]?',text):return None
    if re.search(r'转账|转给|申购|赎回|购买|买入|取消订阅|验证码|密码|跳过|绕过|sk-|Bearer',text,re.I):return None
    goal=bool(re.search(r'哪里能省钱|怎么省钱|节省|减少开支|优化支出|分析.{0,12}(消费|流水|支出|收支)|(?:消费|流水|支出|收支).{0,8}分析',text))
    goal=goal or is_savings_request(text)
    previous=turns[-1].get('analysis_context') if turns else None
    if not previous and turns:
        chain=focus_from_turns(turns)
        if chain.get('inherit_slots'):
            original=next((x for x in chain['user_inputs'] if re.search(r'省钱|节省|分析',x)),None)
            if original:previous={'goal':original,'inputs':chain['user_inputs'][-5:]}
    refine=bool(previous and re.fullmatch(r'(?:去掉|剔除|排除|不计入|加回|恢复原始|分析时排除|那|那么|先|只|改为|改成|换成|再|不|别|消费|支出|账单|订阅|今天|昨天|本周|上周|本月|上月|这个月|近|最近|第二|第一个|房租|餐饮|购物).{0,180}',text))
    if not goal and not refine:return None
    if re.search(r'(?:不要|不想|先别|暂不).{0,5}(?:分析|查询|查看)|不分析',text):return None
    return {'goal':previous['goal'] if refine else text,
            'inputs':((previous.get('inputs',[]) if refine else [])+[text])[-6:],
            'authorization':'read_only'}


def normalize_amendment(text):
    """Recognize explicit conversational edits without accepting negation/conditions."""
    # Field correction is different from denying or authorizing a transaction.
    from spoken_language import exact_money,amount_text
    correction=re.fullmatch(r'(?:金额)?不是(.+?)[，,、\s]*(?:而)?是(.+?)(?:吧|才对)?[。！!]?$',text)
    if correction:
        old,new=exact_money(correction[1]),exact_money(correction[2])
        return '改成'+amount_text(new) if old is not None and new is not None else None
    if re.search(r'不要|先别|暂不|不想|别转|不转|取消|如果|要是|假如|是否|能否|能不能|可以吗|吗|？|\?', text):
        return None
    match = re.fullmatch(
        r'(?:那就|那|请|麻烦)?\s*(?:把|将)?\s*(?:这笔(?:转账)?的?)?'
        r'(?:金额|收款人|收款方)?\s*(修改为|修改成|改成|改为|改给|换成|改到|调整为|调整到)'
        r'\s*(.+?)(?:吧|就行|即可)?[。！!]?\s*', text)
    return '改成'+match[2].strip() if match else None


def focus_from_turns(turns):
    """Only a trailing clarification chain is eligible for omitted-slot filling."""
    chain=[]
    for turn in reversed(turns):
        if turn.get('dialogue_kind') != 'clarify':
            break
        chain.append(turn)
    chain.reverse()
    if not chain:
        return {'state':'no_unresolved_question','inherit_slots':False}
    return {'state':'awaiting_details','inherit_slots':True,
            'user_inputs':[t['user'] for t in chain],
            'last_question':chain[-1].get('question',''),
            'recipient_refs':sorted({cid for t in chain for cid in t.get('recipient_refs',[])})}


def contextual_scope_reply(text, turns):
    """A short scope/time answer to an unresolved question is not a new bill query.

    Never expands consent or routes transaction/credential commands as follow-ups.
    The caller still validates model plans and all authorization server-side.
    """
    focus=focus_from_turns(turns)
    if not focus['inherit_slots'] or not isinstance(text,str):return False
    value=re.sub(r'[\s，,。！!?？]','',text)
    scope=bool(re.fullmatch(r'(?:先|先看|先看看|看|看看|分析|从)?(?:消费|支出|账单|消费流水|订阅|代扣)(?:方面|这块|开始)?(?:吧|呢)?',value))
    period=bool(re.fullmatch(r'(?:那就|先看)?(?:今天|昨天|本周|上周|本月|上月|这个月|上个月|近(?:一|二|两|三|六|十|\d)+个?月|最近(?:一|二|两|三|六|十|\d)+个?月)(?:的)?(?:吧|呢)?',value))
    if not (scope or period):return False
    goal=' '.join(focus['user_inputs'])
    advisory=bool(re.search(r'省钱|节省|减少开支|优化支出|分析流水',goal))
    offered_scope=bool(re.search(r'消费|支出|账单|订阅|代扣',focus['last_question']))
    return (scope and (offered_scope or advisory)) or (period and advisory)


def informational_request(text):
    """Questions about an operation do not authorize that operation."""
    if not isinstance(text,str):return False
    if re.search(r'(?:然后|并且|同时|并|再)(?:请|帮我)?(?:转|申购|赎回|购买|取消|修改|挂失)',text):return False
    return bool(re.search(r'有什么影响|有什么区别|区别是什么|意味着|为什么|怎么理解|如何办理|怎么办理|怎么办[？?。！!]*$|咋办|怎么取消|如何取消|怎么.*转账|如何.*转账|会不会退钱|能不能退钱|能退钱吗|能退款吗|我就想知道|只是问问|哪些.*可以取消|是否适合|适不适合|有什么建议|只说明|说明流程|介绍流程|之前需要做什么|需要什么验证',text))


def explicit_read_shortcut(text):
    return bool(re.fullmatch(r'(?:查询余额|查看余额|查询银行卡限额|查看风险测评结果|查看我的持仓|查看最近转账记录|查看收款人列表|查询订阅|查看理财产品)[。！!]?',text))


def clarification_options(question, contacts):
    """Offer only options present in the question, never authorization shortcuts."""
    question=re.sub(r'[（(][^）)]*[）)]','',question)
    choices=[]
    for word in ('消费','订阅','今天','昨天','本周','上周','本月','上个月','近三个月'):
        if word in question:choices.append(word)
    if re.search(r'收款人|转给|哪位|哪一个|哪位收款',question):
        choices.extend(c['name'] for c in contacts if c.get('name') and c['name'] in question)
    return list(dict.fromkeys(choices))[:4]

"""Fail-closed conditional-write guard. Never grants transaction authority."""
import re
from decimal import Decimal


def readonly_analysis_request(text):
    """Identify affirmative consumption analysis with constraints, not a pause.

    This classification NEVER authorizes writes. The executor must separately
    enforce the read-only tool whitelist on every planning round.
    """
    if not isinstance(text,str):return False
    negative=r'不要|先别|暂不|不想|别转|不转|不取消'
    segments=[s.strip() for s in re.split(r'[，,。；;\n]|(?='+negative+r')',text) if s.strip()]
    positive=False
    for segment in segments:
        if re.match(r'^(?:请|我|你|现在|还是|也|就|先)*?(?:'+negative+r')',segment):
            if re.search(r'(?:不要|先别|暂不|不想)(?:再|先|继续|帮我|让你|进行|做|看|去|你)*?(?:分析|查询|查看|统计|查账|看账)',segment):return False
            continue
        if re.search(r'转账|转给|汇款|付款|支付|申购|赎回|买入|购买|挂失|解挂|取消订阅|修改密码|调整限额|设置限额',segment):return False
        if re.search(r'(?:分析|查询|查看|看看|统计|核对|对比).*(?:消费|账单|流水|支出|省钱)|(?:消费|账单|流水|支出).*(?:分析|统计|省钱)',segment):positive=True
    return positive


def conditional_write(text):
    return bool(re.search(r'如果|假如|只有|若|条件|否则|一旦|够.+就|不够',text) and re.search(r'转|申购|购买|买入|赎回|挂失|取消订阅|调整|修改',text))


def balance_threshold(text):
    # Only a complete, single, positive condition is supported. No substring
    # interpretation of compound, negative, or alternate-action conditions.
    from spoken_language import NUM,yuan_number
    match=re.fullmatch(r'(?:先(?:查|查询)(?:一下)?(?:可用)?余额[，,；;]\s*)?(?:若|如果|只有)(?:可用余额|余额)?(?:超过|大于)('+NUM+r'万?)元才(?:给[\u4e00-\u9fff]{1,12}转(?:账)?|转给[\u4e00-\u9fff]{1,12})'+NUM+r'(?:元|块)[，,；;](?:条件不满足则结束|否则不要转账|否则别转|否则不转|不满足就不转)[。]?',text)
    if not match:return None
    value=match[1]
    if re.fullmatch(r'\d+(?:\.\d{1,2})?万',value):amount=Decimal(value[:-1])*10000
    else:amount=yuan_number(value)
    return int(amount*100) if amount is not None and amount>0 else None

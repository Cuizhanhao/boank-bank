"""Standalone ledger browsing, distinct from advice and protected statement export."""
import calendar
import re
from datetime import timedelta
from banking import now, BankError

def recent_months(today, months=3):
    index=today.year*12+today.month-1-months
    year,month=divmod(index,12);month+=1
    return today.replace(year=year,month=month,day=min(today.day,calendar.monthrange(year,month)[1]))

def browse_request(text):
    if not isinstance(text,str):return None
    value=re.sub(r'^规则[:：]\s*','',text.strip())
    # Only used for a validated standalone ledger query; other intents still go
    # through the planner, including analysis and contextual one-word replies.
    value=re.sub(r'输出|之处','支出',value)
    if not re.search(r'账单|流水',value) and not (
        re.search(r'收入|支出|收支',value) and
        re.search(r'查询|查一下|查下|查看|看看|看一下|查|看',value)
    ):return None
    if re.search(r'分析|解读|统计|对比|比较|趋势|省钱|建议|为什么|怎么|如何|打印|导出|下载|拉份|打份|转账|申购|赎回|取消|不要|先别|然后|接着|并且|如果|设置|提醒|排除|剔除|恢复',value):return None
    from planner import period,RELATIVE_PERIOD
    today=now().date()
    dates=re.findall(r'\d{4}-\d{2}-\d{2}',value)
    months=re.search(r'(?:近|最近)([一二三六]|\d+)个?月',value)
    days=re.search(r'(?:近|最近)(\d+)天',value)
    rest=re.sub(r'\d{4}-\d{2}-\d{2}|20\d{2}年\d{1,2}月|(?:近|最近)(?:[一二三六]|\d+)个?月|(?:近|最近)\d+天|'+RELATIVE_PERIOD,'',value)
    if not re.fullmatch(r'(?:请|麻烦|帮我|给我|我想|我要|想|查询|查一下|查下|查看|看看|看一下|查|看|一下|下|我的|我|账户|银行|详细|明细|交易|收支|收入|支出|的|账单|流水|记录|到|至|从|最近|全部|所有|吧|[\s，,。？?！!])*',rest):return None
    if len(dates)>2:raise BankError('请提供一个账单日期范围。')
    if dates or re.search(RELATIVE_PERIOD,value) or re.search(r'20\d{2}年\d{1,2}月',value):
        bounds=period(value)
        if not dates and bounds['start']<=today.isoformat():bounds['end']=min(bounds['end'],today.isoformat())
    elif months:
        count=int(months[1]) if months[1].isdigit() else {'一':1,'二':2,'三':3,'六':6}[months[1]]
        if not 1<=count<=12:raise BankError('账单日期范围最多一年。')
        bounds={'start':recent_months(today,count).isoformat(),'end':today.isoformat()}
    elif days:
        count=int(days[1])
        if not 1<=count<=366:raise BankError('账单日期范围最多366天。')
        bounds={'start':(today-timedelta(days=count-1)).isoformat(),'end':today.isoformat()}
    else:bounds={'start':recent_months(today).isoformat(),'end':today.isoformat()}
    direction='income' if '收入' in value and '支出' not in value else 'outflow' if '支出' in value and '收入' not in value else 'all'
    return {**bounds,'direction':direction}

def browse(bank,session,args):
    with bank.lock,bank.db:
        result=bank.report(args['start'],args['end'])
        from spending_insights import remember
        remember(bank,session,result['report'])
        result.pop('bill_visualization',None)
        result.update(message='以下是所选期间的交易明细，可筛选收入、支出，或继续分析本期账单。',query_topic='bill_records',bill_display='records',bill_direction=args.get('direction','all'))
        return result

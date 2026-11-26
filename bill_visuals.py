"""Chart-ready facts from a completed bill query, never model-generated amounts."""
from datetime import date, timedelta
import re


def category_question(request):
    if re.search(r'不要|先别|不想|不把|总支出|总消费|全部|各类|占比',request):return False
    return bool(re.search(r'(?:吃饭|饭钱|伙食|餐饮|交通|购物|医疗|教育)(?:费|方面|上|的)?(?:一共|总共|共)?(?:花了多少|花费|花销|开销|支出|消费了多少)',request))


def visualization(report, request=''):
    start,end=report['start'],report['end']
    expenses=[r for r in report['transactions'] if r['kind']=='expense' and r['amount']<0]
    # A category restriction filters all chart dimensions consistently.
    names=list(report.get('categories',{}))
    restriction=re.split(r'只看|仅看|只分析|仅分析',request)[-1]
    restricted=restriction!=request
    if not restricted and category_question(request):restriction=re.sub(r'吃饭|饭钱|伙食','餐饮',request);restricted=True
    names=list(set(names)|{'餐饮','交通','购物','订阅','生活缴费','医疗','教育','住房','娱乐'})
    selected=sorted(n for n in names if n and n in restriction) if restricted else []
    if selected:
        expenses=[r for r in expenses if r['category'] in selected]
    else:selected=[]
    categories={};daily={}
    for row in expenses:
        amount=-row['amount'];category=row['category'] or '未分类'
        categories[category]=categories.get(category,0)+amount
        day=row['at'][:10];daily[day]=daily.get(day,0)+amount
    days=(date.fromisoformat(end)-date.fromisoformat(start)).days+1
    granularity='月' if days>62 else '周' if days>21 else '日'
    explicit=re.findall(r'每天|每日|按天|逐日|每周|按周|每月|逐月|按月',request)
    if explicit:granularity='日' if explicit[-1] in ('每天','每日','按天','逐日') else '周' if explicit[-1] in ('每周','按周') else '月'
    trend={}
    for day,amount in sorted(daily.items()):
        d=date.fromisoformat(day)
        key=day[:7] if granularity=='月' else (d-timedelta(days=d.weekday())).isoformat() if granularity=='周' else day
        trend[key]=trend.get(key,0)+amount
    income=sum(r['amount'] for r in report['transactions'] if r['kind']=='income' and r['amount']>0)
    expense=sum(categories.values())
    flagged=[r for r in expenses if r['amount']<=-300000]
    comparison=report.get('comparison')
    if selected:comparison=None  # The stored comparison is for all categories.
    kind=('anomaly' if re.search(r'异常|大额消费|待核对|可疑',request) else
          'cashflow' if re.search(r'收支|收入|结余|进账',request) else
          'category' if re.search(r'占比|构成|分类分布',request) else
          'comparison' if re.search(r'环比|对比|比较|增减|增长|下降|比上',request) else
          'trend' if re.search(r'趋势|走势|每天|每日|每周|按天|按周|逐月|每月|近三个月|近3个月',request) else 'category')
    return {'version':1,'kind':kind,'start':start,'end':end,'unit':'fen',
            'expense':expense,'income':income,'count':len(expenses),'categories':categories,
            'trend':[{'label':k,'amount':v} for k,v in sorted(trend.items())],'granularity':granularity,
            'cashflow_available':not selected,'category_filter':selected,
            'comparison':comparison,'anomaly':{'count':len(flagged),'amount':sum(-r['amount'] for r in flagged)},
            'note':'仅统计本地已记录消费；转账、理财申购赎回和期初余额不计为消费或收入。无记录不代表实际没有发生。'}

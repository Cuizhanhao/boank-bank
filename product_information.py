"""Dated synthetic product display facts. Never used to predict or settle returns."""
from datetime import date

FIXTURES={'p1':('稳健理财',1.052),'p2':('稳健理财',1.085),'p3':('固收+',1.128),
          'p4':('基金',1.189),'p5':('基金',1.078),'p6':('基金',0.945),'p7':('基金',1.112)}


def performance(product_id):
    if product_id not in FIXTURES:return None
    group,nav=FIXTURES[product_id];start=date(2023,1,1);end=date(2026,9,30)
    rate=(nav**(365/(end-start).days)-1)*100
    return {'group':group,'start':start.isoformat(),'end':end.isoformat(),'nav':nav,'rate':round(rate,6),
            'annualized_percent':f'{rate:.2f}','metric':'成立以来年化收益率','simulated':True,
            'source':'local_synthetic_nav_v1','notice':'虚构演示，不代表真实业绩或未来收益，不参与结算或推荐排序。'}

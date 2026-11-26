"""One explicit simulator rule. Bank calendars/cut-offs need a real adapter."""
from datetime import datetime,timedelta
from banking import BankError,TZ


def arrival(product,submitted,unlock_at=None):
    if not isinstance(product,dict) or type(product.get('settlement_days')) is not int or not 0<=product['settlement_days']<=365:
        raise BankError('产品到账规则待核对，不能推测到账日期。')
    if submitted.tzinfo is None:raise BankError('受理时刻须包含时区。')
    start=submitted.astimezone(TZ)
    if unlock_at:
        try:
            unlock=datetime.fromisoformat(unlock_at)
            if unlock.tzinfo is None:raise ValueError()
            start=max(start,unlock.astimezone(TZ))
        except (ValueError,TypeError):raise BankError('持仓解锁记录待核对。') from None
    return start+timedelta(days=product['settlement_days'])

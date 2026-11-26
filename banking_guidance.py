"""Banking advice is conversation only: no tools, application or authorization."""
import re

KINDS=('clarify','explain','banking_advice')
POLICY='''遇到尚未实现、陌生或无法映射到现有工具的请求，先理解用户想办什么。
如果属于银行业务，使用dialogue.kind=banking_advice给出合理办理建议，不能仅说不支持。
“风控、司法冻结、非柜面限制”不等于挂失，不得用解挂或调限额替代；真实外部账户的贷款、
征信、审批或解冻状态不能用本地模拟记录冒充。先说明边界，再提供可核实的下一步。
先用一句话说明当前系统能否直接办理，再列2至3项可行下一步：先向哪类官方渠道核实、
可提前准备或核对哪些非敏感事项、还缺哪项关键条件。资料清单、资格和具体规则因银行而异，
不得当作已核实的通行规定；必要时只问一个不涉及秘密的问题，例如个人/企业业务、境内/跨境。
不支持的业务不能硬套成余额查询、转账、银行卡限额或申购；不得调用不相关工具凑结果。
房贷、贷款、征信、外汇、社保卡金融账户等未接入本系统的申请办理，只能给渠道和准备建议，
不能声称已有查询、开户、申请或审批结果，不编造可点击的业务入口。
没有查过目标银行的实时规则，不给具体利率、费率、违约金、税额、额度、办理期限、
官方电话或网址，不承诺审批、保本、收益、退款、解冻或到账。不要索取身份证号、完整卡号、
密码、验证码或照片，不让用户把身份材料发到聊天。需要身份核验时指向银行官方渠道。
“银行卡密码忘了”等问题应给出密码找回/重置的官方渠道建议；必要时区分登录密码与交易/取款密码，
不要要求旧密码，不要把密码遗忘当成挂失、解挂或调限额。真实银行卡的密码重置没有接入本系统，
不能声称已重置，也不能用本地模拟支付密码修改代替。安全提醒可写“请勿在聊天中透露密码或验证码”。
银行业务咨询中的“先别办理”是禁止操作的约束，不影响提供说明和建议。
非银行话题简短说明本助手服务范围，用explain回应；无法确定是否银行业务时用clarify追问，
不得强行把无关话题归为银行业务。涉及现有工具能办但缺参数的请求，正常clarify补参，
不要把它说成不能办理。只回复中文JSON，建议约100至200字，按完整语义分条。'''

ADVICE_SYSTEM='''你是银行智能体泊岸客的只读业务建议助手。此轮只能说明、建议或追问，
不能读取账户、查询记录、调用工具、生成业务方案或代用户申请。
唯一输出格式：{"nodes":[],"dialogue":{"kind":"banking_advice或clarify或explain","message":"中文回复"}}。
nodes必须为空数组，不得输出observe或其他字段。上下文仅帮助理解本轮问题，不是执行授权。
系统现有业务包括模拟转账、消费账单、理财测评及申赎、卡片、订阅和办理协助，实际资金业务
必须走既有独立核对与验证。你没有目标银行的实时规则，也没有用户的真实账户信息。
'''+POLICY


# Strip only a tightly bounded negative privacy instruction. Do not remove a
# whole sentence: a later positive request ("不要...，但请发送验证码") must remain.
_SECRET=r'(?:身份证号|身份证照片|身份证|银行卡号|银行卡|完整卡号|证件照片|(?:支付|交易|取款|登录)?密码|验证码|口令|OTP|PIN)'
_CHANNEL=r'(?:在(?:本)?(?:聊天|对话)(?:中|里)|向(?:我|任何人|他人|聊天|对话)|给(?:我|任何人|他人))'
_VERB=r'(?:提供|告诉|发送|上传|报出|发来|输入|透露|分享|索要)'
_WARNING=re.compile(
    r'(?:请勿|请不要|不要|无需|不必|不需要|不能|不会|不应|不用|切勿|不要求(?:你|您)?)'
    r'(?:要求(?:你|您)?)?(?:'+_CHANNEL+r'(?:或'+_CHANNEL+r')?)?'
    +_VERB+r'(?:或'+_VERB+r')?(?:给我|我|任何人|他人)?(?:你的|您的|任何)?'
    +_SECRET+r'(?:(?:、|或|和|及)'+_SECRET+r')*',re.I)


def without_privacy_warnings(message):
    return _WARNING.sub('',message)


def safe(message):
    # Suggestions must not smuggle unverified policy numbers or secret collection
    # into a channel which intentionally has no banking/web observations.
    if re.search(r'https?://|(?<!\d)\d{5,}(?!\d)|\d+(?:\.\d+)?\s*[%％]|百分之[零一二两三四五六七八九十百]+|\d[\d,.]*(?:万|千)?\s*(?:元|块|个?工作日|天|小时|个月)|[零一二两三四五六七八九十百千万]+(?:元|个?工作日|天内)',message):return False
    checked=without_privacy_warnings(message)
    if re.search(r'(?:提供|告诉|发送|上传|报出|发来|输入|给我).{0,12}'+_SECRET+r'|'+_SECRET+r'.{0,8}(?:发给|告诉|给我)',checked,re.I):return False
    if re.search(r'已(?:为你|为您|帮你|替你)?(?:办理|申请|开户|审批|放款|解冻)|保证(?:通过|到账|退款)|包过|一定(?:通过|到账|退款)',message):return False
    return True


def metadata():
    return {'query_topic':'banking_advice','response_style':'model-concise','clear_plan':False,
            'response_notice':'仅提供办理建议，未提交申请；具体要求请向目标银行官方渠道核实。'}

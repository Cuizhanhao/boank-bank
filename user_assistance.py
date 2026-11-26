"""Local, read-only service guidance grounded in current records.

No model claims, credentials, automatic confirmation, or external bank status.
"""
import json
import re
from banking import now
from bank_v2 import LABELS


def assist(agent,session,text):
    if not isinstance(text,str):return None
    text=text.strip().rstrip('。？！!?')
    bank=agent.bank
    # Prioritize advisory guidance over the broad existing '客服' handoff route.
    signals=[]
    if '安全账户' in text and re.search(r'转|汇|付款',text):signals.append('对方要求向所谓“安全账户”转钱')
    if re.search(r'共享屏幕|屏幕共享|远程控制',text) and re.search(r'转账|验证码|密码|银行卡|退款',text):signals.append('共享屏幕或远程控制涉及账户操作')
    if re.search(r'刷单|返利|解冻金|解冻费',text) and re.search(r'转账|汇款|先交|付款|垫付',text):signals.append('刷单返利或先付解冻费用')
    if signals:
        return {'message':'发现需要警惕的描述：'+ '；'.join(signals)+'。\n本次仅提供风险提醒，没有新建或执行交易，也没有冻结账户或撤销已有任务。\n请先停止按对方指示操作，通过银行官方 App 或银行卡上公布的联系方式独立核实；不要向聊天对象提供支付密码或验证码。\n这只是本地规则提示，不能确定对方身份或判断所有诈骗。',
                'assistance':'safety','suggested_actions':['查看办理进度','人工接管']}

    if re.fullmatch(r'(?:请|帮我)?(?:看看|查一下|查询|查看)?(?:办理进度|转账进度|刚才的转账状态|刚才转账成功了吗|钱转出去了吗|有没有扣款|办理到哪一步了|转账到账了吗)',text):
        with bank.lock:
            from planner import READ_TOOLS
            rows=bank.db.execute('SELECT * FROM workflows WHERE session=? ORDER BY created DESC,rowid DESC LIMIT 50',(session,)).fetchall()
            row=next((r for r in rows if any(n['tool'] not in READ_TOOLS for n in json.loads(r['nodes']))),None)
            if not row:return {'message':'当前会话没有可核对的办理记录。\n不能据此判断其他会话或真实银行卡是否扣款；请核对对应流水，不要重复提交。','assistance':'status','suggested_actions':['打印流水']}
            nodes=json.loads(row['nodes']);lines=['以下是当前会话最近一次办理记录（本地模拟）：']
            for i,n in enumerate(nodes,1):
                p=bank.db.execute('SELECT * FROM plans WHERE id=? AND session=?',(n.get('plan_id'),session)).fetchone() if n.get('plan_id') else None
                if p:
                    if p['status']=='pending':
                        label='方案已过期，未执行' if p['expires']<=now().isoformat() else '等待你核对与验证，尚未执行'
                    else:label=bank.public_plan(p).get('outcome_label',p['status']) if p['status']=='executed' else {'cancelled':'已取消，未执行','superseded':'已被新方案替代，未执行','expired':'已过期，未执行'}.get(p['status'],'未完成，请核对')
                else:
                    label={'done':'查询或步骤已完成','waiting':'等待确认','pending':'尚未执行','failed':'步骤受阻，未完成'}.get(n['status'],'请核对当前状态')
                    if n['status']!='done':label={'cancelled':'已取消，未执行','paused':'已暂停，尚未执行','handoff':'等待本机人工处理，尚未执行'}.get(row['status'],label)
                title=LABELS.get(n['tool'],{'balance':'查询余额','bills':'查询账单','cards':'查询卡片','products':'查询产品','calculate':'计算'}.get(n['tool'],'业务'))
                lines.append(f'第{i}步 · {title}：{label}。')
            lines.append('本次只核对状态，没有重试交易；预约已创建不等于到账，真实银行到账需以银行回执为准。')
            return {'message':'\n'.join(lines),'assistance':'status','suggested_actions':['打印流水','人工接管']}

    if re.fullmatch(r'(?:请问|为什么|为啥)(?:还)?(?:需要|要|让我)(?:输入)?(?:验证码|支付密码|验证)|(?:为什么转不了|转账限额是什么意思|强验证是什么意思)',text):
        with bank.lock:
            row=bank.db.execute("SELECT * FROM plans WHERE session=? AND status='pending' ORDER BY created DESC LIMIT 1",(session,)).fetchone()
            lines=['验证用于确认操作意愿，助手不能代你确认或跳过验证。']
            if row:
                p=json.loads(row['payload']);lines.append('当前方案原因：'+bank.policy_reason(p))
                if p['kind'] in ('transfer','schedule_transfer'):
                    lines.append('本次使用模拟验证码验证，无需再输入支付密码。' if bank.level(p)=='red' else '本次需要在专用窗口输入支付密码，不要发到聊天里。')
            else:lines.append('当前没有待确认方案，无法确定你遇到的具体限制；可先查询卡片限额。')
            if bank.account()['locked']:lines.append('当前模拟账户处于安全锁定状态，请申请本机人工接管核查；工单不会自动解锁。')
            lines.append('本项目验证码仅为本地演示，不是真实银行短信。')
            return {'message':'\n'.join(lines),'assistance':'verification','suggested_actions':['查询银行卡限额','查看办理进度','人工接管']}

    if re.fullmatch(r'(?:请|麻烦)?(?:帮我|我要|我想)?(?:交|付|缴)(?:一下)?(?:房租|租金)',text):
        return {'message':'可以帮你准备房租转账。请先选择收款人，再填写金额；不会默认把钱转给备注为房东的人。','transfer_intent':{'relationship':'unspecified','label':'房租转账'},'assistance':'entry'}
    if re.fullmatch(r'(?:请|麻烦)?(?:帮我|我要|我想)?(?:打印|导出|下载|开具)(?:一下|一份)?(?:银行|账户|交易|收支)?流水(?:明细|证明)?',text):
        return {'message':'先选择流水类型和日期，再核对与验证。这里只提供模拟流水，不是银行证明。','ui_action':'statement','assistance':'entry'}
    if re.fullmatch(r'(?:我)?(?:找不到入口|不会操作|不知道怎么用|看不懂怎么操作)',text):
        return {'message':'不用找菜单，可以直接说你想办什么。\n例如“我想交房租”或“帮我导出交易流水”；我会先补齐必要信息，不直接动用资金。','assistance':'entry','suggested_actions':['我要转账','打印流水','我要理财','人工接管']}
    return None

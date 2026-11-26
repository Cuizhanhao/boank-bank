"""Read-only assessment grounding; never expose questionnaire answers to a model."""
import re
from risk_assessment import LABELS


def is_assessment_query(text):
    if re.search(r'持仓|余额|账单|银行卡限额|产品列表|收款人',text):
        return False
    if re.search(r'然后|接着|并且|如果|申购|购买|转账|重新测评|开始测评|不要|不查', text):
        return False
    return bool(re.search(r'风险(?:测评|评估|承受能力|等级)|测评(?:结果|记录|等级|有效期)', text)
                and re.search(r'查|看|我的|多少|什么|到期|过期|有效|重测|记录|结果', text))


def assessment_facts(bank):
    account = bank.account()
    assessment = account['assessment']
    return {'record_exists': bool(assessment.get('assessed_at')),
            'valid': assessment['valid'], 'level': account['risk'] if assessment.get('assessed_at') else None,
            'label': LABELS.get(account['risk']) if assessment.get('assessed_at') else None,
            'assessed_at': assessment.get('assessed_at'), 'expires_at': assessment.get('expires_at'),
            'eligible': bool(assessment.get('eligible')), 'lowest': bool(assessment.get('lowest')),
            'demo': bool(assessment.get('demo'))}


def assessment_result(bank):
    facts = assessment_facts(bank)
    if not facts['record_exists']:
        lines = ['尚未查询到你的风险测评记录。', '购买理财产品前，请先完成风险测评。']
    else:
        lines = [f"{'当前' if facts['valid'] else '上次'}测评等级：C{facts['level']} · {facts['label']}。",
                 f"测评日期：{facts['assessed_at'][:10]}；有效期至：{facts['expires_at'][:10]}。",
                 '测评仍在有效期内，暂不需要重新测评；个人情况变化时建议重新评估。' if facts['valid'] else
                 '该记录已过期或不符合当前测评版本，购买理财前需要重新测评。']
        if not facts['eligible'] or facts['lowest']:
            lines.append('当前适当性条件不支持直接申购，请先核实测评及产品要求。')
        if facts['demo']:
            lines.append('该等级由演示一键演示生成，不代表本人实际风险承受能力；可重新填写问卷覆盖。')
    lines.append('以上来自本地模拟测评记录，不代表持牌机构的适当性意见。')
    bank.audit('TOOL_RESULT', {'tool': 'assessment_status', 'facts': facts})
    return {'message': '\n'.join('- '+line for line in lines), 'view': 'overview',
            'query_topic': 'assessment_status',
            'suggested_actions': ['查看理财产品', '重新风险测评'] if facts['valid'] else ['重新风险测评']}

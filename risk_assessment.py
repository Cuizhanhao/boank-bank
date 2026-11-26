"""SAC reference dimensions, with explicitly LOCAL, uncalibrated demo scoring.

Not an official questionnaire or a licensed institution's suitability opinion.
"""
VERSION = 'boan-broker-reference-2026-v2'
LABELS = {1: '保守型', 2: '谨慎型', 3: '稳健型', 4: '积极型', 5: '激进型'}
SOURCE = 'https://www.huajinsc.cn/HJ_GW_001/a/20260522/62798.html'
SOURCES = [
    {'title':'华金证券：2026年适当性匹配与问卷入口','url':SOURCE},
    {'title':'中金财富：风险承受能力评价方法','url':'https://www.ciccwm.com/ciccwmweb/service_information/invester_risk_level_judge.html'},
    {'title':'兴业证券：公开自然人问卷（2018版，仅作维度参考）','url':'https://www.xyzq.com.cn/xysec/info/article/46c26f9ffcda425da1f48d4019f868ee'},
    {'title':'证监会：证券期货投资者适当性管理办法','url':'https://www.csrc.gov.cn/csrc/c106256/c1653849/content.shtml'},
]
BANDS = [(19,1),(36,2),(53,3),(82,4),(100,5)]
# Choice indices are not scores. Order follows meaning, not preferred answers.
ITEMS = [
    ('财务状况', '日常收入主要来自哪里？', ['工作报酬', '自主经营', '投资或资产租售', '暂时没有稳定来源'], [5,3,2,0]),
    ('财务状况', '计划投资金额占家庭可投资资产的比例？（不计自住房及自用车辆）', ['超过70%', '超过50%至70%', '超过30%至50%', '30%以内'], [0,1,3,5]),
    ('财务状况', '目前较大债务主要是哪一类？', ['没有较大债务', '长期按期偿还的住房贷款', '短期消费或信用借款', '其他借款或还款压力较大'], [5,3,1,0]),
    ('财务状况', '目前可用于投资的资产规模？', ['不足50万元', '50万元至不足300万元', '300万元至不足1000万元', '1000万元及以上'], [0,2,4,5]),
    ('投资知识', '你有哪些与金融投资有关的学习或工作背景？（选最符合的一项）', ['均没有', '相关专业本科及以上学习经历', '两年以上相关工作经历', '持有相关金融、财会专业资格'], [0,3,4,5]),
    ('投资经验', '你实际参与过哪些投资？', ['仅存款或尚未投资', '基金或理财，仍需指导', '股票、基金，能够独立决策', '期货、期权等复杂交易'], [0,2,4,5]),
    ('投资知识', '对净值波动、本金损失和历史业绩的局限，你了解多少？', ['尚不了解这些概念', '知道可能亏损，但仍需解释', '能理解主要风险及历史业绩不代表未来表现', '能独立阅读并理解主要风险披露和费用条款'], [0,1,3,5]),
    ('投资知识', '对锁定期、赎回申请和实际到账时间，你了解多少？', ['尚不清楚它们的区别', '知道不一定随时到账，但需进一步解释', '了解锁定期与赎回等待可能影响用款', '会在投资前独立核对持有期、到账规则及限制'], [0,2,4,5]),
    ('投资经验', '除存款外，你亲自参与基金、债券、股票等投资有多久？', ['没有经验或不足1年', '1年至不足3年', '3年至不足5年', '5年及以上'], [0,2,4,5]),
    ('财务状况', '扣除这次投资后，留下的可随时取用资金能覆盖多久必要开支？', ['不足1个月或需要借款维持', '1个月至不足3个月', '3个月至不足6个月', '6个月及以上'], [0,2,4,5]),
    ('投资目标', '这笔资金多久内不会用于其他开支？', ['不足1年', '1年至不足3年', '3年至5年', '超过5年或无特定期限'], [0,2,4,5]),
    ('投资目标', '目前主要希望了解哪类投资？', ['暂未确定或低波动品种', '债券及固定收益基金', '股票及权益类基金', '衍生品或复杂高风险产品'], [0,1,3,5]),
    ('投资目标', '低波动低预期回报与高波动高预期回报之间，你偏向怎样配置？（均可能亏损）', ['全部偏向低波动', '大部分偏向低波动', '两类大致各半', '大部分或全部偏向高波动'], [0,1,3,5]),
    ('投资目标', '本次投资最重要的目标是什么？', ['优先保护本金', '承担少量风险争取收益', '接受较大波动争取增长', '接受很大风险争取高增长'], [0,1,3,5]),
    ('风险偏好', '假设投入1万元，最多亏损多少仍不会影响必要生活支出？（选真实上限，不是希望亏多少）', ['不能接受任何本金损失', '最多500元（本金的5%以内）', '超过500元、最多2000元（超过5%至20%）', '超过2000元（超过20%，可能损失全部本金）'], [0,1,3,5]),
    ('风险偏好', '投资回报最主要用于什么？', ['偿债、医疗或养老必要支出', '家庭抚养或赡养开支', '改善生活', '非必要的经营或资产积累'], [0,1,3,5]),
    ('基本情况', '你的年龄处于哪个区间？', ['未满18岁', '18至40岁', '41至60岁', '超过60岁'], [0,5,3,1]),
    ('基本情况', '未来五年预计需要由你扶养、抚养或赡养多少人？', ['没有', '1至2人', '3至4人', '5人及以上'], [5,3,1,0]),
    ('基本情况', '已完成的最高教育阶段？', ['高中、中专及以下', '大专', '本科', '研究生及以上'], [0,2,4,5]),
    ('基本情况', '家庭稳定收入来源情况？', ['本人和配偶均有稳定工作收入', '仅一方有稳定工作收入', '单身且有稳定工作收入', '目前没有稳定工作收入或主要依靠退休收入'], [5,2,3,0]),
]


def questionnaire():
    return {'version': VERSION, 'source': SOURCE, 'sources': SOURCES,
        'methodology':'参考券商通行六类维度，20题单选；题目与权重为本地演示改写，非统一官方试卷。分段参考公开券商示例，未作机构校准。',
        'validity_note':'一年有效期为本项目规则；情况重大变化应提前重测。',
        'questions': [
        {'id': f'q{i+1}', 'group': group, 'title': title, 'options': options}
        for i, (group, title, options, scores) in enumerate(ITEMS)]}


def evaluate(submission):
    if not isinstance(submission, dict) or submission.get('version') != VERSION:
        raise ValueError('问卷已更新，请重新完成20题风险测评。')
    answers = submission.get('choices')
    if not isinstance(answers, list) or len(answers) != 20 or any(type(x) is not int or not 0 <= x < 4 for x in answers):
        raise ValueError('请独立完成全部20题，每题选择一项。')
    if submission.get('truthful') is not True or type(submission.get('capacity')) is not bool:
        raise ValueError('请填写民事行为能力信息，并确认答案由本人如实填写。')
    score = sum(item[3][choice] for item, choice in zip(ITEMS, answers))
    # Bands reference disclosed brokerage examples; item weights remain local.
    level = next(level for ceiling,level in BANDS if score<=ceiling)
    base_level=level
    lowest = answers[14] == 0 or not submission['capacity']
    eligible = submission['capacity'] and answers[16] != 0
    reasons = []
    if lowest:
        level = 1
        reasons.append('不接受本金损失或不具备完全民事行为能力，归入最低风险承受能力类别。')
    # Never let wealth/experience override explicitly limited loss tolerance.
    cap = [1, 2, 3, 5][answers[14]]
    if level > cap:
        level = cap
        reasons.append('根据可接受亏损程度执行本项目审慎降级。')
    if not eligible:
        reasons.append('本演示仅支持具备完全民事行为能力的成年投资者自主申购。')
    dimensions={}
    for item,choice in zip(ITEMS,answers):
        dimension=dimensions.setdefault(item[0],{'score':0,'maximum':0})
        dimension['score']+=item[3][choice];dimension['maximum']+=max(item[3])
    return {'version': VERSION, 'score': score, 'base_level':base_level,'dimensions':dimensions,'level': level, 'label': LABELS[level],
            'lowest': lowest, 'eligible': eligible, 'reasons': reasons,
            'matching': '本项目暂停申购' if lowest or not eligible else '、'.join(f'R{i}' for i in range(1, level+1)),
            'disclaimer': '参考行业维度的本地演示评估，不是证券机构正式认定；匹配不代表保本、收益保证或购买建议。'}

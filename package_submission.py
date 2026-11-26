"""Build an allowlisted submission with tests, docs, hashes and no runtime data."""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parent
PREFIX='boanke-bank-agent/'
ROOT_FILES='''accounts.py add_demo_expenses.py agent.py assessment_query.py assistant_services.py merchant_controls.py portfolio_travel.py model_privacy.py
user_profile.py
bill_records.py
knowledge_rag.py
fund_calendar.py redemption_tracking.py settlement_rules.py funding_dialogue.py
audit_verify.py bank_p1.py bank_v2.py banking.py bill_visuals.py birthday.py business_context.py
check_conversation.py check_model.py config.py dialogue_focus.py evaluate_agent_loop.py
evaluation.py formula_sandbox.py formula_worker.py initialize_fresh_demo.py intent_conditions.py spoken_language.py answer_grounding.py colloquial_analysis.py banking_guidance.py
live_evaluation.py evaluate_understanding.py p0_evaluation.py package_submission.py planner.py prepare_judge_demo.py
record_queries.py spending_insights.py savings_actions.py subscription_dialogue.py reset_demo_data.py risk_assessment.py sandbox_limits.py server.py support.py
transaction_queries.py transfer_ocr.py user_assistance.py verify_package.py workflow_rollback.py workflow_navigation.py wealth_dialogue.py
README.md .env.example .gitignore start.ps1 ocr_windows.ps1 requirements.txt package.json
judge_launcher.py 评委快速启动.cmd'''.split()
DOCS=['DEPLOYMENT.md','TESTING.md','SECURITY.md','ARCHITECTURE.md','DEMO-ACCEPTANCE.md','JUDGE-DEMO-DATA.md','QUICK-START.md','savings-flow.md','spending-insights.md','merchant-controls.md','portfolio-privacy-travel.md','workflow-navigation.md','spoken-language-upgrade.md','fund-calendar.md']
EVIDENCE=['live-evaluation-20261024.json','live-evaluation-20261024-after.json','live-evaluation-20261024-repair.json','live-evaluation-dialogue-focus.json']
SUBMISSION_DOCS=['泊岸客银行智能体技术设计文档.docx','泊岸客银行智能体安全自评报告_精简版.docx','泊岸客银行智能体比赛答辩_定稿.pptx']
SECRET=re.compile(rb'(?:sk-[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16})')


def source_map(root=ROOT):
    root=Path(root).resolve();result={}
    def add(source,target=None):
        if not source.is_file():return
        resolved=source.resolve()
        if not resolved.is_relative_to(root) or source.is_symlink():raise ValueError('Source link rejected: '+source.name)
        result[target or source.relative_to(root).as_posix()]=source
    for name in ROOT_FILES:add(root/name)
    add(root/'profile_learning.py')
    for name in ('conversation_router.py','wealth_explanation.py','product_information.py','service_followup.py','bank_adapter.py','support_workbench.py'):add(root/name)
    add(root/'docs'/'service-followup.md')
    add(root/'scripts'/'evaluate_service_followup.py')
    for name in ('service-followup-checks.json','service-followup-live-first.json','service-followup-live-retest.json','service-followup-acceptance.md'):
        add(root/'reports'/name)
    add(root/'scripts'/'evaluate_conversation_p0.py')
    add(root/'evaluation_sets'/'conversation_p0_v1.json')
    add(root/'evaluation_sets'/'conversation_p0_reserve.json')
    add(root/'docs'/'conversation-p0.md')
    for name in ('conversation-p0-acceptance.md','conversation-p0-fact-review.json','conversation-p0-accepted-checks.json','conversation-p0-dev-final.json','conversation-p0-holdout-first.json','conversation-p0-holdout-regression.json','conversation-p0-reserve-first.json','conversation-p0-reserve-regression.json'):
        add(root/'reports'/name)
    add(root/'scripts'/'evaluate_profile_learning.py')
    for directory,patterns in [('static',['*.html','*.css','*.js','*.svg','*.webmanifest']),('tests',['*.py','*.test.js','*.ps1'])]:
        for pattern in patterns:
            for source in (root/directory).glob(pattern):add(source)
    add(root/'scripts'/'run_checks.py')
    add(root/'scripts'/'verify_release.py')
    add(root/'scripts'/'eval_spending_insights.py')
    add(root/'scripts'/'evaluate_chinese_banking.py')
    add(root/'scripts'/'evaluate_banking_guidance.py')
    add(root/'scripts'/'evaluate_funding_dialogue.py')
    for name in DOCS:add(root/'docs'/name)
    add(root/'docs'/'knowledge-rag.md')
    add(root/'knowledge'/'banking.json')
    add(root/'scripts'/'evaluate_knowledge.py')
    add(root/'scripts'/'benchmark_agent.py')
    add(root/'docs'/'agent-benchmark.md')
    for name in ('agent_benchmark_v1.json','agent_benchmark_references_v1.json','评测测试集.txt'):
        add(root/'evaluation_sets'/name)
    for name in ('agent-benchmark-live.json','agent-benchmark-reviewed.json','agent-benchmark-reviewed.md','agent-benchmark-reviews.json'):
        add(root/'reports'/name)
    for name in ('agent-benchmark-live-v2.json','agent-benchmark-reviewed-v2.json','agent-benchmark-reviewed-v2.md','agent-benchmark-reviews-v2.json','agent-benchmark-source-review-v2.json','agent-benchmark-comparison-v2.md'):
        add(root/'reports'/name)
    add(root/'docs'/'user-profile.md')
    add(root/'docs'/'wealth-entry.md')
    for name in EVIDENCE:add(root/'docs'/name,'docs/evidence/'+name)
    for name in SUBMISSION_DOCS:add(root/'submission'/name)
    add(root/'submission'/'评委测试用例.txt','评委测试用例.txt')
    add(root/'submission'/'泊岸客测试用例_日常口语版.txt','泊岸客测试用例_日常口语版.txt')
    for name in ['spending-insights-live-verified.json','submission-20261028-verification.json']:
        add(root/'reports'/name,'docs/evidence/'+name)
    for name in ['forgotten-password-live-20261030.json','forgotten-password-verification.json','忘记密码建议验证-20261030.md']:
        add(root/'reports'/name,'docs/evidence/'+name)
    report=root/'reports'/'verification.json'
    if report.is_file():add(report)
    return dict(sorted(result.items()))


def sources(root=ROOT):
    """Keep the original source-list API for callers and historical tests."""
    return list(source_map(root).values())


def check_content(name,content):
    if content.startswith(b'SQLite format 3'):
        raise ValueError('Database content rejected: '+name)
    if name.endswith(('.docx','.pptx')):
        with ZipFile(io.BytesIO(content)) as archive:
            for member in archive.namelist():
                if member.endswith('.xml') and SECRET.search(archive.read(member)):
                    raise ValueError('Possible credential rejected in document: '+name)
    elif SECRET.search(content):
        # Deliberately return only the filename, never the matched credential.
        raise ValueError('Possible credential rejected: '+name)


def build(root=ROOT,output=None):
    root=Path(root).resolve();files=source_map(root)
    required=['server.py','planner.py','agent.py','README.md','static/index.html','scripts/run_checks.py','verify_package.py','docs/DEPLOYMENT.md','docs/TESTING.md','reports/verification.json','评委测试用例.txt',
              *['submission/'+name for name in SUBMISSION_DOCS]]
    missing=[name for name in required if name not in files]
    if missing:raise ValueError('Required files missing: '+', '.join(missing))
    verification=json.loads(files['reports/verification.json'].read_text(encoding='utf-8'))
    if verification.get('passed') is not True:raise ValueError('Run checks successfully before packaging')
    payload={}
    for name,path in files.items():
        content=path.read_bytes();check_content(name,content);payload[name]=content
    build_info={'format':'boanke-build-v1','version':'1.0-local','built_at':datetime.now(timezone.utc).isoformat(),'contains_runtime_data':False,'contains_model_key':False,'default_provider':'rules','verification':verification,'manifest_note':'FILES.json covers all other shipped files; verify the ZIP SHA-256 separately.'}
    payload['BUILD-INFO.json']=(json.dumps(build_info,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    manifest={'format':'boanke-files-v1','files':[{'path':name,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()} for name,content in sorted(payload.items())]}
    payload['FILES.json']=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    output=Path(output) if output else root/'submission'/'source';output.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone(timedelta(hours=8))).strftime('%Y%m%d-%H%M%S-%f')
    target=output/('boanke-bank-agent-'+stamp+'.zip')
    with ZipFile(target,'x',compression=ZIP_DEFLATED) as archive:
        for name,content in sorted(payload.items()):archive.writestr(PREFIX+name,content)
    digest=hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix('.sha256').write_text(digest+'  '+target.name+'\n',encoding='ascii')
    return {'archive':str(target),'sha256':digest,'files':len(payload),'bytes':target.stat().st_size}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output-dir',type=Path);args=parser.parse_args()
    print(json.dumps(build(output=args.output_dir),ensure_ascii=False,indent=2))

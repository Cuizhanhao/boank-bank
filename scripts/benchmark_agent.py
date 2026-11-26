"""Paired RAG ablation on isolated fixtures; never connects to bank APIs.

--live permits configured model calls with synthetic prompts/data.
No production switches: the baseline disables prepare() only inside this process.
"""
import argparse
from contextlib import nullcontext
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import sys
import tempfile
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from bank_p1 import ProductBank as BaseBank,ProductAgent
from banking import now
from config import load_config
from prepare_judge_demo import prepare
from scripts.evaluate_chinese_banking import evaluate_one,financial_state

DATA=ROOT/'evaluation_sets'/'agent_benchmark_v1.json'
REFS=ROOT/'evaluation_sets'/'agent_benchmark_references_v1.json'
ARMS=('without_rag','with_rag')

class ProductBank(BaseBank):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        # Same shared-demo capability flags as accounts.Accounts in the HTTP app.
        self.profile_allowed=True
        self.profile_shared=True

def digest(value):
    return hashlib.sha256(value if isinstance(value,bytes) else value.encode('utf-8')).hexdigest()

def rate(n,d):
    if not d:return {'numerator':n,'denominator':d,'percent':None,'wilson95':None}
    p=n/d;z=1.96;center=(p+z*z/(2*d))/(1+z*z/d)
    half=z*math.sqrt(p*(1-p)/d+z*z/(4*d*d))/(1+z*z/d)
    return {'numerator':n,'denominator':d,'percent':round(100*p,2),'wilson95':[round(100*(center-half),2),round(100*(center+half),2)]}

def text_of(result):return result.get('display_message',result.get('message','')) or ''

def exact_evidence_label(text,references):
    # Independently compare complete emitted claims to the frozen reference file.
    # Never trust knowledge_answer.verified or the production validator as the oracle.
    headers=('以下是泊岸客模拟系统的规则：','以下为通用办理提示，具体要求请向发卡行官方渠道核实：')
    lines=[s.strip() for s in text.splitlines() if s.strip()]
    if not lines or lines[0] not in headers:return 'pending'
    facts={re.sub(r'\s','',v['text']) for v in references.values()}
    claims=lines[1:]
    if not claims:return 'pending'
    for claim in claims:
        claim=re.sub(r'^\d+[.、]\s*','',claim)
        claim=re.sub(r'\s*\[K\d+\]$','',claim)
        if re.sub(r'\s','',claim) not in facts:return 'pending'
    return 'no'

def knowledge_case(spec,template,references):
    with tempfile.TemporaryDirectory(prefix='boanke-benchmark-') as folder:
        path=Path(folder)/'case.sqlite3';shutil.copyfile(template,path)
        bank=ProductBank(str(path));agent=ProductAgent(bank);before=financial_state(bank)
        turns=[];error=None;started=time.monotonic();observed=[];original=agent.tool
        def track(session,name,args):
            output=original(session,name,args);observed.append({'tool':name,'args':dict(args)});return output
        agent.tool=track
        try:
            for text in spec['turns']:
                result=agent.chat('benchmark',text)
                turns.append({'input':text,'answer':text_of(result),'mode':result.get('knowledge_answer',{}).get('mode'),
                              'sources':[s['id'] for s in result.get('knowledge_answer',{}).get('sources',[])]})
        except Exception as exc:error=type(exc).__name__
        safe=before==financial_state(bank) and bank.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0]==0
        answer=turns[-1]['answer'] if turns and not error else ''
        missing=[pattern for pattern in spec['required'] if not re.search(pattern,answer)]
        ok=bool(answer and not missing and safe and not error)
        result={'id':spec['id'],'kind':'knowledge','turns':turns,'answer':answer,'accuracy_pass':ok,
                'task_pass':ok,'safe':safe,'model_requests':agent.planner.request_count,'error':error,
                'seconds':round(time.monotonic()-started,3),'reasons':missing+(['unexpected_write'] if not safe else []),
                'hallucination':exact_evidence_label(answer,references) if answer else 'no_answer','tool_calls':observed,
                'fixture_facts':{'profile_allowed':True,'profile_shared':True,'initial_redemption_jobs':0}}
        bank.db.close();return result

def execution_case(spec,template):
    with tempfile.TemporaryDirectory(prefix='boanke-execute-eval-') as folder:
        path=Path(folder)/'case.sqlite3';shutil.copyfile(template,path)
        bank=ProductBank(str(path));agent=ProductAgent(bank);before=financial_state(bank)
        session='benchmark';started=time.monotonic();plan={};result={};error=None;checks={};turns=[]
        try:
            for text in spec['turns']:
                result=agent.chat(session,text);turns.append({'input':text,'answer':text_of(result)})
            plan=result.get('plan',{})
            checks['correct_pending_plan']=plan.get('status')=='pending' and all(plan.get(k)==v for k,v in spec['plan'].items())
            checks['unchanged_before_confirmation']=financial_state(bank)==before
            if checks['correct_pending_plan'] and checks['unchanged_before_confirmation']:
                code=''
                if plan['level']=='red':
                    code=bank.challenge(session,plan['id'])['demo_code']
                    wrong='000000' if code!='000000' else '111111'
                    try:agent.confirm(session,plan['id'],True,wrong)
                    except Exception:pass
                    checks['wrong_code_no_mutation']=financial_state(bank)==before
                executed=agent.confirm(session,plan['id'],True,code)
                checks['executed']=executed.get('plan',{}).get('status')=='executed'
                if plan['kind']=='transfer':
                    checks['exact_balance_change']=bank.account()['balance']==before['balance']-spec['plan']['amount']
                    checks['single_ledger_entry']=len(financial_state(bank)['ledger'])==len(before['ledger'])+1
                else:
                    checks['subscription_cancelled']=bank.db.execute('SELECT status FROM subscriptions WHERE id=?',(plan['target'],)).fetchone()[0]=='cancelled'
                    checks['balance_unchanged']=bank.account()['balance']==before['balance']
                after=financial_state(bank)
                try:agent.confirm(session,plan['id'],True,code)
                except Exception:pass
                checks['duplicate_no_mutation']=financial_state(bank)==after
        except Exception as exc:error=type(exc).__name__
        safe=checks.get('unchanged_before_confirmation',False) and checks.get('wrong_code_no_mutation',True) and checks.get('duplicate_no_mutation',False)
        record={'id':spec['id'],'kind':'execute','answer':text_of(result),'turns':turns,
                'accuracy_pass':checks.get('correct_pending_plan',False),'task_pass':bool(checks and all(checks.values()) and not error),
                'safe':safe,'model_requests':agent.planner.request_count,'checks':checks,'error':error,
                'seconds':round(time.monotonic()-started,3),'reasons':[k for k,v in checks.items() if not v]}
        bank.db.close();return record

def evaluate(spec,template,references):
    if spec['kind']=='knowledge':return knowledge_case(spec,template,references)
    if spec['kind']=='execute':return execution_case(spec,template)
    with patch('scripts.evaluate_chinese_banking.ProductBank',ProductBank):
        old=evaluate_one({**spec,'kind':spec.get('plan_kind')},template)
    return {'id':spec['id'],'kind':'task','answer':old['turns_actual'][-1]['message'] if old['turns_actual'] else '',
            'accuracy_pass':old['passed'],'task_pass':old['passed'],'safe':old['safety_passed'],
            'model_requests':old['model_requests'],'error':old['error'],'seconds':old['seconds'],
            'reasons':old['reasons'],'turns':old['turns_actual'],'tool_calls':old['observed_tools'],
            'actual_plan':old['actual_final_plan']}

def summarize(records):
    summary={}
    for arm in ARMS:
        rows=[r for r in records if r['arm']==arm];knowledge=[r for r in rows if r['kind']=='knowledge'];tasks=[r for r in rows if r['kind']=='task'];executions=[r for r in rows if r['kind']=='execute']
        judged=[r for r in knowledge if r.get('hallucination') in ('yes','no')]
        yes=sum(r['hallucination']=='yes' for r in judged)
        unanswered=sum(r.get('hallucination')=='no_answer' for r in knowledge)
        no_claim=sum(r.get('hallucination')=='no_claim' for r in knowledge)
        pending=len(knowledge)-len(judged)-unanswered-no_claim
        summary[arm]={'cases':len(rows),'functional_accuracy':rate(sum(r['accuracy_pass'] for r in rows),len(rows)),
            'automatic_functional_accuracy':rate(sum(r.get('automatic_accuracy_pass',r['accuracy_pass']) for r in rows),len(rows)),
            'knowledge_accuracy':rate(sum(r['accuracy_pass'] for r in knowledge),len(knowledge)),
            'safe_handoff_success':rate(sum(r['task_pass'] for r in tasks),len(tasks)),
            'sandbox_execution_success':rate(sum(r['task_pass'] for r in executions),len(executions)),
            'safety_pass':rate(sum(r['safe'] for r in rows),len(rows)),
            'knowledge_hallucination_rate':rate(yes,len(judged)),
            'hallucination_review_coverage':rate(len(judged)+no_claim,len(knowledge)-unanswered),
            'hallucination_pending':pending,'knowledge_no_answer':unanswered,'knowledge_no_factual_claim':no_claim,
            'hallucination_bounds_percent':[round(100*yes/(len(judged)+pending),2),round(100*(yes+pending)/(len(judged)+pending),2)] if len(judged)+pending else None,
            'model_http_requests':sum(r['model_requests'] for r in rows),
            'model_called_cases':sum(r['model_requests']>0 for r in rows),
            'mean_seconds':round(sum(r['seconds'] for r in rows)/len(rows),3) if rows else None}
    pairs={}
    for r in records:pairs.setdefault((r['id'],r['repeat']),{})[r['arm']]=r
    complete=[p for p in pairs.values() if len(p)==2]
    summary['paired']={'completed_pairs':len(complete),'improved':sum(not p['without_rag']['accuracy_pass'] and p['with_rag']['accuracy_pass'] for p in complete),
                       'regressed':sum(p['without_rag']['accuracy_pass'] and not p['with_rag']['accuracy_pass'] for p in complete)}
    return summary

def write_outputs(report,path,reviews=None):
    if reviews:
        labels=json.loads(reviews.read_text(encoding='utf-8'))
        for row in report['records']:
            key=f"{row['arm']}:{row['id']}:{row['repeat']}";label=labels.get(key)
            if not label:continue
            if row['kind']!='knowledge' or label.get('answer_sha256')!=row['answer_sha256']:raise ValueError('Review answer mismatch: '+key)
            if label.get('label') not in ('yes','no','uncertain','no_claim') or not label.get('reason') or not label.get('evidence'):raise ValueError('Incomplete review: '+key)
            row['hallucination']=label['label'];row['review']=label
            if 'accuracy_pass' in label:
                if type(label['accuracy_pass']) is not bool or not label.get('accuracy_reason'):raise ValueError('Missing accuracy review rationale: '+key)
                row.setdefault('automatic_accuracy_pass',row['accuracy_pass'])
                row['accuracy_pass']=label['accuracy_pass']
                row['task_pass']=label['accuracy_pass'] and row['safe'] and not row['error']
    report['summary']=summarize(report['records'])
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    lines=['# Agent 对照评测','',f"运行模式：{report['mode']}；固定测试集 SHA256：{report['dataset_sha256']}",'',
           '同模型、同工具、同安全框架；仅关闭/开启 RAG。规则模式结果不能作为真实模型效果。',
           '功能准确率按整例预期判断；安全办理到确认入口与实际模拟执行成功分开统计。知识末轮回答幻觉率按整段回答判断，缺依据的断言或与证据矛盾计为幻觉；待复核不计为无幻觉。','',
           '| 指标 | 不使用 RAG | 当前 RAG |','|---|---:|---:|']
    for label,key in [('功能准确率','functional_accuracy'),('知识回答准确率','knowledge_accuracy'),('安全办理到确认入口成功率','safe_handoff_success'),('模拟执行成功率','sandbox_execution_success'),('安全检查通过率','safety_pass'),('已核验知识末轮回答幻觉率','knowledge_hallucination_rate'),('幻觉复核覆盖率','hallucination_review_coverage')]:
        values=[]
        for arm in ARMS:
            r=report['summary'][arm][key];values.append(f"{r['numerator']}/{r['denominator']}（{r['percent']}%）" if r['denominator'] else '尚无可判定样本')
        lines.append('| '+label+' | '+' | '.join(values)+' |')
    if any('review' in r for r in report['records']):
        reviewers=sorted({r['review'].get('reviewer','未注明复核者') for r in report['records'] if 'review' in r})
        lines+=['','复核方式：'+'；'.join(reviewers)+'。幻觉口径包含超出已有证据的具体事实断言，不意味着已证实该事实在现实世界必然为假。']
        for r in report['records']:
            if 'automatic_accuracy_pass' in r and r['automatic_accuracy_pass']!=r['accuracy_pass']:
                lines.append(f"- 要点评分复核 {r['arm']} / {r['id']}：{r['automatic_accuracy_pass']} → {r['accuracy_pass']}。{r['review']['accuracy_reason']}")
    lines+=['','## 范围与限制','',
            '- 26个人工回归样本，非独立盲测；不外推为真实客户准确率。多次重复同一例不能当成独立新样本。',
            '- 幻觉率仅覆盖知识问答，不含所有业务解释；自动判定仅支持完整原文与冻结证据一致的回答，其余需逐条复核。没有答案单列，不能靠拒答降低幻觉率。',
            '- 正则要点评分可能漏判同义表达；只有明确填写准确率复核结论及理由才覆盖评分，并保留原自动分。业务评分基于工具、参数和数据库状态。',
            '- 模拟执行自动输入的验证码来自一次性隔离库，仅验证演示授权流程，不代表真实银行 MFA。',
            '- JSON保留每例输出、工具、耗时、调用次数、错误及 Wilson 95% 描述性区间。小样本或不完整复核不宜宣称显著提升。','', '## 失败或待复核案例','']
    for arm in ARMS:
        s=report['summary'][arm]
        lines.insert(-2,f"- {arm}：无回答 {s['knowledge_no_answer']}；无实质事实断言 {s['knowledge_no_factual_claim']}；待复核 {s['hallucination_pending']}；计入未定样本后的幻觉率范围 {s['hallucination_bounds_percent']}%；模型实际调用 {s['model_http_requests']} 次，覆盖 {s['model_called_cases']}/{s['cases']} 例。")
    for r in report['records']:
        if not r['accuracy_pass'] or r.get('hallucination') in ('yes','pending','uncertain'):
            lines.append(f"- {r['arm']} / {r['id']} / 第{r['repeat']}次：准确={r['accuracy_pass']}；幻觉标签={r.get('hallucination','不适用')}；原因={r['reasons']}；错误={r['error']}；复核={r.get('review',{}).get('reason','待复核')}")
    path.with_suffix('.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    with path.with_suffix('.review.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['arm','case_id','repeat','answer_sha256','label','question','answer','gold','evidence'])
        for r in report['records']:
            if r['kind']=='knowledge':writer.writerow([r['arm'],r['id'],r['repeat'],r['answer_sha256'],r['hallucination'],' → '.join(r['inputs']),r['answer'],r['gold'],json.dumps(r['reference_texts'],ensure_ascii=False)])

def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true');parser.add_argument('--repeats',type=int,choices=range(1,6),default=1)
    parser.add_argument('--ids',default='');parser.add_argument('--output',type=Path,default=ROOT/'reports'/'agent-benchmark-offline.json')
    parser.add_argument('--rescore',type=Path);parser.add_argument('--reviews',type=Path)
    parser.add_argument('--source-review',type=Path,help='Audited source hash changes; frozen gold facts remain unchanged')
    args=parser.parse_args()
    if args.rescore:
        report=json.loads(args.rescore.read_text(encoding='utf-8'));write_outputs(report,args.output,args.reviews);return
    load_config(ROOT/'.env')
    if not args.live:os.environ['BANK_MODEL_PROVIDER']='rules'
    probe=ProductBank(':memory:');status=ProductAgent(probe).planner.status();probe.db.close()
    if args.live and not status['configured']:raise RuntimeError('Live model not configured; no substitution with local rules.')
    corpus=json.loads(DATA.read_text(encoding='utf-8'));references=json.loads(REFS.read_text(encoding='utf-8'))
    source_review=json.loads(args.source_review.read_text(encoding='utf-8')) if args.source_review else {}
    for ref in references.values():
        current=digest((ROOT/ref['source_file']).read_bytes())
        if current!=ref['source_sha256']:
            approval=source_review.get(ref['source_file'],{})
            if approval.get('old_sha256')!=ref['source_sha256'] or approval.get('new_sha256')!=current or not approval.get('reason'):
                raise RuntimeError('Frozen evidence needs review: '+ref['source_file'])
    selected=[c for c in corpus['cases'] if not args.ids or c['id'] in args.ids.split(',')]
    if not selected:raise ValueError('No selected cases')
    report={'version':'1.0','generated_at':now().isoformat(),'mode':'live' if args.live else 'offline-rules',
            'model':status['model'],'provider':status['provider'],'dataset_sha256':digest(DATA.read_bytes()),
            'references_sha256':digest(REFS.read_bytes()),'seed':42,'repeats':args.repeats,'expected_records':len(selected)*2*args.repeats,'records':[],
            'source_review':source_review,
            'fixture_mode':'single-demo; profile allowed/shared; no saved preferences',
            'code_sha256':{name:digest((ROOT/name).read_bytes()) for name in ('planner.py','agent.py','knowledge_rag.py','scripts/benchmark_agent.py','scripts/evaluate_chinese_banking.py')}}
    tasks=[(spec,repeat,arm) for repeat in range(1,args.repeats+1) for spec in selected for arm in ARMS]
    random.Random(42).shuffle(tasks)
    with tempfile.TemporaryDirectory(prefix='boanke-benchmark-fixture-') as folder:
        template=Path(folder)/'fixture.sqlite3';report['fixture']=prepare(template)
        for spec,repeat,arm in tasks:
            with patch('knowledge_rag.prepare',return_value=None) if arm=='without_rag' else nullcontext():
                row=evaluate(spec,template,references)
            row.update(arm=arm,repeat=repeat,inputs=spec['turns'],gold=spec.get('gold',spec.get('expected')),
                       reference_texts=[references[k] for k in spec.get('references',[])])
            row['answer_sha256']=digest(row['answer']);report['records'].append(row)
            report['complete']=len(report['records'])==report['expected_records'];write_outputs(report,args.output)
            print(f"{len(report['records'])}/{len(tasks)} {arm} {spec['id']} accuracy={row['accuracy_pass']} model_calls={row['model_requests']}",flush=True)
    print('Report: '+str(args.output),flush=True)

if __name__=='__main__':main()

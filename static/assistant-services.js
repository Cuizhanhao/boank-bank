'use strict';
function goalSeed(text,today){
  const result={};if(typeof text!=='string'||/取消|不要|不做|停止|算了|[-－负]\s*\d/.test(text))return result;
  const name=text.match(/房租|学费|旅行|买车|装修|医疗/);if(name)result.name=name[0];
  const explicit=text.match(/\b(\d{4}-\d{2}-\d{2})\b/);if(explicit)result.due=explicit[1];
  else{const relative=text.match(/(?<![\d一二三四五六七八九十])([1-9]\d?|十二|十一|一|二|两|三|四|五|六|七|八|九|十)个?月后/);if(relative){
    const count=Number(relative[1])||({'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10,'十一':11,'十二':12}[relative[1]]);
    const [y,m,d]=today.split('-').map(Number),last=new Date(Date.UTC(y,m-1+count+1,0)).getUTCDate();result.due=new Date(Date.UTC(y,m-1+count,Math.min(d,last))).toISOString().slice(0,10);
  }}
  const amounts=[...text.matchAll(/(\d+(?:\.\d{1,2})?)\s*(万元|万|元)/g)];if(amounts.length===1&&!/月支出|每月|收入|余额|预算|生活费/.test(text))result.required=String(Number(amounts[0][1])*(amounts[0][2].startsWith('万')?10000:1));
  return result;
}
function goalFormSeed(value,today){
  if(!value||typeof value!=='object')return goalSeed(value,today);
  const seed={name:value.name,due:value.due};
  for(const [key,field]of [['required','required_fen'],['monthly','monthly_fen'],['other','other_fen'],['budget','budget_fen']])if(Number.isSafeInteger(value[field]))seed[key]=String(value[field]/100);
  if(value.reserve_months)seed.months=String(value.reserve_months);
  if(typeof value.accept_loss==='boolean')seed.loss=value.accept_loss?'yes':'no';
  if(value.liquidity)seed.liquidity=value.liquidity;
  return seed;
}
function renderResponseEvidence(result,host){
  const grounds=Array.isArray(result?.grounding_details)?result.grounding_details.filter(item=>typeof item?.message==='string'):[];
  if(host&&grounds.length){
    const detail=host.querySelector('.response-evidence')||document.createElement('details');detail.className='response-evidence';
    if(!detail.querySelector('summary')){const summary=document.createElement('summary');summary.textContent='查看数据与依据';detail.append(summary);}
    for(const [index,item] of grounds.entries()){
      const section=document.createElement('section');section.className='model-grounding';
      const title=document.createElement('strong');title.textContent='查询依据 '+(index+1);
      const content=document.createElement('p');content.textContent=item.message;section.append(title,content);detail.append(section);
    }host.append(detail);
  }
  const trace=result?.execution_trace;
  if(host&&trace?.steps?.length){
    const detail=host.querySelector('.response-evidence')||document.createElement('details');detail.className='response-evidence';
    if(!detail.querySelector('summary')){const title=document.createElement('summary');title.textContent='查看依据与过程';detail.append(title);}
    const labels={funding_options:'核对用款条件与资金路径',fund_calendar:'查询资金日历',redemption_tracking:'核对赎回到账',balance:'查询余额',bills:'查询消费',products:'查询产品',assessment_status:'核对风险测评',cashflow_query:'分析近期消费',goal_context:'核对用款目标',holdings_query:'查询持仓',transfer:'转账',invest:'申购',redeem:'赎回',calculate:'计算',cards:'查询银行卡',schedule_transfer:'预约转账'};
    const statuses={done:'已完成',waiting:'待您确认',pending:'尚未开始',failed:'未完成'};
    for(const step of trace.steps){const line=document.createElement('p');line.textContent=(labels[step.tool]||'业务步骤')+' · '+(statuses[step.status]||'待核对');detail.append(line);}
    if(trace.next_action&&trace.next_action!==result.display_message){const next=document.createElement('p');next.textContent=trace.next_action;detail.append(next);}
    host.append(detail);
  }
  const evidence=result?.evidence;if(!evidence||typeof evidence.source!=='string'||!host)return;
  const detail=host.querySelector('.response-evidence')||document.createElement('details');detail.className='response-evidence';
  if(!detail.querySelector('summary')){const summary=document.createElement('summary');summary.textContent='查看依据与过程';detail.append(summary);}
  const source=document.createElement('p');source.textContent='来源：'+evidence.source;
  const stamp=document.createElement('p');const when=new Date(evidence.checked_at);stamp.textContent=(evidence.topic==='banking_advice'?'建议生成时间：':'核对时间：')+(Number.isNaN(when.getTime())?'未知':when.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}));
  const scope=document.createElement('p');scope.textContent=evidence.scope||'本地模拟数据';detail.append(source,stamp,scope);
  const prompts={balance:'查询余额',bills:'查询本月消费',cards:'查询银行卡限额',products:'查看理财产品',assessment_status:'查看风险测评结果',holdings_query:'查看我的持仓',transaction_status:'查看最近转账记录',task_status:'查看办理进度',recipients_query:'查看收款人列表'};
  let prompt=prompts[evidence.topic];
  if(evidence.topic==='bills'&&/^\d{4}-\d{2}-\d{2}$/.test(evidence.period?.start||'')&&/^\d{4}-\d{2}-\d{2}$/.test(evidence.period?.end||''))prompt='查询'+evidence.period.start+'到'+evidence.period.end+'的消费账单';
  if(evidence.topic==='transaction_status'&&/^[A-Za-z0-9_-]{1,80}$/.test(evidence.plan_id||''))prompt='查看转账记录 '+evidence.plan_id;
  if(prompt){const button=document.createElement('button');button.type='button';button.className='text-button';button.textContent='重新查询依据记录';button.onclick=()=>{if(!busy)chat(prompt,{preserveDraft:true});};detail.append(button);}
  host.append(detail);
}

const BankAssistantServices={
  dialog(id,title){let d=document.getElementById(id);if(!d){d=document.createElement('dialog');d.id=id;document.body.append(d);}d.replaceChildren();d.setAttribute('aria-label',title);const h=document.createElement('h2');h.textContent=title;d.append(h);return d;},
  closeButton(d){const button=document.createElement('button');button.type='button';button.className='text-button';button.textContent='返回对话';button.onclick=()=>d.close();d.append(button);},
  async goal(seedText=''){
    if(moneyHidden)return toast('请先显示金额，再进行目标测算。');
    const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
    const seed=goalSeed(seedText,today),body={mode:'preview',name:seed.name||'用款目标'};
    if(seed.due)body.due=seed.due;
    if(seed.required)body.required_fen=BankTransfer.amount(seed.required);
    await handleResult(await api('wealth/goal',body));
  },
  renderPreview(result,host){
    const draft=result.goal_preview;if(!draft||!host)return;
    const section=document.createElement('section');section.className='advisory-results goal-conversation';
    const hint=document.createElement('p');hint.textContent=draft.required_fen===null?'愿意的话，只说一下这笔钱准备做什么、大概多少；也可以先按上面的建议安排。':!draft.due?'如果愿意再补充一项：大概什么时候要用？':'已识别目标金额和日期。可以直接补充或修改，不必填写整张表。';section.append(hint);
    const form=document.createElement('form'),input=document.createElement('input'),send=document.createElement('button'),error=document.createElement('p');
    input.setAttribute('aria-label','补充目标');input.placeholder=draft.required_fen===null?'例如：三个月后交房租9000元':'例如：改为六个月后，准备2万元';input.maxLength=200;send.textContent='更新建议';send.className='secondary';error.setAttribute('role','alert');form.append(input,send);section.append(form,error);
    const update=async text=>{
      if(busy)return;
      if(moneyHidden)return toast('请先显示金额，再进行目标测算。');
      const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
      const seed=goalSeed(text,today);
      if(!seed.name&&!seed.due&&!seed.required){error.textContent='暂未识别出明确金额或日期。可以说“9000元”或“三个月后”；不确定也可以先不补充。';return;}
      const body={mode:'preview',name:seed.name||draft.name};
      if(seed.due||draft.due)body.due=seed.due||draft.due;
      if(seed.required||draft.required_fen)body.required_fen=seed.required?BankTransfer.amount(seed.required):draft.required_fen;
      await act(async()=>{try{const response=await api('wealth/goal',body);section.querySelectorAll('button,input').forEach(e=>e.disabled=true);await handleResult(response);}catch(e){error.textContent=e.message;}});
    };
    form.onsubmit=e=>{e.preventDefault();update(input.value).catch(e=>error.textContent=e.message);};
    if(!draft.due){const choices=document.createElement('div');choices.className='goal-quick-options';for(const label of ['三个月后','六个月后','十二个月后']){const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=label;b.onclick=()=>update(label).catch(e=>error.textContent=e.message);choices.append(b);}section.append(choices);}
    const advanced=document.createElement('button');advanced.type='button';advanced.className='text-button';advanced.textContent='需要筛选产品？进一步细化（可选）';advanced.onclick=()=>{if(!busy)act(()=>this.detailedGoal(draft));};section.append(advanced);host.append(section);
  },
  async detailedGoal(seedText=''){
    if(moneyHidden)return toast('请先显示金额，再进行目标测算。');
    const context=await api('wealth/goal',{}),p=context.profile;
    const d=this.dialog('goal-plan-dialog','按用款目标规划');
    const info=document.createElement('p');info.textContent=`当前可用 ${yuan(p.available_fen)}；${p.period_start} 至 ${p.period_end} 有 ${p.expense_count} 笔消费。${p.notice}`;d.append(info);
    const form=document.createElement('form');form.innerHTML='<label>目标名称<input name="name" maxlength="40" placeholder="例如：三个月后的房租" required></label><label>用款日期<input name="due" type="date" required></label><label>目标需要留出（元）<input name="required" inputmode="decimal" required></label><label>确认每月必要支出（元）<input name="monthly" inputmode="decimal" required></label><label>额外备用金月数<select name="months"><option value="3">3个月</option><option value="6" selected>6个月</option><option value="12">12个月</option></select></label><label>其他需保留的用款（元）<input name="other" inputmode="decimal" value="0" required></label><label>剩余闲钱中的理财预算（元）<input name="budget" inputmode="decimal" value="0" required></label><label>本金要求<select name="loss"><option value="no">不能接受本金损失</option><option value="yes">剩余闲钱可承担产品亏损</option></select></label><label>闲钱取用要求<select name="liquidity"><option value="instant">必须随时立即到账</option><option value="flexible">可等待赎回到账，不接受锁定期</option><option value="locked">接受最低持有期及到账等待</option></select></label><p class="muted">目标用款不投入理财。备用月数是自选测算假设；请避免把同一支出重复填入目标和其他用款。预算为0可只测算，不筛选购买。</p><label><input type="checkbox" name="confirmed" required>已核对用款、支出和预算；仅生成方案，不自动投资</label><p role="alert"></p><button class="primary">测算并查看方案</button>';
    if(p.monthly_reference_fen!==null)form.elements.monthly.value=(p.monthly_reference_fen/100).toFixed(2);
    const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
    const seed=goalFormSeed(seedText,today);for(const key of ['name','due','required','monthly','months','other','budget','loss','liquidity'])if(seed[key]!==undefined)form.elements[key].value=seed[key];
    const known=document.createElement('details'),knownTitle=document.createElement('summary');knownTitle.textContent='已沿用的目标信息（可修改）';known.append(knownTitle);
    const groups=[[],[],[]];
    for(const [index,keys]of [['name','due','required'],['monthly','months','other'],['budget','loss','liquidity']].entries())for(const key of keys){const label=form.elements[key].closest('label');if(index===0&&seed[key])known.append(label);else groups[index].push(label);}
    if(known.children.length>1)form.prepend(known);
    const stages=groups.filter(g=>g.length);let step=0;
    const finalNodes=[...form.children].filter(e=>e!==known&&!groups.flat().includes(e)&&!known.contains(e));
    const nav=document.createElement('div'),back=document.createElement('button'),next=document.createElement('button'),status=document.createElement('p');back.type=next.type='button';back.textContent='上一步';next.textContent='继续';nav.append(back,next);form.append(status,nav);
    const render=()=>{stages.forEach((g,i)=>g.forEach(e=>e.hidden=i!==step));finalNodes.forEach(e=>e.hidden=step!==stages.length-1);back.hidden=step===0;next.hidden=step===stages.length-1;status.textContent=`补充 ${step+1} / ${stages.length} · 已有信息无需重填`;};
    back.onclick=()=>{step--;render();};next.onclick=()=>{for(const label of stages[step])for(const input of label.querySelectorAll('input,select'))if(!input.reportValidity())return;step++;render();};
    form.addEventListener('invalid',e=>{const target=e.target;if(known.contains(target))known.open=true;const index=stages.findIndex(g=>g.some(label=>label.contains(target)));if(index>=0){step=index;render();}},true);render();
    const amount=(value,zero=false)=>zero&&/^0(?:\.0{1,2})?$/.test(value.trim())?0:BankTransfer.amount(value.trim());
    form.onsubmit=e=>{e.preventDefault();if(busy)return;const err=form.querySelector('[role=alert]');err.textContent='';
      try{const body={name:form.elements.name.value.trim(),due:form.elements.due.value,required_fen:amount(form.elements.required.value),monthly_fen:amount(form.elements.monthly.value),reserve_months:Number(form.elements.months.value),other_fen:amount(form.elements.other.value,true),budget_fen:amount(form.elements.budget.value,true),accept_loss:form.elements.loss.value==='yes',liquidity:form.elements.liquidity.value,confirmed:form.elements.confirmed.checked};
        act(async()=>{try{const result=await api('wealth/goal',body);d.close();await handleResult(result);}catch(error){err.textContent=error.message;}});
      }catch(error){err.textContent=error.message;}
    };d.append(form);this.closeButton(d);d.showModal();
  },
  health(){const d=this.dialog('health-check-dialog','本次资金健康检查');const p=document.createElement('p');p.textContent='主动检查测评有效期、近期预约、持仓解锁及刚确认的用款目标。只读本地数据，不持续监控，不自动投资、转账或冻结。订阅扣费需要另行确认。';d.append(p);const start=document.createElement('button');start.type='button';start.className='primary';start.textContent='开启本次检查';start.onclick=()=>{if(busy)return;act(async()=>{const result=await api('health-check',{enabled:true});d.close();await handleResult(result);});};d.append(start);this.closeButton(d);d.showModal();},
  renderGoal(result,host){
    const goal=result.goal_plan;if(!goal)return;
    const section=document.createElement('section');section.className='advisory-results';
    for(const product of goal.matches||[]){const card=document.createElement('article');card.className='panel padded';const name=document.createElement('strong');name.textContent=product.name+' · R'+product.risk;const reason=document.createElement('p');reason.textContent=product.reasons.join('；')+`。持有${product.holding_days}天，结算T+${product.settlement_days}自然日；不保本。`;
      const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent='查看并填写申购';button.onclick=()=>{if(!busy)act(async()=>{BankWealthGuide.needs={budget:goal.budget_fen,days:goal.days,liquidity:goal.liquidity,purpose:goal.accept_loss?'idle':'principal'};await BankWealth.openOrder('invest',product.id);});};card.append(name,reason,button);section.append(card);}
    const excluded=document.createElement('details');const title=document.createElement('summary');title.textContent='为什么其他产品不匹配';excluded.append(title);for(const product of goal.excluded||[]){const p=document.createElement('p');p.textContent=product.name+'：'+product.reasons.join('；');excluded.append(p);}section.append(excluded);
    const adjust=document.createElement('button');adjust.type='button';adjust.className='secondary';adjust.textContent='调整这份方案';adjust.onclick=()=>{if(!busy)act(()=>this.detailedGoal(goal));};section.append(adjust);host.append(section);
  },
  renderHealth(result,host){if(!Array.isArray(result.health_items))return;const section=document.createElement('section');section.className='advisory-results';for(const item of result.health_items){const p=document.createElement('p');p.className='health-item '+(['warning','success','info'].includes(item.level)?item.level:'info');p.textContent=({warning:'需留意：',success:'已核对：',info:'提示：'}[item.level]||'提示：')+item.text;section.append(p);}host.append(section);}
};
const handleBeforeAdvisory=handleResult;
handleResult=async function(result){await handleBeforeAdvisory(result);const host=$('#messages').lastElementChild;renderResponseEvidence(result,host);BankAssistantServices.renderGoal(result,host);BankAssistantServices.renderPreview(result,host);BankAssistantServices.renderHealth(result,host);if(result.report&&!result.savings_followup&&result.bill_display!=='records')BankWealthGuide.cashflowActions(host);const related=host?.querySelector('.answer-related');if(related)host.append(related);if(result.ui_action==='goal_plan')await BankAssistantServices.goal(result.goal_seed);if(result.ui_action==='health_check')BankAssistantServices.health();};

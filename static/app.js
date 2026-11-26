'use strict';
function openTransferPassword(pid){
  let dialog=$('#transfer-password-dialog');if(dialog?.open)return;
  dialog=document.createElement('dialog');dialog.id='transfer-password-dialog';dialog.setAttribute('aria-label','输入六位支付密码');
  dialog.innerHTML='<h2>输入支付密码</h2><p class="payment-summary"></p><p class="muted">6位模拟支付密码，初始为000000。请勿输入真实银行密码。</p><form><input name="password" type="password" inputmode="numeric" pattern="[0-9]{6}" minlength="6" maxlength="6" autocomplete="off" aria-label="六位支付密码" required><p role="alert"></p><button class="primary">验证并提交转账</button><button type="button" class="secondary">返回核对</button></form>';
  dialog.querySelector('.payment-summary').textContent=`${currentPlan.name} · ${yuan(currentPlan.amount)}`;
  const code=$('#otp-input')?.value||'';
  const form=dialog.querySelector('form');form.querySelector('[type=button]').onclick=()=>dialog.close();
  form.onsubmit=e=>{e.preventDefault();if(busy)return;if(currentPlan?.id!==pid||currentPlan.status!=='pending'){dialog.close();return toast('方案已变化，请重新核对。');}
    const password=form.elements.password.value;form.elements.password.value='';
    act(async()=>{try{const result=await api('confirm',{plan_id:pid,confirmed:true,code,password});dialog.close();await handleResult(result);}catch(error){form.querySelector('[role=alert]').textContent=error.message;form.elements.password.focus();}});
  };
  dialog.addEventListener('close',()=>{form.reset();dialog.remove();},{once:true});document.body.append(dialog);dialog.showModal();form.elements.password.focus();
}
function installTransferPasswordGate(){document.addEventListener('click',e=>{
  if(e.target.id==='confirm-plan'&&currentPlan&&['transfer','schedule_transfer'].includes(currentPlan.kind)){
    e.stopImmediatePropagation();e.preventDefault();if(busy)return;
    if(currentPlan.level==='red'){
      const code=$('#otp-input')?.value||'';
      if(!/^\d{6}$/.test(code))return toast('请先获取并输入本任务的6位模拟验证码。');
      const pid=currentPlan.id;
      act(async()=>handleResult(await api('confirm',{plan_id:pid,confirmed:true,code})));
      return;
    }
    openTransferPassword(currentPlan.id);
  }
},true);}
function addPlanCompletionButton(plan,box){
  if(!['executed','cancelled'].includes(plan.status))return;
  const actions=document.createElement('div');actions.className='plan-buttons';
  const button=document.createElement('button');button.type='button';button.id='finish-plan';button.className='primary';button.textContent=plan.status==='cancelled'?'返回对话':'完成，返回对话';
  button.onclick=()=>{
    if(busy)return toast('正在更新业务状态，请稍候。');
    if(!currentPlan || currentPlan.id!==plan.id || currentPlan.status!==plan.status)return toast('卡片状态已更新，请查看当前办理事项。');
    for(const id of ['#review-dialog','#existing-workflow-dialog']){const dialog=$(id);if(dialog?.open)dialog.close();}
    renderPlan(null);
    requestAnimationFrame(()=>{openAssistant();const input=$('#chat-input');input.scrollIntoView({block:'nearest'});input.focus();$('#messages').scrollTop=$('#messages').scrollHeight;});
  };
  actions.append(button);box.append(actions);
}
function focusLatestConversation(dialog){
  $('#chat-input').focus({preventScroll:true});
  requestAnimationFrame(()=>{
    if(!dialog.open)return;
    const messages=$('#messages');messages.scrollTop=messages.scrollHeight;
  });
}
function openReviewDialog(mode='review'){
  const box=$('#plan-container');
  if(!box || !currentPlan || currentPlan.status!=='pending')return toast('没有可操作的待确认方案，请核实最新状态。');
  let dialog=$('#review-dialog');
  if(!dialog){
    dialog=document.createElement('dialog');dialog.id='review-dialog';dialog.setAttribute('aria-label','业务详情核对');
    const heading=document.createElement('h2');heading.textContent='核对业务详情';dialog.append(heading);
    const close=document.createElement('button');close.type='button';close.className='secondary';close.textContent='返回对话';close.onclick=()=>dialog.close();dialog.append(close);
    document.body.append(dialog);
  }
  if(!dialog.open){
    const parent=box.parentNode,next=box.nextSibling;
    dialog.append(box);
    dialog.addEventListener('close',()=>{parent.insertBefore(box,next?.parentNode===parent?next:null);},{once:true});
    dialog.showModal();
  }
  if(mode==='edit'){
    renderEditor();
    $('#plan-editor')?.scrollIntoView({block:'nearest'});
  }else{
    dialog.scrollTop=0;
  }
}
function openExistingWorkflow(workflow,plan){
  let dialog=$('#existing-workflow-dialog');
  if(dialog?.open)dialog.close();
  if(!dialog){dialog=document.createElement('dialog');dialog.id='existing-workflow-dialog';dialog.setAttribute('aria-label','继续当前办理进度');document.body.append(dialog);}
  dialog.replaceChildren();
  const heading=document.createElement('h2');heading.textContent='继续当前办理事项';dialog.append(heading);
  const info=document.createElement('p');info.textContent=workflow.id+' · '+(statusNames[workflow.status] || workflow.status);dialog.append(info);
  const list=document.createElement('ol');
  for(const step of workflow.nodes){const item=document.createElement('li');item.textContent=(typeof taskName==='function'?taskName(step):step.tool)+' · '+(statusNames[step.status] || step.status);list.append(item);}dialog.append(list);
  const note=document.createElement('p');note.textContent='仅打开原任务，未执行新操作。已完成步骤不会撤回；已创建的预约需另行管理。';dialog.append(note);
  if(plan){
    const box=$('#plan-container'),parent=box.parentNode,next=box.nextSibling;
    dialog.append(box);
    dialog.addEventListener('close',()=>{parent.insertBefore(box,next?.parentNode===parent?next:null);},{once:true});
  }else{
    const retry=document.createElement('button');retry.type='button';retry.className='primary';retry.textContent='继续办理';
    retry.onclick=()=>{if(busy)return toast('正在处理，请稍候。');dialog.close();act(async()=>handleResult(await api('workflow',{id:workflow.id,action:'resume'})));};dialog.append(retry);
  }
  const close=document.createElement('button');close.type='button';close.className='secondary';close.textContent='稍后处理';close.onclick=()=>dialog.close();dialog.append(close);
  dialog.showModal();
}
function renderReviewOptions(plan){
  document.querySelectorAll('.review-options').forEach(node=>node.remove());
  if(!plan || plan.status!=='pending')return;
  const host=$('#messages').lastElementChild;if(!host)return;
  const panel=document.createElement('section');panel.className='review-options';panel.setAttribute('aria-label','业务核对选项');
  const summary=document.createElement('p');summary.textContent='待核对：'+(plan.label || '业务')+' · '+plan.name+(plan.amount>0?' · '+yuan(plan.amount):'');panel.append(summary);
  for(const [label,value]of [['收款账户',plan.transfer_review?.payee?.tail?'尾号 '+plan.transfer_review.payee.tail:null],['预约时间',plan.due],['备注',plan.memo]]){
    if(!value)continue;const detail=document.createElement('p');detail.className='review-card-detail';detail.textContent=label+'：'+value;panel.append(detail);
  }
  const note=document.createElement('p');note.className='muted';note.textContent=plan.level==='red'?'核对后需输入模拟验证码，不会直接执行。':'核对后需确认，不会直接执行。';panel.append(note);
  function add(label,action){
    const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=label;
    button.onclick=()=>{if(busy){toast('正在处理上一项操作，请稍候再试。');return;}if(!currentPlan || currentPlan.id!==plan.id || currentPlan.status!=='pending'){toast('该核对选项已失效，请查看最新操作卡片。');return;}action();};
    panel.append(button);
  }
  add('核对详情并继续',()=>openReviewDialog('review'));
  if(plan.editable_fields?.length)add('信息有误，修改',()=>openReviewDialog('edit'));
  add('取消本次操作',()=>act(async()=>{toast('正在取消本次操作…');await handleResult(await api('cancel',{plan_id:plan.id}));}));
  host.append(panel);
}
function wantsWorkflowCancellation(text){
  return /^(?:请)?(?:帮我|给我)?(?:取消|停止|终止)(?:一下)?(?:一个|一项|某个|当前|这个|这条|指定的)?(?:任务链|办理|办理事项|办理进度)(?:吧|。|！|!)?$/.test(text.trim());
}
function cancellableWorkflows(workflows){
  return (workflows || []).filter(w=>['running','waiting','paused','failed'].includes(w.status));
}
function showWorkflowCancellation(workflows){
  document.querySelectorAll('.workflow-cancel-picker').forEach(p=>p.remove());
  const items=cancellableWorkflows(workflows);
  message(items.length?'请选择要取消的办理事项，再点击「确认取消所选办理事项」。已完成步骤不会撤回，已创建的预约需另行取消。':'当前会话暂无可取消的办理事项。已完成、已取消或已转人工的任务不会重复取消。');
  if(!items.length)return;
  const form=document.createElement('form');form.className='workflow-cancel-picker';form.setAttribute('aria-label','选择要取消的办理事项');
  const list=document.createElement('fieldset');const legend=document.createElement('legend');legend.textContent='选择一项办理事项';list.append(legend);
  let selected=null;
  const confirm=document.createElement('button');confirm.type='submit';confirm.className='primary';confirm.textContent='确认取消所选办理事项';confirm.disabled=true;
  for(const w of items){
    const label=document.createElement('label');label.className='workflow-cancel-option';
    const radio=document.createElement('input');radio.type='radio';radio.name='workflow-cancel-target';radio.value=w.id;
    const info=document.createElement('span');const title=document.createElement('strong');title.textContent=w.nodes.map(n=>typeof taskName==='function'?taskName(n):n.tool).join(' → ');
    const detail=document.createElement('small');detail.textContent=(statusNames[w.status] || w.status)+' · '+w.nodes.filter(n=>n.status==='done').length+'/'+w.nodes.length+' 步完成 · '+w.id;
    info.append(title,detail);label.append(radio,info);list.append(label);
    radio.addEventListener('change',()=>{selected=w.id;confirm.disabled=false;});
  }
  const back=document.createElement('button');back.type='button';back.className='secondary';back.textContent='暂不取消';back.addEventListener('click',()=>form.remove());
  form.append(list,confirm,back);
  form.addEventListener('submit',e=>{e.preventDefault();if(!selected || busy)return;confirm.disabled=true;
    act(async()=>{try{const result=await api('workflow',{id:selected,action:'cancel'});form.remove();await handleResult(result);}finally{confirm.disabled=false;}});
  });
  $('#messages').lastElementChild.append(form);$('#messages').scrollTop=$('#messages').scrollHeight;
}
function renderSubscriptionChoices(box,subscriptions){
  const panel=document.createElement('section');panel.className='subscription-choices';panel.setAttribute('aria-label','选择要取消的订阅');
  const heading=document.createElement('h3');heading.textContent='选择要取消的订阅';panel.append(heading);
  const note=document.createElement('p');note.className='muted';note.textContent='仅本地模拟。选择后生成取消方案，仍需你确认；历史扣费不会退回。';panel.append(note);
  const items=Array.isArray(subscriptions)?subscriptions:[];
  for(const sub of items){
    const row=document.createElement('div');row.className='subscription-choice';
    const info=document.createElement('div');const name=document.createElement('strong');name.textContent=sub.name;info.append(name);
    const detail=document.createElement('small');detail.textContent=sub.status==='active'?yuan(sub.amount)+' · 下次扣费 '+sub.next_due:'已取消';info.append(detail);row.append(info);
    const button=document.createElement('button');button.type='button';button.className='secondary';button.disabled=sub.status!=='active';button.textContent=button.disabled?'已取消':'选择取消';button.setAttribute('aria-label',button.disabled?sub.name+'已取消':'选择取消'+sub.name);
    button.addEventListener('click',()=>{if(busy)return;chat('规则：取消'+sub.name+'订阅',{preserveDraft:true});});row.append(button);panel.append(row);
  }
  if(!items.some(sub=>sub.status==='active')){const empty=document.createElement('p');empty.textContent='暂无可取消的订阅。';panel.append(empty);}
  box.querySelector('.plan-card').append(panel);
}
const $ = selector => document.querySelector(selector);
let moneyHidden=false;
const yuan = n => moneyHidden?'••••':'¥' + (n / 100).toLocaleString('zh-CN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const esc = x => String(x).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let currentView = 'overview', state, currentPlan, busy = false, auditData, selectedReport;
const viewNames = {overview:['返回对话','泊岸客','说说你想办理的业务。'],bills:['账单分析','看清每一笔，规划下一步。','基于模拟账本统计，所有数字均可追溯。'],wealth:['理财中心','适合自己的，才是好选择。','先了解风险，再决定如何安排你的资金。'],audit:['安全与审计','每一步，都有迹可循。','从权限判断到执行回执，查看完整的操作记录。']};
function renderRiskQuestionnaire(){
  const form=$('#assessment');form.replaceChildren();let group='';
  if(!$('#assessment-demo')){
    const demo=document.createElement('section');demo.className='assessment-demo';
    const copy=document.createElement('div');
    const title=document.createElement('strong');title.textContent='评审快速体验';
    const note=document.createElement('p');note.textContent='一键生成最高 C5 模拟等级，仅供评审演示，不代表真实风险能力。购买仍需确认与强验证。';
    copy.append(title,note);
    const button=document.createElement('button');button.id='assessment-demo';button.type='button';button.className='primary';button.textContent='一键测评 · C5';
    button.addEventListener('click',()=>act(async()=>{
      button.disabled=true;
      try{
        const result=await api('assessment/demo',{demo:true});await refresh();
        $('#assessment-result').textContent=result.message;
        const assessment=state.account.assessment;
        $('#assessment-continue').classList.toggle('hidden',!assessment?.valid||assessment.lowest||!assessment.eligible);
        $('#assessment-result').scrollIntoView({behavior:'smooth',block:'center'});toast(result.message);
      }finally{button.disabled=false;}
    }));
    demo.append(copy,button);form.before(demo);
  }
  function choices(name,title,options){
    const field=document.createElement('fieldset');field.className='risk-question';
    const legend=document.createElement('legend');legend.textContent=title;field.append(legend);
    const list=document.createElement('div');list.className='risk-options';
    for(const [value,text] of options){
      const label=document.createElement('label');label.className='risk-option';
      const radio=document.createElement('input');radio.type='radio';radio.name=name;radio.value=value;radio.required=true;
      const caption=document.createElement('span');caption.textContent=text;label.append(radio,caption);list.append(label);
    }
    field.append(list);form.append(field);
  }
  const ordered=state.account.questionnaire.questions.map((q,index)=>[index,q]).sort((a,b)=>['财务状况','投资知识','投资经验','投资目标','风险偏好','基本情况'].indexOf(a[1].group)-['财务状况','投资知识','投资经验','投资目标','风险偏好','基本情况'].indexOf(b[1].group));
  let displayIndex=0;
  for(const [index,q] of ordered){
    if(group!==q.group){group=q.group;const title=document.createElement('h3');title.textContent=group;form.append(title);}
    choices(q.id,(++displayIndex)+'. '+q.title,q.options.map((text,i)=>[String(i),text]));
  }
  choices('capacity','你是否具备完全民事行为能力？',[['yes','是'],['no','否／不确定']]);
  const declaration=document.createElement('label');const check=document.createElement('input');check.type='checkbox';check.name='truthful';check.required=true;declaration.append(check,document.createTextNode('我已独立如实填写，理解本测评仅为演示，情况重大变化时应重新测评。'));form.append(declaration);
  const button=document.createElement('button');button.className='primary';button.type='submit';button.textContent='提交并查看评估结果';form.append(button);
}
viewNames.assessment=['风险测评','了解风险，再做选择。','独立测评 · 每年更新一次'];
viewNames.services=['业务记录','业务记录','查看已办理业务、预约与待处理事项。'];
let lastUncertainRequest=null;
function safeReadRequest(path,body){return body===undefined||['report','recovery','health-check'].includes(path)||(path==='wealth/goal'&&Object.keys(body).length===0);}
async function api(path, body) {
  if(typeof document!=='undefined'){
    const indicator=document.getElementById('assistant-working');
    const stages={chat:'正在理解需求并规划办理步骤…',report:'正在读取账单并汇总…',state:'正在同步最新业务状态…',confirm:'正在核对授权并提交业务…',challenge:'正在生成本次业务的验证挑战…',recovery:'正在核实执行记录，请勿重复提交…','workflow/rollback':'正在核对回退范围与最新状态…','wealth/goal':'正在查询数据并测算目标安排…'};
    if(indicator)indicator.textContent=stages[path]||'正在处理，请稍候…';
  }
  const readOnly=safeReadRequest(path,body),requestId=body===undefined?null:crypto.randomUUID();
  for(let attempt=0;attempt<(readOnly?2:1);attempt++){
    let response,data;
    try{
      response=await fetch('/api/'+path,{method:body===undefined?'GET':'POST',headers:body===undefined?{}:{'Content-Type':'application/json','X-Bank-Client':'sandbox-ui','X-Request-ID':requestId},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(path==='chat'?75000:readOnly?15000:35000)});
      if(readOnly&&response.status>=500&&attempt===0)continue;
      data=await response.json();
    }catch(error){
      if(readOnly&&attempt===0)continue;
      if(!readOnly)lastUncertainRequest={request_id:requestId,...(typeof body?.plan_id==='string'?{plan_id:body.plan_id}:{})};
      throw new Error(readOnly?'查询服务暂不可用，已有限重试；未重新提交资金操作。':'连接中断或超时，操作结果尚不确定。请先「核实最新状态」，不要直接重复提交。');
    }
    if(!response.ok){if(!readOnly&&response.status>=500)lastUncertainRequest={request_id:requestId,...(typeof body?.plan_id==='string'?{plan_id:body.plan_id}:{})};const error=new Error(data.error||'请求失败');error.safeModelRetry=path==='chat'&&response.status===400&&/模型/.test(data.error||'')&&/未创建任务/.test(data.error||'');throw error;}
    return data;
  }
}
function toast(text) {$('#toast').textContent=text; $('#toast').classList.remove('hidden'); clearTimeout(toast.timer); toast.timer=setTimeout(()=>$('#toast').classList.add('hidden'),4500);}
function message(text, role='assistant', result=null) {
  const concise=role==='assistant'&&result?.response_style==='model-concise'&&typeof result.display_message==='string';
  if(concise)text=result.display_message;
  if(role==='user'&&typeof recordShortcutUsage==='function')recordShortcutUsage(text);
  const node=document.createElement('div');node.className='message '+(['assistant','user','system'].includes(role)?role:'system');
  const label=document.createElement('div');label.className='message-label';label.textContent=role==='user'?'你':role==='assistant'?'泊岸客':'提示与状态';node.append(label);
  if(role==='assistant'){const avatar=document.createElement('span');avatar.className='assistant-avatar';avatar.setAttribute('aria-hidden','true');avatar.textContent='泊';label.prepend(avatar);const context=BankAnswers.presentation(result);if(context){const badge=document.createElement('span');badge.className='reply-context reply-context-'+context.tone;badge.textContent=context.label;label.append(badge);}}
  const body=document.createElement('div');body.className='answer-body';
  if(role==='assistant' && result&&BankAnswers.heading(result)!=='泊岸客为你整理'){const heading=document.createElement('strong');heading.className='answer-heading';heading.textContent=BankAnswers.heading(result);body.append(heading);}
  const content=document.createElement('div');content.className='answer-content'+(concise?' model-answer':'');content.innerHTML=BankAnswers.render(text,{listed:role==='assistant',model:concise});body.append(content);if(role==='assistant'&&result?.knowledge_answer){const sources=document.createElement('div');sources.innerHTML=BankAnswers.sources(result);body.append(sources);}node.append(body);if(concise&&typeof result.response_notice==='string'){const note=document.createElement('p');note.className='model-response-note';note.textContent=result.response_notice;node.append(note);}$('#messages').append(node);const revealed=role==='assistant'&&typeof BankReply!=='undefined'?BankReply.show(node,content):Promise.resolve();if(role==='assistant')revealed.then(()=>{if(typeof BankRelated!=='undefined')BankRelated.render(node,text,result);});if(typeof followConversation==='function')followConversation(role==='user');else $('#messages').scrollTop=$('#messages').scrollHeight;return revealed;
}
function transactionHTML(t) {const positive=t.amount>0; return `<div class="transaction"><div class="transaction-icon">${positive?'↓':t.kind==='transfer'?'↗':t.kind==='invest'?'◇':'▣'}</div><div class="transaction-info"><b>${esc(t.name)}</b><small>${esc(t.at.slice(0,10))} · ${esc(t.category)}</small>${t.memo?`<small>备注：${esc(t.memo)}</small>`:''}</div><div class="transaction-amount ${positive?'income':''}">${positive?'+':'−'}${yuan(Math.abs(t.amount))}${t.kind==='expense' && t.amount<=-300000?'<small>大额消费 · 待核对</small>':''}</div></div>`;}
async function refresh() {
  state=await api('state'); $('#connection-error').classList.add('hidden');
  $('#balance').textContent=yuan(state.account.balance); $('#expense').textContent=yuan(state.expense); $('#daily').textContent=yuan(state.daily);
  $('#security-state').textContent=state.account.locked?'已锁定':'正常';$('#security-detail').textContent=state.account.locked?'写操作暂停，查询仍可使用':`异常累计 ${state.account.failures}/3 · 服务端权限控制`;
  $('#recent-transactions').innerHTML=state.transactions.slice(0,4).map(transactionHTML).join('');$('#all-transactions').innerHTML=state.transactions.map(transactionHTML).join('');
  $('#bill-month').textContent=state.month;
  $('#category-chart').innerHTML=state.categories.map(c=>`<div class="chart-row"><span>${esc(c.category)}</span><progress class="chart-progress" max="${state.expense || 1}" value="${c.amount}" aria-label="${esc(c.category)}消费占比"></progress><span>${yuan(c.amount)}</span></div>`).join('') || '<p class="muted">本月暂无消费。</p>';
  const assessment=state.account.assessment;
  const assessmentPrefix=assessment?.demo?'评审演示 · ':'';
  $('#risk-badge').textContent=assessment?.valid?assessmentPrefix+'当前 C'+state.account.risk+' '+assessment.label:assessment?.status||'未测评';
  $('#assessment-status').textContent=assessment?.valid?assessmentPrefix+'C'+state.account.risk+' '+assessment.label+' · 有效至 '+assessment.expires_at.slice(0,10):'未测评或已过期 · 完成测评后才可申购';
  $('#open-assessment').textContent=assessment?.valid?'重新测评':'前往测评';
  $('#products').innerHTML=state.products.map(p=>`<article class="product"><div class="product-top"><h3>${esc(p.name)}</h3><span class="badge ${p.risk===1?'green':p.risk===2?'yellow':'red'}">R${p.risk}</span></div><p>${esc(p.description)}</p><div class="product-bottom"><span>${esc(p.term)} · ${yuan(p.min)} 起购</span><button class="secondary" data-prompt="申购${esc(p.name)}${p.min/100}元">模拟申购 ↗</button></div></article>`).join('');
  $('#holdings').innerHTML=state.holdings.length?state.holdings.map(h=>`<div class="plan-detail"><span>${esc(state.products.find(p=>p.id===h.product)?.name || h.product)}</span><b>${yuan(h.amount)}</b></div>`).join(''):'<span class="muted">暂无模拟持仓。申购成功后将在这里展示。</span>';
  if(currentView==='audit') await loadAudit();
  renderServices();
  renderCapabilityNote();
  $('#assistant-launcher').textContent=state.pending_plan?'待确认 · 问助手':'问助手';
  if(!currentPlan && state.pending_plan)renderPlan(state.pending_plan);
  if(selectedReport)renderReport(selectedReport);
  document.dispatchEvent(new Event('bank-state'));
  if(currentPlan?.status==='pending'&&!$('.review-options'))renderReviewOptions(currentPlan);
}
async function setView(view) {if(!viewNames[view])return;currentView=view;document.body.classList.toggle('chat-home',view==='overview');document.querySelectorAll('.view').forEach(v=>v.classList.toggle('hidden',v.id!==view+'-view'));document.querySelectorAll('.nav').forEach(v=>v.classList.toggle('active',v.dataset.view===view));$('#page-label').textContent=viewNames[view][0];$('#page-title').textContent=viewNames[view][1];$('#page-subtitle').textContent=viewNames[view][2];if(view==='audit')await loadAudit();}
async function loadAudit(){auditData=await api('audit');$('#audit-status').textContent=`${auditData.valid?'✓ 哈希链校验通过':'✕ 哈希链校验失败'} · ${auditData.entries.length} 条记录。${auditData.note}`;$('#audit-list').innerHTML=auditData.entries.map(e=>`<details class="audit-entry"><summary>#${e.seq} ${esc(e.event)}<br><small>${esc(e.at.slice(0,19).replace('T',' '))}</small></summary><pre>${esc(JSON.stringify(e.detail,null,2))}</pre><small>HASH ${esc(e.hash)}</small></details>`).join('');}
function renderPlan(plan){currentPlan=plan;const box=$('#plan-container');if(!plan){box.innerHTML='';renderReviewOptions(null);return;}const level={yellow:'黄色 · 明确确认',red:'红色 · 确认 + 模拟强验证'};const status={cancelled:'已取消',superseded:'已被新任务替换',handoff:'已转人工',expired:'已过期'};const pending=plan.status==='pending';let html=`<div class="plan-card"><span class="badge ${plan.level}">${level[plan.level] || plan.level}</span><h3>${esc(plan.label || (plan.kind==='transfer'?'转账':'申购'))}详情 · ${plan.status==='executed'?'已完成':pending?'待你确认':status[plan.status] || plan.status}</h3><div class="plan-detail"><span>操作对象</span><b>${esc(plan.name)}</b></div>${plan.amount>0?`<div class="plan-detail"><span>${plan.kind==='card_limit'?'限额':'金额'}</span><b>${yuan(plan.amount)}</b></div>`:''}${plan.details?`<p class="notice">${esc(plan.details)}</p>`:''}`;
  if(plan.policy_reason)html+=`<p class="policy-explanation">${plan.status==='executed'?'执行前权限判断：':''}${esc(plan.policy_reason)}</p>`;
  if(plan.kind==='transfer'||plan.kind==='schedule_transfer'){const contact=state?.contacts.find(c=>c.id===plan.target);if(contact)html+=`<div class="plan-detail"><span>收款账户</span><b>${esc(contact.phone)} · 尾号 ${esc(contact.tail)}</b></div>`;}
  if(typeof BankTransfer!=='undefined')html+=BankTransfer.review(plan,yuan);
  html+=`<div class="dag" aria-label="任务依赖图">${plan.dag.map(n=>`<div class="dag-node ${n.state}"><span>${n.state==='done'?'✓':n.state==='waiting'?'◉':'○'}</span><span>${esc(n.label)}${n.depends_on.length>1?'（余额与权限检查汇合）':''}</span></div>`).join('')}</div>`;
  if(pending && plan.kind==='payment_password')html+='<div class="notice">仅修改本地模拟密码，请勿输入真实银行密码。首次使用可直接设置；需演示验证码验证。</div><label>新模拟支付密码<input id="payment-password" type="password" inputmode="numeric" maxlength="6" autocomplete="new-password" aria-label="新模拟支付密码"></label><label>再次输入<input id="payment-password-repeat" type="password" inputmode="numeric" maxlength="6" autocomplete="new-password" aria-label="再次输入模拟支付密码"></label>';
  if(pending){html+=`<div class="muted">10 分钟内有效；执行前会重新检查余额与累计额度。</div>`;if(plan.level==='red')html+='<div class="otp-row"><input id="otp-input" inputmode="numeric" maxlength="6" aria-label="模拟验证码" placeholder="输入模拟验证码"><button class="secondary" id="challenge">获取演示码</button></div><div class="otp-code" id="otp-code">验证为流程演示，不是真实短信认证。</div>';html+='<div class="plan-buttons"><button class="secondary" id="cancel-plan">取消</button><button class="primary" id="confirm-plan">确认并执行模拟操作</button></div>';}
  if(pending && plan.editable_fields?.length)html+='<button class="text-button" id="edit-plan">修改详情（重新授权）</button><div id="plan-editor"></div>';
  if(pending && plan.transfer_review)html+='<p id="transfer-expiry" class="muted">方案有效期按服务端时间校验。</p>';
  if(plan.result)html+=`<div class="notice"><b>${esc(plan.outcome_label || '模拟业务已完成')}</b><div class="receipt-summary">${BankAnswers.render(plan.result.summary || '')}</div>模拟回执：${esc(plan.result.receipt)}<br>执行时余额：${yuan(plan.result.balance)}${plan.result.due?'<br>后续结算／执行时间：'+esc(plan.result.due.slice(0,19)):''}</div>`;box.innerHTML=html+'</div>';
  if(plan.status==='executed')box.querySelector('h3').textContent=(plan.label || '业务')+' · '+(plan.outcome_label || '模拟业务已完成');
  if(plan.transfer_review&&pending){$('#confirm-plan').textContent=plan.kind==='schedule_transfer'?'确认预约并授权到期执行':`确认转给${plan.name} ${yuan(plan.amount)}`;}
  if(plan.kind==='subscription_list' && plan.status==='executed')renderSubscriptionChoices(box,plan.result?.subscriptions);
  addPlanCompletionButton(plan,box);
  if(typeof renderCompletedResult==='function')renderCompletedResult(plan);
  renderReviewOptions(plan);
  box.scrollTop=0;
}
async function handleResult(result){$('#bank-assistant').classList.remove('assistant-home');if($('#existing-workflow-dialog')?.open)$('#existing-workflow-dialog').close();if($('#review-dialog')?.open)$('#review-dialog')?.close();await message(result.message,'assistant',result);if(result.clear_plan)renderPlan(null);if(result.plan)renderPlan(result.plan);if(result.report)selectedReport=result.report;if(result.view)await setView(result.view);await refresh();if(result.transfer_intent&&!result.defer_transfer_entry&&!result.transfer_intent.requires_owned_account&&typeof BankTransfer!=='undefined')BankTransfer.showPicker();if(result.workflow_focus)openExistingWorkflow(result.workflow_focus,result.plan);if(result.ui_action==='assessment'||/风险测评未完成或已过期/.test(result.message||''))await BankWealth.showAssessment();if(result.ui_action==='gold')await BankWealth.showGold();if(result.ui_action==='statement')openStatement();if(result.ui_action==='account_details')openAccountDetails();requestAnimationFrame(()=>{if(typeof followConversation==='function')followConversation();});}
async function act(fn){
  if(busy)return;
  busy=true;$('#send').disabled=true;
  const working=$('#assistant-working'),started=performance.now();
  if(working){working.textContent='正在处理，请稍候…';working.classList.remove('hidden');}
  try{return await fn();}
  catch(e){message(e.message,'system');toast(e.message);document.dispatchEvent(new CustomEvent('bank-error',{detail:e.message}));}
  finally{
    if(typeof BankReply!=='undefined')await BankReply.wait();
    // Keep fast local responses perceptible without delaying their results or requests.
    const remaining=350-(performance.now()-started);
    if(working&&remaining>0)await new Promise(resolve=>setTimeout(resolve,remaining));
    busy=false;$('#send').disabled=false;working?.classList.add('hidden');
    document.dispatchEvent(new Event('bank-idle'));
  }
}
async function chat(text,{preserveDraft=false,memo,displayText}={}){if(!text.trim())return;$('#bank-assistant').classList.remove('assistant-home');openAssistant();return act(async()=>{message(displayText||text,'user');if(!preserveDraft)$('#chat-input').value='';if(typeof BankWealthGuide!=='undefined'&&BankWealthGuide.wantsCashflow(text)){await BankWealthGuide.analyzeCashflow();return;}if(typeof BankWealth!=='undefined'&&BankWealth.wantsPicker(text)){await refresh();await BankWealth.showPicker(text);return {message:'已查询账户并更新理财建议',local:true};}if(typeof BankTransfer!=='undefined'&&BankTransfer.wantsPicker(text)){await refresh();BankTransfer.showPicker();return;}const textIsWorkflowCancel=wantsWorkflowCancellation(text);if(textIsWorkflowCancel){await refresh();showWorkflowCancellation(state.workflows);return;}try{const result=await api('chat',{text,...(memo!==undefined?{memo}:{})});await handleResult(result);return result;}
catch(error){
  if(error.safeModelRetry){
    message(error.message,'assistant');
    const host=$('#messages').lastElementChild,actions=document.createElement('div');actions.className='plan-buttons';
    for(const [label,run] of [['重试原需求',()=>chat(text,{preserveDraft:true,memo})],['编辑需求',()=>{$('#chat-input').value=text;$('#chat-input').focus();}]]){
      const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=label;b.onclick=()=>{if(busy)return;for(const button of actions.children)button.disabled=true;run();};actions.append(b);
    }host?.append(actions);
  }else throw error;
}});}
document.addEventListener('click',e=>{const prompt=e.target.closest('[data-prompt]');if(prompt){chat(prompt.dataset.prompt);return;}const nav=e.target.closest('[data-view]');if(nav)setView(nav.dataset.view).catch(e=>toast(e.message));});
$('#chat-form').addEventListener('submit',e=>{e.preventDefault();chat($('#chat-input').value);});
$('#chat-input').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){e.preventDefault();chat(e.target.value);}});
$('#handoff').addEventListener('click',()=>chat('申请人工接管'));
$('#plan-container').addEventListener('click',e=>{if(!currentPlan)return;const id=e.target.id;const pid=currentPlan.id;if(id==='challenge')act(async()=>{const r=await api('challenge',{plan_id:pid});if(r.demo_code){$('#otp-code').textContent=`演示码：${r.demo_code}（2 分钟有效，请手动输入）`;}else message(r.message);await refresh();});if(id==='confirm-plan')act(async()=>{const code=$('#otp-input')?.value || '';const passwordPlan=currentPlan?.kind==='payment_password';const fields=passwordPlan?{password:$('#payment-password')?.value,repeat:$('#payment-password-repeat')?.value}:{};if(passwordPlan){$('#payment-password').value='';$('#payment-password-repeat').value='';}await handleResult(await api(passwordPlan?'payment-password':'confirm',{plan_id:pid,confirmed:true,code,...fields}));});if(id==='cancel-plan')act(async()=>handleResult(await api('cancel',{plan_id:pid})));});
$('#open-assessment').onclick=()=>act(()=>BankWealth.showAssessment());
$('#assessment-continue').onclick=()=>act(async()=>{if(typeof BankWealthGuide!=='undefined'&&BankWealthGuide.pendingGuide){BankWealthGuide.pendingGuide=false;await setView('overview');openAssistant();return BankWealthGuide.showSelection();}return BankWealth.openOrder('invest',BankWealth.assessmentProduct||'');});
$('#assessment').addEventListener('submit',e=>{e.preventDefault();const data=new FormData(e.target);act(async()=>{const r=await api('assessment',{answers:{version:state.account.questionnaire.version,choices:state.account.questionnaire.questions.map(q=>Number(data.get(q.id))),capacity:data.get('capacity')==='yes',truthful:data.get('truthful')==='on'}});toast('测评已完成，请阅读评估结果。');await refresh();$('#assessment-result').textContent=r.message+(r.assessment?.valid?' 等级匹配范围：'+r.assessment.matching+'；仍需满足产品准入、期限等要求。':'');$('#assessment-continue').classList.toggle('hidden',!r.assessment?.valid||r.assessment.lowest||!r.assessment.eligible);$('#assessment-result').scrollIntoView({block:'center',behavior:'smooth'});});});
$('#export-audit').addEventListener('click',()=>act(async()=>{await loadAudit();const url=URL.createObjectURL(new Blob([JSON.stringify(auditData,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='bank-audit.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}));
$('#today').textContent=new Intl.DateTimeFormat('zh-CN',{year:'numeric',month:'long',day:'numeric',timeZone:'Asia/Shanghai'}).format(new Date());
function renderReport(r){$('#bill-month').textContent=r.start+' 至 '+r.end;$('#bills-view h2').textContent='所选期间消费分布';$('#report-form [name=start]').value=r.start;$('#report-form [name=end]').value=r.end;$('#category-chart').innerHTML=Object.entries(r.categories).map(([name,value])=>`<div class="chart-row"><span>${esc(name)}</span><progress class="chart-progress" aria-label="${esc(name)}消费占比" max="${r.expense || 1}" value="${value}"></progress><span>${yuan(value)}</span></div>`).join('') || '<p class="muted">所选期间无消费记录。</p>';$('#all-transactions').innerHTML=r.transactions.map(transactionHTML).join('') || '<div class="padded muted">所选期间无流水。</div>';$('#report-summary').textContent=`期间消费 ${yuan(r.expense)} · ${r.transactions.length} 笔流水 · ${r.anomalies.length} 笔大额提示`;$('#monthly-report').innerHTML=Object.entries(r.monthly).map(([month,value])=>`<span class="badge">${esc(month)} ${yuan(value)}</span>`).join(' ');}
function installExtensions(){const section=document.createElement('section');section.id='services-view';section.className='view hidden';section.innerHTML=`<div class="notice">模拟业务，不涉及真实交易；预约需保持本机服务运行。</div><div class="section-heading"><h2>模拟卡片</h2></div><div id="cards-list" class="panel padded"></div><div class="section-heading"><h2>办理进度</h2><button id="refresh-tasks" class="text-button">刷新状态 ↻</button></div><div id="workflow-list"></div><div class="section-heading"><h2>预约与待结算</h2></div><div id="jobs-list"></div><div class="section-heading"><h2>AA应收记录</h2></div><div id="aa-list"></div><p class="muted" id="model-status"></p>`;$('.content-column').append(section);const report=document.createElement('div');report.className='panel padded report-controls';report.innerHTML='<form id="report-form"><label>开始日期<input type="date" name="start" required></label><label>结束日期<input type="date" name="end" required></label><button class="primary">查询报告</button><button type="button" class="secondary" id="export-report">导出报告</button></form><p class="muted" id="report-summary">选择日期查询，最多 366 天。</p><div id="monthly-report"></div>';$('#bills-view').prepend(report);const localDate=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());$('#report-form [name=start]').value=localDate.slice(0,4)+'-01-01';$('#report-form [name=end]').value=localDate;$('#report-form').addEventListener('submit',e=>{e.preventDefault();act(async()=>{const values=new FormData(e.target);await handleResult(await api('report',{start:values.get('start'),end:values.get('end')}));});});$('#export-report').addEventListener('click',()=>{if(!selectedReport)return toast('请先查询报告。');downloadJSON(selectedReport,'bank-report.json');});$('#refresh-tasks').addEventListener('click',()=>act(refresh));section.addEventListener('click',e=>{const control=e.target.closest('[data-workflow-action]');if(control)act(async()=>handleResult(await api('workflow',{id:control.dataset.id,action:control.dataset.workflowAction})));const cancel=e.target.closest('[data-job-cancel]');if(cancel)act(async()=>handleResult(await api('job/cancel',{id:cancel.dataset.jobCancel})));});$('.version').textContent='COMPETITION MVP / 0.2';$('.input-foot>span:last-child').textContent='本机服务 ▣';}
const statusNames={pending:'待执行',waiting:'待确认',running:'执行中',done:'完成',completed:'完成',paused:'已暂停',failed:'失败待处理',cancelled:'已取消',handoff:'模拟人工处理',scheduled:'已预约',blocked:'已阻止',expired:'已过期',awaiting_payment:'待付款'};
function renderServices(){if(!$('#cards-list'))return;$('#cards-list').innerHTML=(state.cards || []).map(c=>`<div class="plan-detail"><span>${esc(c.name)} · ${c.status==='active'?'正常':'已挂失'}</span><b>限额 ${yuan(c.spending_limit)}</b></div>`).join('');$('#workflow-list').innerHTML=(state.workflows || []).map(w=>`<article class="task-card"><div class="product-top"><b>${esc(w.id)}</b><span class="badge">${statusNames[w.status] || esc(w.status)}</span></div><ol class="task-nodes">${w.nodes.map(n=>`<li><span>${esc(n.tool)} <small>${n.depends_on.length?'依赖 '+esc(n.depends_on.join(', ')):'起点'}</small></span><span>${statusNames[n.status] || esc(n.status)}</span></li>`).join('')}</ol>${['running','waiting','paused','failed'].includes(w.status)?`<div class="plan-buttons">${['running','waiting'].includes(w.status)?`<button class="secondary" data-workflow-action="pause" data-id="${w.id}">暂停办理</button>`:''}<button class="secondary" data-workflow-action="resume" data-id="${w.id}">继续办理</button><button class="secondary" data-workflow-action="cancel" data-id="${w.id}">取消办理</button></div>`:''}</article>`).join('') || '<p class="muted">暂无办理记录</p>';$('#jobs-list').innerHTML=(state.jobs || []).map(j=>`<article class="task-card"><div class="product-top"><b>${j.kind==='redeem'?'赎回结算':'预约转账'} · ${esc(j.payload.name)}</b><span class="badge">${statusNames[j.status] || esc(j.status)}</span></div><p>${yuan(j.payload.amount)} · ${esc(j.due.slice(0,19).replace('T',' '))} 北京时间</p>${j.result?`<p class="muted">${esc(j.result.summary || j.result.reason || '')}</p>`:''}${['scheduled','blocked'].includes(j.status)?`<button class="secondary" data-job-cancel="${j.id}">取消未执行预约</button>`:''}</article>`).join('') || '<p class="muted">暂无待处理预约</p>';$('#aa-list').innerHTML=(state.aa_requests || []).map(a=>`<article class="task-card"><b>${esc(a.id)}</b>${a.payload.map(p=>`<div class="plan-detail"><span>${esc(state.contacts.find(c=>c.id===p.contact)?.name || p.contact)}</span><b>${yuan(p.amount)} · 待付款</b></div>`).join('')}</article>`).join('') || '<p class="muted">暂无AA收款单，未付款应收不会计入余额。</p>';$('#model-status').textContent=`模型模式：${state.planner?.provider || 'rules'}；${state.planner?.last_status || '未调用'}`;}
function downloadJSON(data,name){const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function setupNavigation(){
  const icons={
    overview:'<rect x="3" y="5" width="18" height="15" rx="2"/><path d="M3 9h18M7 15h4"/>',
    bills:'<path d="M5 3h14v18l-3-2-4 2-4-2-3 2V3zM9 7h6M9 11h6M9 15h3"/>',
    wealth:'<path d="M4 3v17h17M7 14l4-4 4 3 6-7M16 6h5v5"/>',
    audit:'<path d="M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3zM8 12l3 3 5-6"/>',
    services:'<rect x="4" y="5" width="16" height="16" rx="2"/><path d="M9 5V3h6v2M8 10l1 1 2-2M13 10h3M8 16l1 1 2-2M13 16h3"/>'
  };
  document.querySelectorAll('.sidebar .nav').forEach(button=>{
    button.innerHTML=`<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[button.dataset.view]}</svg>`;
    const label=document.createElement('span');
    label.className='nav-label';
    label.textContent=viewNames[button.dataset.view][0];
    button.append(label);
  });
}
function openAssistant(){
  if(matchMedia('(max-width:930px)').matches){document.body.classList.add('assistant-open');$('#assistant-launcher').setAttribute('aria-expanded','true');}
  $('#chat-input').focus();
}
function closeAssistant(){if($('#assistant-focus-dialog')?.open){$('#assistant-focus-dialog').close();return;}document.body.classList.remove('assistant-open');$('#assistant-launcher').setAttribute('aria-expanded','false');$('#assistant-launcher').focus();}
function installP0(){
  $('.agent-panel').id='bank-assistant';
  const close=document.createElement('button');close.id='assistant-close';close.className='text-button';close.textContent='收起';close.setAttribute('aria-label','收起助手');$('.agent-head').append(close);
  close.addEventListener('click',closeAssistant);$('#assistant-launcher').addEventListener('click',openAssistant);
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!document.querySelector('dialog[open]')&&document.body.classList.contains('assistant-open'))closeAssistant();});
  $('#plan-container').addEventListener('click',e=>{if(e.target.id==='edit-plan')renderEditor();if(e.target.id==='discard-edit'){renderPlan(currentPlan);}});
  $('#plan-container').addEventListener('submit',e=>{if(e.target.id!=='amend-form')return;e.preventDefault();const values=new FormData(e.target),changes={},planId=currentPlan.id;
    for(const field of currentPlan.editable_fields){const value=String(values.get(field));if(field==='amount'){if(!/^\d+(\.\d{1,2})?$/.test(value)){toast('金额需为正数，最多两位小数。');return;}const [whole,decimal='']=value.split('.');changes.amount=Number(whole)*100+Number(decimal.padEnd(2,'0'));}else changes[field]=field==='due'?value+':00+08:00':value;}
    act(async()=>handleResult(await api('amend',{plan_id:planId,changes})));
  });
  const info=document.createElement('details');info.id='capability-note';info.className='panel padded capability-note';info.innerHTML='<summary>演示能力与真实接入边界</summary><div id="capability-content"></div>';$('#audit-view').prepend(info);
}
function renderEditor(){
  const p=currentPlan;if(!p || p.status!=='pending')return;
  let fields='';
  if(p.editable_fields.includes('target')){const targets=['transfer','schedule_transfer'].includes(p.kind)?state.contacts:state.products;fields+=`<label>${['transfer','schedule_transfer'].includes(p.kind)?'收款人':'产品'}<select name="target">${targets.map(t=>`<option value="${esc(t.id)}" ${t.id===p.target?'selected':''}>${esc(t.name)}${t.tail?' · 尾号 '+esc(t.tail):''}</option>`).join('')}</select></label>`;}
  if(p.editable_fields.includes('amount'))fields+=`<label>金额（元）<input name="amount" inputmode="decimal" value="${(p.amount/100).toFixed(2)}" required></label>`;
  if(p.editable_fields.includes('due'))fields+=`<label>预约时间（北京时间）<input type="datetime-local" name="due" value="${esc(p.due.slice(0,16))}" required></label>`;
  $('#plan-editor').innerHTML=`<form id="amend-form" class="edit-plan">${fields}<p class="muted">保存成功后旧计划与验证码立即失效；其他步骤不变。未保存前不能确认执行。</p><button class="primary" type="submit">保存修改，重新确认</button><button class="secondary" id="discard-edit" type="button">放弃修改</button></form>`;
  $('#confirm-plan').disabled=true;const challenge=$('#challenge');if(challenge)challenge.disabled=true;$('#plan-editor input, #plan-editor select')?.focus();
}
function renderCapabilityNote(){
  if(!$('#capability-content'))return;
  $('#audit-view .section-heading .badge').textContent='策略 v0.2';
  $('#capability-content').innerHTML=Object.values(state.capabilities || {}).map(t=>`<p>${esc(t)}</p>`).join('')+'<p>安全校验在服务端；本地审计哈希链不等于外部可信存证。受限公式计算不等于任意代码容器沙箱。</p>';
  const explanations=$$('#audit-view .policy p');
  if(explanations.length===3){explanations[0].textContent='余额、账单、产品和卡片状态等查询。';explanations[1].textContent='日累计转账不超过 ¥1,000；订阅查询/取消、模拟银行卡申请、AA应收单。';explanations[2].textContent='日累计转账超过 ¥1,000；预约转账、申购/赎回、挂失/解挂、限额调整。部分业务采用更严格的演示策略。';}
}
const $$=selector=>document.querySelectorAll(selector);
installExtensions();
installP0();
setupNavigation();
function installAssistantDesign(){
  installTransferPasswordGate();
  document.addEventListener('bank-state',()=>{
    const cards=document.querySelectorAll('#workflow-list .task-card');
    (state?.workflows||[]).forEach((workflow,index)=>{
      const card=cards[index];if(workflow.status!=='cancelled'||!card||card.querySelector('.workflow-return'))return;
      const button=document.createElement('button');button.type='button';button.className='primary workflow-return';button.textContent='返回对话';
      button.onclick=()=>{if(busy)return toast('正在处理，请稍候。');openAssistant();$('#chat-input').scrollIntoView({block:'nearest'});$('#chat-input').focus();};card.append(button);
    });
  });
  $('.agent-disclaimer').textContent='模拟业务 · 资金操作需确认';
  $('#chat-input').placeholder='想查什么，或想办什么？';
  const starters=document.createElement('div');starters.className='assistant-starters';starters.setAttribute('aria-label','快捷指令栏');
  const shortcuts=document.createElement('div');shortcuts.className='assistant-quick-services';shortcuts.setAttribute('aria-label','常用服务快捷栏');
  for(const [label,icon,action] of [['智能转账','↗',()=>BankTransfer.open()],['账单洞察','▤',()=>{$('#assistant-focus-dialog')?.close();document.body.classList.remove('assistant-open');setView('bills');}],['理财规划','◇',()=>chat('我要理财',{preserveDraft:true})],['卡号查询','▣',()=>openAccountDetails()],['开户行查询','⌂',()=>openAccountDetails()],['修改支付密码','⚿',()=>chat('修改支付密码',{preserveDraft:true})],['打印流水','▤',()=>openStatement()]]){
    const button=document.createElement('button');button.type='button';button.innerHTML=`<span aria-hidden="true">${icon}</span><b>${label}</b>`;button.onclick=()=>{if(busy)return toast('正在处理，请稍候。');action();};shortcuts.append(button);
  }
  starters.append(shortcuts);
  $('.agent-disclaimer').after(starters);
  const working=document.createElement('p');working.id='assistant-working';working.className='hidden';working.setAttribute('role','status');working.textContent='正在处理请求，请稍候…';$('#chat-form').before(working);
  const dialog=document.createElement('dialog');dialog.id='assistant-focus-dialog';dialog.setAttribute('aria-label','泊岸客专注对话');document.body.append(dialog);
  const focus=document.createElement('button');focus.id='assistant-focus';focus.className='text-button';focus.type='button';focus.textContent='专注对话';focus.setAttribute('aria-haspopup','dialog');$('.agent-head').append(focus);
  focus.addEventListener('click',()=>{if(dialog.open){dialog.close();return;}dialog.append($('#bank-assistant'));focus.textContent='返回工作台';dialog.showModal();focusLatestConversation(dialog);});
  dialog.addEventListener('close',()=>{$('.workspace').append($('#bank-assistant'));focus.textContent='专注对话';focus.focus();});
  $('#messages').replaceChildren();
}
installAssistantDesign();
act(async()=>{await api('chat/reset',{});await refresh();}).catch(e=>{$('#connection-error').textContent='初始化失败：'+e.message+'。请启动本地服务后刷新。';$('#connection-error').classList.remove('hidden');});

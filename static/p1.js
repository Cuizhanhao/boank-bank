'use strict';
async function openAccountDetails(){
  if(moneyHidden)return toast('请先关闭隐私模式再查询账户资料。');
  let dialog=$('#account-details-dialog');if(dialog?.open)return;
  if(!dialog){dialog=document.createElement('dialog');dialog.id='account-details-dialog';dialog.setAttribute('aria-label','账户资料支付密码验证');document.body.append(dialog);}
  dialog.innerHTML='<h2>查询账户资料</h2><p>请输入6位模拟支付密码。初始为000000；请勿输入真实银行密码。</p><form><label>支付密码<input name="password" type="password" inputmode="numeric" minlength="6" maxlength="6" pattern="[0-9]{6}" autocomplete="off" required></label><p role="alert" class="account-details-error"></p><button type="submit" class="primary">验证并查询</button></form><section class="account-details-result"></section><button type="button" class="secondary" id="account-details-close">返回对话</button>';
  const form=dialog.querySelector('form');
  form.onsubmit=async e=>{e.preventDefault();if(busy)return toast('正在处理，请稍候。');const password=form.elements.password.value;form.elements.password.value='';dialog.querySelector('.account-details-error').textContent='';
    await act(async()=>{try{const result=await api('account/details',{password});if(!dialog.open||moneyHidden)return;form.hidden=true;dialog.querySelector('.account-details-result').textContent=result.message;}catch(error){if(dialog.open)dialog.querySelector('.account-details-error').textContent=error.message;}});
  };
  $('#account-details-close').onclick=()=>{dialog.close();openAssistant();$('#chat-input').focus();};
  dialog.addEventListener('close',()=>dialog.replaceChildren(),{once:true});dialog.showModal();form.elements.password.focus();
}
function statementDates(preset,today){
  if(preset==='today')return {start:today,end:today};
  if(preset==='month')return {start:today.slice(0,8)+'01',end:today};
  if(preset==='last-month'){
    const [y,m]=today.split('-').map(Number);const end=new Date(Date.UTC(y,m-1,0)).toISOString().slice(0,10);
    return {start:end.slice(0,8)+'01',end};
  }
  return {start:'',end:''};
}
function showStatementOptions(){
  openAssistant();document.querySelectorAll('.statement-options').forEach(n=>n.remove());
  message('需要打印哪类流水、哪个日期范围？选好后再前往打印页面确认。');
  const form=document.createElement('form');form.className='statement-options';form.setAttribute('aria-label','选择打印流水信息');
  form.innerHTML='<fieldset><legend>流水类型</legend><label><input type="radio" name="direction" value="all" required>全部</label><label><input type="radio" name="direction" value="income" required>收入</label><label><input type="radio" name="direction" value="expense" required>支出</label></fieldset><p class="muted">收入指入账，支出指出账，包含转账和理财扣款。</p><fieldset><legend>日期范围</legend><label><input type="radio" name="range" value="today" required>今天</label><label><input type="radio" name="range" value="month" required>本月</label><label><input type="radio" name="range" value="last-month" required>上月</label><label><input type="radio" name="range" value="custom" required>自定义</label></fieldset><div class="statement-custom hidden"><label>开始日期<input type="date" name="start" required></label><label>结束日期<input type="date" name="end" required></label></div><p role="alert"></p><button class="primary" type="submit">下一步，核对打印信息</button><button class="secondary" type="button">取消</button>';
  const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
    form.elements.start.disabled=true;form.elements.end.disabled=true;
    form.onchange=e=>{if(e.target.name!=='range')return;const custom=e.target.value==='custom';form.querySelector('.statement-custom').classList.toggle('hidden',!custom);const dates=statementDates(e.target.value,today);form.elements.start.value=dates.start;form.elements.end.value=dates.end;form.elements.start.disabled=!custom;form.elements.end.disabled=!custom;};
  form.querySelector('[type=button]').onclick=()=>{form.remove();$('#chat-input').focus();};
  form.onsubmit=e=>{e.preventDefault();if(busy)return;const start=form.elements.start.value,end=form.elements.end.value,direction=form.elements.direction.value;
    const days=(Date.parse(end)-Date.parse(start))/86400000;
    if(!start||!end||!Number.isFinite(days)||days<0||days>365){form.querySelector('[role=alert]').textContent='请选择有效日期，起止顺序正确且不超过366天。';return;}
    if(!['all','income','expense'].includes(direction))return;
    openStatement({start,end,direction});
  };
  $('#messages').lastElementChild.append(form);form.scrollIntoView({block:'nearest'});
}
function openStatement(selection=null){
  if(moneyHidden)return toast('请先关闭隐私模式再预览流水。');
  if(!selection)return showStatementOptions();
  let dialog=$('#statement-dialog');if(dialog?.open)return;
  if(!dialog){dialog=document.createElement('dialog');dialog.id='statement-dialog';dialog.setAttribute('aria-label','打印模拟流水');document.body.append(dialog);}
  dialog.innerHTML='<h2>模拟账户流水</h2><p>仅供功能演示，不是银行交易证明。</p><form class="statement-controls"><label>开始日期<input name="start" type="date" required></label><label>结束日期<input name="end" type="date" required></label><button class="secondary" type="submit">查询并预览</button></form><p class="statement-error" role="alert"></p><section id="statement-preview"></section><div class="statement-controls"><button type="button" class="primary" id="statement-print" disabled>打印 / 另存为 PDF</button><button type="button" class="secondary" id="statement-close">返回对话</button></div>';
    const form=dialog.querySelector('form'),print=$('#statement-print');
    const directionLabel=document.createElement('label');
    directionLabel.innerHTML='流水类型<select name="direction"><option value="all">全部</option><option value="income">收入</option><option value="expense">支出</option></select>';
    form.prepend(directionLabel);form.elements.direction.value=selection.direction;
  const gate=document.createElement('section');gate.className='statement-auth';
  gate.innerHTML='<p><b>红色操作 · 强验证</b></p><p>打印或另存流水需明确确认和模拟验证码，不发送真实短信。</p><button type="button" class="secondary" id="statement-challenge">获取演示验证码</button><p id="statement-code-hint" role="status"></p><label>模拟验证码<input name="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="off" required></label><label><input name="confirmed" type="checkbox" required> 我确认导出所选日期的模拟流水</label>';
    gate.querySelector('input[name=confirmed]').parentElement.lastChild.textContent=' 我确认导出所选类型及日期范围的模拟流水';
    form.querySelector('button[type=submit]').before(gate);form.querySelector('button[type=submit]').textContent='确认并验证流水';
  const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
    form.elements.start.value=selection.start;form.elements.end.value=selection.end;
    form.oninput=e=>{print.disabled=true;$('#statement-preview').replaceChildren();if(['start','end','direction'].includes(e.target.name)){form.elements.code.value='';form.elements.confirmed.checked=false;$('#statement-code-hint').textContent='筛选条件已变更，请重新获取验证码。';}};
    $('#statement-challenge').onclick=async()=>{if(busy)return;const start=form.elements.start.value,end=form.elements.end.value,direction=form.elements.direction.value;print.disabled=true;$('#statement-preview').replaceChildren();form.elements.code.value='';await act(async()=>{try{const r=await api('statement/challenge',{start,end,direction});if(dialog.open&&form.elements.start.value===start&&form.elements.end.value===end&&form.elements.direction.value===direction)$('#statement-code-hint').textContent='演示码：'+r.demo_code+'（2分钟有效，请手动输入）';}catch(error){if(dialog.open)dialog.querySelector('.statement-error').textContent=error.message;}});};
    form.onsubmit=async e=>{e.preventDefault();if(busy)return toast('正在处理，请稍候。');const start=form.elements.start.value,end=form.elements.end.value,direction=form.elements.direction.value;
    print.disabled=true;dialog.querySelector('.statement-error').textContent='';
    const code=form.elements.code.value,confirmed=form.elements.confirmed.checked;form.elements.code.value='';
      await act(async()=>{try{const r=await api('statement',{start,end,direction,code,confirmed});if(!dialog.open||moneyHidden||form.elements.start.value!==start||form.elements.end.value!==end||form.elements.direction.value!==direction)return;
      $('#statement-preview').innerHTML=`<p>${esc(r.start)} 至 ${esc(r.end)} · 共 ${r.transactions.length} 笔</p><p class="muted">${esc(r.note)}</p><table><thead><tr><th>时间</th><th>交易对象</th><th>类型</th><th>金额（元）</th><th>备注</th><th>流水号</th></tr></thead><tbody>${r.transactions.map(t=>`<tr><td>${esc(t.at.slice(0,19).replace('T',' '))}</td><td>${esc(t.name)}</td><td>${esc(t.category)}</td><td>${t.amount>0?'+':'−'}${(Math.abs(t.amount)/100).toFixed(2)}</td><td>${esc(t.memo||'')}</td><td>${esc(t.id)}</td></tr>`).join('')}</tbody></table>${r.transactions.length?'':'<p>该日期范围暂无已记账流水。</p>'}<p>生成时间：${esc(r.generated.slice(0,19).replace('T',' '))}（北京时间）</p>`;print.disabled=false;
        const heading=document.createElement('p');heading.textContent='流水类型：'+({all:'全部',income:'收入',expense:'支出'}[r.direction]||'全部');$('#statement-preview').prepend(heading);
      }catch(error){if(dialog.open)dialog.querySelector('.statement-error').textContent=error.message;}});
  };
  print.onclick=()=>{if(!print.disabled&&!moneyHidden){window.print();print.disabled=true;$('#statement-code-hint').textContent='再次导出请重新获取验证码并验证。';}};
  $('#statement-close').onclick=()=>{dialog.close();openAssistant();$('#chat-input').focus();};
  dialog.addEventListener('close',()=>{dialog.replaceChildren();},{once:true});dialog.showModal();
}
document.addEventListener('DOMContentLoaded',()=>{
  const actions=document.querySelector('#overview-view .actions');
  for(const [label,icon,action] of [['卡号查询','▣',openAccountDetails],['开户行查询','⌂',openAccountDetails],['修改支付密码','⚿',()=>chat('修改支付密码',{preserveDraft:true})],['打印流水','▤',openStatement]]){
    const button=document.createElement('button');button.type='button';button.innerHTML=`<span class="action-icon">${icon}</span><b>${label}</b>`;button.onclick=()=>{if(busy)return toast('正在处理，请稍候。');action();};actions.append(button);
  }
  $('#privacy-toggle').addEventListener('click',()=>{if(moneyHidden){$('#statement-dialog')?.close();$('#account-details-dialog')?.close();}});
});
const toolNames={holdings_query:'查询持仓',transaction_status:'查询转账结果',task_status:'查询办理进度',recipients_query:'查询收款人',assessment_status:'查询风险测评',balance:'查询余额',bills:'分析账单',products:'对比理财',cards:'查询卡片',transfer:'转账',schedule_transfer:'预约转账',invest:'申购',redeem:'赎回',subscription_list:'查询订阅',subscription_cancel:'取消订阅',card_apply:'申请银行卡',card_loss:'挂失卡片',card_unlock:'解除挂失',card_limit:'调整限额',aa_request:'创建AA应收单',calculate:'受限公式计算'};
let historyRestored=false;
toolNames.payment_password='修改模拟支付密码';
toolNames.account_details_entry='查询卡号与开户行';toolNames.statement_entry='选择打印流水信息';
function taskName(node){const a=node.args || {},person=state?.contacts.find(c=>c.id===a.target),product=state?.products.find(p=>p.id===a.target);return [toolNames[node.tool] || '业务步骤',person?.name || product?.name || '',a.amount?yuan(a.amount):''].filter(Boolean).join(' · ');}
function renderP1Tasks(){
  const workflows=[...(state.workflows || [])].sort((a,b)=>Number(['waiting','failed','paused'].includes(b.status))-Number(['waiting','failed','paused'].includes(a.status)));
  $('#workflow-list').innerHTML=workflows.map(w=>`<article class="task-card timeline-card"><div class="product-top"><b>${esc(w.nodes.map(n=>toolNames[n.tool] || n.tool).join(' → '))}</b><span class="badge">${esc(statusNames[w.status] || w.status)}</span></div><p class="muted">${w.nodes.filter(n=>n.status==='done').length}/${w.nodes.length} 个步骤完成；已记账操作不自动撤销。</p><ol class="workflow-timeline">${w.nodes.map((n,i)=>`<li class="node-${esc(n.status)}"><span class="step-number">${n.status==='done'?'✓':i+1}</span><div><b>${esc(taskName(n))}</b><small>${esc(statusNames[n.status] || n.status)} · ${n.depends_on.length?'依赖步骤 '+n.depends_on.map(d=>w.nodes.findIndex(x=>x.id===d)+1).join('、'):'起点，无前置依赖'}</small>${n.result?.error?`<p class="error">${esc(n.result.error)}；后续步骤尚未执行。</p>`:''}</div></li>`).join('')}</ol>${['running','waiting','paused','failed'].includes(w.status)?`<div class="plan-buttons">${['running','waiting'].includes(w.status)?`<button class="secondary" data-workflow-action="pause" data-id="${esc(w.id)}">暂停办理</button>`:''}<button class="secondary" data-workflow-action="resume" data-id="${esc(w.id)}">继续办理</button><button class="secondary" data-workflow-action="cancel" data-id="${esc(w.id)}">取消办理</button></div>`:''}<details><summary>查看技术记录</summary><pre>${esc(JSON.stringify({id:w.id,source:w.source,nodes:w.nodes.map(n=>({id:n.id,tool:n.tool,depends_on:n.depends_on,status:n.status}))},null,2))}</pre></details></article>`).join('') || '<p class="muted">暂无办理记录，可以从多步骤示例开始。</p>';
  $('#workflow-list').querySelectorAll('.task-card').forEach((card,index)=>{
    const workflow=workflows[index];if(!workflow||workflow.status==='handoff'||!workflow.nodes.some(n=>n.plan_id))return;
    const button=document.createElement('button');button.className='secondary';button.textContent='查看回退范围';
    button.onclick=()=>{if(!busy)act(()=>showWorkflowRollback(workflow.id));};card.append(button);
  });
  const count=workflows.filter(w=>['waiting','failed','paused'].includes(w.status)).length+(state.tickets || []).filter(t=>t.status==='reviewed').length;
  $('#attention-count').textContent=count?`${count} 项需要处理`:'暂无待处理事项';
  $('#support-list').innerHTML=(state.tickets || []).map(t=>`<article class="task-card"><b>${t.status==='open'?'等待本机操作员':t.status==='reviewed'?'已回复，等待你确认':'处理完成'}</b><p>${esc(t.note)}</p><small>${esc(t.id)} · ${esc(t.updated.slice(0,19).replace('T',' '))}</small>${t.status==='reviewed'?`<button class="secondary" data-ticket-resume="${esc(t.id)}">确认意见，恢复未完成步骤</button>`:''}</article>`).join('') || '<p class="muted">暂无工单。此处是本机人工处理演示，不是银行客服。</p>';
}
const originalServices=renderServices;
renderServices=function(){originalServices();if($('#support-list'))renderP1Tasks();};

function renderInsights(r){
  const c=r.comparison;if(!c)return;
  $('#bill-insights').innerHTML=`<h2>账单解释与依据</h2><p>${c.has_records?`与 ${esc(c.start)} 至 ${esc(c.end)} 的已记录消费相比，差额 ${yuan(c.change)}${c.percent!==null?'（'+c.percent+'%）':''}。`:'前一等长期间无消费记录，无法可靠计算增减比例。'}</p><p class="muted">${esc(c.note)}</p>${r.insights.map(i=>`<details class="insight"><summary>${esc(i.category)} · ${yuan(i.amount)} · 占本期 ${i.share}%${i.change!==null?' · 较前期差额 '+yuan(i.change):''}</summary><p>本期依据（${i.evidence.length} 笔）：</p>${i.evidence.map(t=>transactionHTML(t)).join('')}<p>前期依据（${i.previous_evidence.length} 笔）：</p>${i.previous_evidence.map(t=>transactionHTML(t)).join('') || '<p>该期间无此类别记录，不能据此证明真实支出为零。</p>'}</details>`).join('')}<h3>待核对的大额消费</h3>${r.anomaly_details.map(a=>`<details class="insight"><summary>${esc(a.transaction.name)} · ${yuan(-a.transaction.amount)}</summary><p>${esc(a.reason)}</p><p>流水编号 ${esc(a.transaction.id)} · ${esc(a.transaction.at)}</p></details>`).join('') || '<p>本期没有触发该规则的消费；不代表不存在其他异常。</p>'}`;
}
const originalReport=renderReport;
renderReport=function(r){originalReport(r);renderInsights(r);};

function guidance(text){
  if(/余额不足|持仓不足/.test(text))return ['资金或持仓不足','核实余额与持仓，调整金额后重新授权。'];
  if(/过期|失效/.test(text))return ['授权或会话已过期','先核实状态；如未执行，重新生成计划和验证码。'];
  if(/锁定/.test(text))return ['账户安全锁定','可继续查询并提交本机工单；工单回复不会自动解锁。'];
  if(/模型/.test(text))return ['模型不可用','没有成功创建计划时，可显式使用“规则：”前缀重新描述需求。'];
  if(/结果尚不确定|服务异常/.test(text))return ['结果待核实','不要重新提交资金操作。先检查最新流水、待确认计划及预约状态。'];
  return ['需要处理','查看具体原因并核实最新状态；系统不会自动重试资金操作。'];
}
function showRecovery(text){const [title,hint]=guidance(text);$('#recovery-title').textContent=title;$('#recovery-text').textContent=text+' '+hint;$('#recovery-panel').classList.remove('hidden');}
const originalHandleResult=handleResult;
function renderAssistanceActions(result){
  renderTransactionChoices(result);
  if(result.dialogue==='clarify'&&Array.isArray(result.clarification_options)){
    const host=$('#messages').lastElementChild,group=document.createElement('div');
    group.className='plan-buttons clarification-options';group.setAttribute('aria-label','补充信息选项');
    for(const label of result.clarification_options.slice(0,4)){
      if(typeof label!=='string'||label.length>30)continue;
      const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=label;
      button.onclick=()=>{if(busy)return;if(group.dataset.used)return;group.dataset.used='true';for(const b of group.children)b.disabled=true;chat(label,{preserveDraft:true});};group.append(button);
    }
    if(host&&group.childElementCount)host.append(group);
  }
  const allowed=new Set(['查看办理进度','人工接管','打印流水','查询银行卡限额','我要转账','我要理财','重新风险测评','查看理财产品','查询订阅','目标理财规划']);
  const actions=[...new Set((Array.isArray(result.suggested_actions)?result.suggested_actions:[]).filter(x=>allowed.has(x)))].slice(0,4);
  if(!actions.length)return;
  const host=$('#messages').lastElementChild;if(!host)return;
  const group=document.createElement('div');group.className='plan-buttons';group.setAttribute('aria-label','下一步可选操作');
  for(const label of actions){const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=label;button.onclick=()=>{if(busy)return toast('正在处理，请稍候。');chat(label,{preserveDraft:true});};group.append(button);}
  host.append(group);
}
function renderTransactionChoices(result){
  const records=Array.isArray(result.transaction_choices)?result.transaction_choices:[];
  const host=$('#messages').lastElementChild;if(!host||records.length<2)return;
  const group=document.createElement('div');group.className='plan-buttons';group.setAttribute('aria-label','选择要核对的转账记录');
  for(const record of records.slice(0,20)){
    if(typeof record.id!=='string'||! /^[A-Za-z0-9_-]{1,80}$/.test(record.id)||typeof record.label!=='string')continue;
    const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=record.label;
    button.onclick=()=>{if(busy)return toast('正在查询，请稍候。');chat('查看转账记录 '+record.id,{preserveDraft:true});};group.append(button);
  }
  host.append(group);
}
function shouldShowRecovery(result){
  if(result.merchant_check)return false;
  const done=result.plan?.status==='executed'&&result.plan.result?.merchant_control;
  if(done&&(!result.execution_trace||result.execution_trace.status==='completed'))return false;
  return result.response_style!=='model-concise'&&!['assessment_status','goal_plan','health_check','wealth_advice'].includes(result.query_topic)&&/不足|过期|失败|安全锁定|已阻止|有歧义|需要有效模拟验证码|不正确/.test(result.message||'');
}
handleResult=async function(result){await originalHandleResult(result);renderAssistanceActions(result);if(shouldShowRecovery(result))showRecovery(result.message);};

function updateP1(){
  if(!state)return;
  $('#identity-name').textContent=state.identity?.name || '公共演示账户';
  $('.profile>div:last-child').innerHTML=esc(state.identity?.name || '公共演示账户')+'<small>本地模拟 / '+esc(state.cards?.find(c=>c.id==='card1')?.name || '储蓄账户')+'</small>';
  // Conversations intentionally start blank on each page load; business state is retained.
  $('.version').textContent='COMPETITION MVP / 0.3 LOCAL';
}

function installP1(){
  const toolbar=document.createElement('div');toolbar.className='account-toolbar';toolbar.innerHTML='<span id="identity-name">公共演示账户</span><button id="privacy-toggle" class="secondary" aria-pressed="false">隐藏金额</button><button id="install-app" class="secondary hidden">安装到设备</button>';$('main>header').after(toolbar);
  const recovery=document.createElement('section');recovery.id='recovery-panel';recovery.className='panel padded hidden';recovery.setAttribute('role','status');recovery.innerHTML='<b id="recovery-title"></b><p id="recovery-text"></p><button class="secondary" id="verify-state">核实最新状态</button> <button class="text-button" id="dismiss-recovery">收起提示</button>';$('.workspace').before(recovery);
  $('#verify-state').addEventListener('click',()=>act(async()=>{const result=await api('recovery',lastUncertainRequest||{});await handleResult(result);$('#recovery-text').textContent=result.message;}));
  $('#dismiss-recovery').addEventListener('click',()=>$('#recovery-panel').classList.add('hidden'));
  document.addEventListener('bank-error',e=>showRecovery(e.detail));
  const insight=document.createElement('section');insight.id='bill-insights';insight.className='panel padded';insight.innerHTML='<h2>账单解释与依据</h2><p>查询日期报告后，在这里展开结论对应的流水。</p>';$('#bills-view').append(insight);
  const attention=document.createElement('div');attention.className='notice attention';attention.innerHTML='<b id="attention-count"></b><button class="text-button" id="jump-tasks">查看任务与工单 ↓</button>';$('#services-view').prepend(attention);
  const support=document.createElement('section');support.innerHTML='<div class="section-heading"><h2>本机人工处理</h2></div><div id="support-list"></div>';$('#workflow-list').after(support);
  $('#jump-tasks').addEventListener('click',()=>$('#workflow-list').scrollIntoView({block:'start',behavior:'smooth'}));
  support.addEventListener('click',e=>{const button=e.target.closest('[data-ticket-resume]');if(button)act(async()=>handleResult(await api('support/resume',{id:button.dataset.ticketResume})));});
  const checkpoint=document.createElement('button');checkpoint.className='secondary';checkpoint.textContent='导出审计检查点';checkpoint.addEventListener('click',()=>act(async()=>downloadJSON(await api('audit/checkpoint'),'bank-audit-checkpoint.json')));$('#audit-status').after(checkpoint);
  $('#privacy-toggle').addEventListener('click',()=>{moneyHidden=!moneyHidden;document.body.classList.toggle('privacy-mode',moneyHidden);$('#privacy-toggle').textContent=moneyHidden?'显示金额':'隐藏金额';$('#privacy-toggle').setAttribute('aria-pressed',String(moneyHidden));try{localStorage.setItem('bank-hide-money',String(moneyHidden));}catch{}act(refresh);});
  try{if(localStorage.getItem('bank-hide-money')==='true')$('#privacy-toggle').click();}catch{}
  document.addEventListener('bank-state',updateP1);
  window.addEventListener('offline',()=>showRecovery('网络离线。页面壳可查看，但不会缓存账本或排队执行资金操作。'));
  window.addEventListener('online',()=>toast('连接已恢复，请先核实最新状态。'));
  let installPrompt;
  window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();installPrompt=e;$('#install-app').classList.remove('hidden');});
  $('#install-app').addEventListener('click',async()=>{if(installPrompt){await installPrompt.prompt();installPrompt=null;$('#install-app').classList.add('hidden');}});
  if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>toast('当前浏览器不支持安装式页面，普通网页功能仍可使用。'));
  updateP1();if(state){renderServices();if(selectedReport)renderInsights(selectedReport);}
}
installP1();

function assistantActiveWorkflows(workflows, pendingPlan){
  return (workflows||[]).filter(w=>['running','waiting','paused','failed'].includes(w.status)).slice().sort((a,b)=>{
    const has=w=>(w.nodes||[]).some(n=>pendingPlan&&n.plan_id===pendingPlan.id);
    return Number(has(b))-Number(has(a));
  });
}
function installAssistantTasks(){
  const panel=document.createElement('section');panel.id='assistant-tasks';panel.setAttribute('aria-label','当前办理进度');
  document.querySelector('.assistant-starters').after(panel);
  let selectedId=null;
  function render(){
    panel.replaceChildren();
    const heading=document.createElement('div');heading.className='assistant-task-head';
    const title=document.createElement('b');title.textContent='当前办理进度';heading.append(title);
    const reload=document.createElement('button');reload.type='button';reload.className='text-button';reload.textContent='刷新';
    reload.onclick=()=>{if(busy)return toast('正在处理，请稍候。');act(refresh);};heading.append(reload);panel.append(heading);
    if(!state){const p=document.createElement('p');p.textContent='正在读取任务状态…';panel.append(p);return;}
    const active=assistantActiveWorkflows(state.workflows,state.pending_plan);
    if(!active.length){selectedId=null;delete panel.dataset.workflowId;document.dispatchEvent(new Event('bank-assistance-state'));const empty=document.createElement('p');empty.className='muted';empty.textContent='暂无进行中的任务';panel.append(empty);return;}
    const workflow=active.find(w=>w.id===selectedId)||active[0];selectedId=workflow.id;
    panel.dataset.workflowId=selectedId;document.dispatchEvent(new Event('bank-assistance-state'));
    if(active.length>1){
      const select=document.createElement('select');select.setAttribute('aria-label','选择当前办理进度');
      for(const w of active)select.append(new Option(w.nodes.map(n=>toolNames[n.tool]||n.tool).join(' → '),w.id));
      select.value=selectedId;select.onchange=()=>{selectedId=select.value;render();};panel.append(select);
    }
    const nodes=workflow.nodes||[];const done=nodes.filter(n=>n.status==='done').length;
    const status=document.createElement('p');status.className='assistant-task-status';status.setAttribute('role','status');
    status.textContent=`${statusNames[workflow.status]||workflow.status} · ${done}/${nodes.length} 步完成`;panel.append(status);
    const steps=document.createElement('ol');steps.className='assistant-task-steps';
    const current=nodes.find(n=>n.status!=='done'&&n.status!=='cancelled');
    for(const [index,node]of nodes.entries()){
      const li=document.createElement('li');
      if(node===current)li.setAttribute('aria-current','step');
      li.textContent=`${node.status==='done'?'✓':index+1+'.'} ${taskName(node)} · ${statusNames[node.status]||node.status}`;
      steps.append(li);
    }
    panel.append(steps);
    const actions=document.createElement('div');actions.className='assistant-task-actions';panel.append(actions);
    const matched=state.pending_plan?.status==='pending'&&nodes.some(n=>n.plan_id===state.pending_plan.id);
    function button(label,action){const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=label;
      b.onclick=()=>{if(busy)return toast('正在处理，请稍候。');return act(async()=>{
        await refresh();const latest=assistantActiveWorkflows(state.workflows,state.pending_plan).find(w=>w.id===workflow.id);
        if(!latest)return toast('该任务已结束，已更新任务状态。');await action(latest);
      });};actions.append(b);}
    button(matched?'继续核对':'查看任务详情',async latest=>{
      const plan=state.pending_plan?.status==='pending'&&latest.nodes.some(n=>n.plan_id===state.pending_plan.id)?state.pending_plan:null;
      if(plan)renderPlan(plan);
      openExistingWorkflow(latest,plan);
    });
    if(['running','waiting'].includes(workflow.status))button('暂停办理',async latest=>{
      if(!['running','waiting'].includes(latest.status))return toast('任务状态已变化，请查看最新状态。');
      await handleResult(await api('workflow',{id:latest.id,action:'pause'}));
    });
    button('回退办理',async latest=>showWorkflowRollback(latest.id));
  }
  document.addEventListener('bank-state',render);render();
}
installAssistantTasks();
async function showWorkflowRollback(workflowId){
      const result=await api('workflow/rollback',{id:workflowId});const preview=result.rollback_preview;
      if(!preview)return handleResult(result);
      if($('#review-dialog')?.open)$('#review-dialog').close();
      const dialog=document.createElement('dialog');dialog.id='rollback-dialog';const title=document.createElement('h2');title.textContent='核对回退范围';dialog.append(title);
      const notice=document.createElement('p');notice.textContent=result.message;dialog.append(notice);
      for(const item of preview.items){const line=document.createElement('p');line.textContent=item.text;dialog.append(line);}
      const error=document.createElement('p');error.setAttribute('role','alert');dialog.append(error);
      const confirm=document.createElement('button');confirm.type='button';confirm.className='primary';confirm.textContent='确认回退';
      confirm.onclick=async()=>{if(busy)return;confirm.disabled=true;await act(async()=>{try{const done=await api('workflow/rollback',{id:preview.workflow_id,confirmed:true,token:preview.token});dialog.close();await handleResult(done);}catch(e){error.textContent=e.message;confirm.disabled=false;}});};
      const close=document.createElement('button');close.type='button';close.className='secondary';close.textContent='返回对话';close.onclick=()=>dialog.close();dialog.append(confirm,close);dialog.addEventListener('close',()=>dialog.remove());document.body.append(dialog);dialog.showModal();
}
const renderPlanBeforeRollback=renderPlan;
renderPlan=function(plan){
  renderPlanBeforeRollback(plan);
  if(typeof $!=='function')return;
  const workflow=(state?.workflows||[]).find(w=>w.status!=='handoff'&&w.nodes.some(n=>n.plan_id===plan?.id));
  if(!workflow||!$('#plan-container'))return;
  $('#plan-container').querySelector('[data-rollback-preview]')?.remove();
  const button=document.createElement('button');button.type='button';button.className='secondary';button.dataset.rollbackPreview='true';button.textContent='查看回退范围';
  button.onclick=()=>{if(!busy)act(()=>showWorkflowRollback(workflow.id));};$('#plan-container').append(button);
};

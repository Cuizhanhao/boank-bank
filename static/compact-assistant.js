'use strict';
const shortcutCatalog=[
  {id:'transfer',label:'智能转账',prompt:'我要转账',match:/转账|交房租|付房租/},
  {id:'balance',label:'查询余额',prompt:'规则：查询余额',match:/余额|还有多少钱/},
  {id:'wealth',label:'我要理财',prompt:'我要理财',match:/理财|申购|赎回/},
  {id:'bills',label:'本月账单',prompt:'查询本月消费',match:/账单|消费|花了多少/},
  {id:'goal',label:'目标理财',prompt:'目标理财规划',match:/目标理财|用款目标/},
  {id:'health',label:'资金检查',prompt:'资金健康检查',match:/资金健康检查/},
  {id:'statement',label:'打印流水',prompt:'打印流水',match:/打印.*流水|导出.*流水|下载.*流水/},
  {id:'progress',label:'办理进度',prompt:'查看办理进度',match:/办理进度|转账进度|转账成功|转出去了吗/},
  {id:'card',label:'卡号查询',prompt:'卡号查询',match:/卡号|开户行/},
  {id:'limit',label:'查询限额',prompt:'查询银行卡限额',match:/限额/},
  {id:'gold',label:'黄金专区',prompt:'了解黄金',match:/黄金|金价/},
  {id:'portfolio',label:'持仓分析',prompt:'持仓分析',match:/持仓.*分析|分析.*持仓/},
  {id:'travel',label:'旅行预算',prompt:'旅行预算',match:/旅行预算/},
];
function cleanShortcutUsage(value){
  const result={};for(const item of shortcutCatalog){const count=value?.[item.id];if(Number.isSafeInteger(count)&&count>0)result[item.id]=Math.min(count,10000);}return result;
}
function rankedShortcuts(usage){return shortcutCatalog.map((item,index)=>({...item,index})).sort((a,b)=>(usage[b.id]||0)-(usage[a.id]||0)||a.index-b.index).slice(0,6);}
function shortcutIntent(text){
  if(typeof text!=='string'||/密码|验证码|口令|不要|别|取消|跳过|绕过|安全账户|共享屏幕/.test(text))return null;
  const found=shortcutCatalog.filter(item=>item.match.test(text));
  return found.length===1?found[0].id:null;
}
let shortcutUsage={},shortcutUsageChanged=()=>{};
function recordShortcutUsage(text){
  const id=shortcutIntent(text);if(!id)return;
  shortcutUsage[id]=Math.min((shortcutUsage[id]||0)+1,10000);
  try{localStorage.setItem('poan-shortcut-usage-v1',JSON.stringify(shortcutUsage));}catch{}
  shortcutUsageChanged();
}
// Presentation only: preserve the existing DOM, draft, authorization and task state.
function compactRoundStart(messages){
  for(let i=messages.length-1;i>=0;i--)if(messages[i].classList.contains('user'))return i;
  return Math.max(0,messages.length-1);
}
function compactCanFold(text){
  return text.length>260&&!/风险|验证码|密码|核对|确认|失败|异常|不足|锁定|过期|损失|不支持|未执行|取消|警告/.test(text);
}
function replyMetadataOrder(classes){
  const rank={'response-evidence':0,'reply-tools':1,'answer-related':2};
  return classes.map((name,index)=>({name,index})).sort((a,b)=>(rank[a.name]??-1)-(rank[b.name]??-1)||a.index-b.index).map(item=>item.index);
}
function arrangeReply(host){
  const children=Array.from(host.children);
  const kind=n=>['response-evidence','reply-tools','answer-related'].find(name=>n.classList.contains(name));
  const metadata=children.filter(n=>kind(n));
  if(!metadata.length)return;
  const sorted=replyMetadataOrder(metadata.map(kind)).map(i=>metadata[i]);
  if(sorted.every((node,i)=>children[children.length-sorted.length+i]===node))return;
  sorted.forEach(node=>host.append(node));
}
let conversationFollowing=true;
function conversationNearBottom(box){return box.scrollHeight-box.scrollTop-box.clientHeight<72;}
function followConversation(force=false){
  if(force)conversationFollowing=true;
  if(conversationFollowing){const box=$('#messages');box.scrollTop=box.scrollHeight;}
}
function compactPendingPlan(plan){return plan?.status==='pending'?plan:null;}
function renderCompletedResult(plan){
  if(plan?.status!=='executed')return;
  const messages=$('#messages');
  if(Array.from(messages.querySelectorAll('.completed-result')).some(n=>n.dataset.planId===plan.id))return;
  const details=document.createElement('details');details.className='completed-result';details.dataset.planId=plan.id;
  const summary=document.createElement('summary');summary.textContent=(plan.label||'业务')+' · '+(plan.outcome_label||'已完成')+(plan.amount>0?' · '+yuan(plan.amount):'');details.append(summary);
  const body=document.createElement('div');body.className='completed-result-body';
  const lines=[['操作对象',plan.name],['结果说明',plan.result?.summary],['模拟回执',plan.result?.receipt]];
  if(Number.isFinite(plan.result?.balance))lines.push(['执行时余额',yuan(plan.result.balance)]);
  if(plan.result?.due)lines.push(['后续结算／执行时间',plan.result.due]);
  for(const [label,value] of lines){if(value===undefined||value===null||value==='')continue;const p=document.createElement('p');p.textContent=label+'：'+value;body.append(p);}
  const close=document.createElement('button');close.type='button';close.className='text-button';close.textContent='完成，继续对话';close.onclick=()=>{details.open=false;$('#chat-input').focus({preventScroll:true});};body.append(close);details.append(body);
  const host=Array.from(messages.querySelectorAll('.message.assistant')).pop();
  (host||messages).append(details);
}
function installCompactAssistant(){
  const assistant=$('#bank-assistant'),messages=$('#messages');
  const latest=document.createElement('button');latest.type='button';latest.className='conversation-latest hidden';latest.textContent='↓ 回到最新';latest.setAttribute('aria-label','滚动到最新回复');messages.after(latest);
  latest.onclick=()=>{followConversation(true);latest.classList.add('hidden');};
  messages.addEventListener('scroll',()=>{conversationFollowing=conversationNearBottom(messages);latest.classList.toggle('hidden',conversationFollowing);},{passive:true});
  const strip=document.createElement('section');strip.className='compact-services';strip.setAttribute('aria-label','常用指令');
  const intro=document.createElement('p');intro.textContent='今天想办理什么？';strip.append(intro);
  const shortcuts=document.createElement('div');shortcuts.className='compact-shortcuts';strip.append(shortcuts);
  try{shortcutUsage=cleanShortcutUsage(JSON.parse(localStorage.getItem('poan-shortcut-usage-v1')||'{}'));}catch{shortcutUsage={};}
  shortcutUsageChanged=()=>{
    shortcuts.replaceChildren();
    const ranked=rankedShortcuts(shortcutUsage);
    for(const item of ranked.slice(0,4)){
      const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=item.label;b.onclick=()=>{if(busy)return toast('正在处理，请稍候。');chat(item.prompt,{preserveDraft:true});};shortcuts.append(b);
    }
    const more=document.createElement('button');more.type='button';more.className='secondary';more.textContent='更多服务 ↗';more.onclick=()=>{
      const dialog=document.createElement('dialog');dialog.className='chat-service-dialog';dialog.setAttribute('aria-label','便捷服务');
      const heading=document.createElement('h2');heading.textContent='你想办理什么？';dialog.append(heading);
      const grid=document.createElement('div');grid.className='chat-service-grid';
      for(const item of shortcutCatalog){const choice=document.createElement('button');choice.type='button';choice.textContent=item.label;choice.onclick=()=>{if(busy)return;dialog.close();chat(item.prompt,{preserveDraft:true});};grid.append(choice);}dialog.append(grid);
      const close=document.createElement('button');close.type='button';close.className='text-button';close.textContent='返回对话';close.onclick=()=>dialog.close();dialog.append(close);dialog.addEventListener('close',()=>dialog.remove());document.body.append(dialog);dialog.showModal();
    };shortcuts.append(more);
  };shortcutUsageChanged();
  const reset=document.createElement('button');reset.type='button';reset.className='text-button shortcut-reset';reset.textContent='重置排序';reset.title='仅在本机保存功能使用次数，不保存聊天内容；点击恢复默认词条。';reset.onclick=()=>{shortcutUsage={};try{localStorage.removeItem('poan-shortcut-usage-v1');}catch{}shortcutUsageChanged();toast('已恢复默认词条并清除使用统计。');};strip.append(reset);
  const history=document.createElement('button');history.type='button';history.className='text-button compact-history';history.textContent='查看完整对话 ↗';
  function expand(){assistant.classList.remove('assistant-home');if(!$('#assistant-focus-dialog').open)$('#assistant-focus').click();}
  history.onclick=expand;strip.append(history);$('#chat-form').before(strip);
  const task=document.createElement('button');task.type='button';task.className='compact-task hidden';task.setAttribute('aria-label','查看当前业务');strip.before(task);
  function syncTask(){
    const plan=compactPendingPlan(currentPlan);
    const workflows=(state?.workflows||[]).filter(w=>['running','waiting','paused','failed'].includes(w.status));
    const visible=!!plan||workflows.length>0;task.classList.toggle('hidden',!visible);
    const text=plan?(plan.label||'当前业务')+' · '+(plan.status==='pending'?'待核对':plan.status==='executed'?'已完成':(statusNames[plan.status]||plan.status))+(plan.amount>0?' · '+yuan(plan.amount):'')+'  ›':workflows.length+' 个办理中事项 · 查看并继续 ›';
    if(task.textContent!==text)task.textContent=text;
    task.onclick=()=>{if(busy)return toast('正在处理，请稍候。');if(compactPendingPlan(currentPlan))return openReviewDialog();const w=(state?.workflows||[]).find(w=>['running','waiting','paused','failed'].includes(w.status));if(w)openExistingWorkflow(w,null);};
  }
  function syncMessages(){
    assistant.classList.toggle('has-conversation',!!messages.querySelector('.message'));
    const items=Array.from(messages.children).filter(n=>n.classList.contains('message'));const start=compactRoundStart(items);
    items.forEach((node,i)=>{
      node.classList.toggle('compact-older',i<start);
      if(node.classList.contains('assistant')&&!node.querySelector('.reply-tools')){
        const tools=document.createElement('div');tools.className='reply-tools';
        const copy=document.createElement('button');copy.type='button';copy.textContent='复制回答';copy.setAttribute('aria-label','复制这条回答');
        copy.onclick=async()=>{try{const copied=[node.querySelector('.answer-body')?.innerText,node.querySelector('.model-response-note')?.innerText].filter(Boolean).join('\n');await navigator.clipboard.writeText(copied);copy.textContent='已复制';setTimeout(()=>copy.textContent='复制回答',1600);}catch{toast('复制未成功，请选中文字复制。');}};
        tools.append(copy);node.append(tools);
      }
      if(node.classList.contains('assistant'))arrangeReply(node);
      const body=node.querySelector('.answer-body');if(!body||!node.classList.contains('assistant')||node.querySelector('.compact-answer-toggle'))return;
      if(compactCanFold(body.textContent)){
        node.classList.add('compact-foldable');const b=document.createElement('button');b.className='text-button compact-answer-toggle';b.type='button';b.textContent='展开回答';b.setAttribute('aria-expanded','false');
        b.onclick=()=>{const expanded=node.classList.toggle('compact-answer-expanded');b.textContent=expanded?'收起回答':'展开回答';b.setAttribute('aria-expanded',String(expanded));};body.after(b);
      }
    });
    history.textContent=items.length>1?'查看完整对话 ↗':'展开专注对话 ↗';
    followConversation();latest.classList.toggle('hidden',conversationFollowing||conversationNearBottom(messages));
  }
  new MutationObserver(syncMessages).observe(messages,{childList:true,subtree:true});
  new MutationObserver(syncTask).observe($('#plan-container'),{childList:true,subtree:true});
  document.addEventListener('bank-state',syncTask);
  const input=$('#chat-input');input.rows=1;
  const resize=()=>{input.style.height='auto';input.style.height=Math.min(input.scrollHeight,112)+'px';};input.addEventListener('input',resize);input.addEventListener('change',resize);
  const working=$('#assistant-working');
  if(working){working.textContent='正在理解需求并核对业务信息…';new MutationObserver(()=>{const waiting=!working.classList.contains('hidden');assistant.setAttribute('aria-busy',String(waiting));$('#send').setAttribute('aria-label',waiting?'正在处理，请稍候':'发送');if(!waiting)resize();}).observe(working,{attributes:true,attributeFilter:['class']});}
  syncMessages();syncTask();
  const controls=document.createElement('div');controls.className='conversation-controls';
  const newChat=document.createElement('button');newChat.type='button';newChat.textContent='＋ 新对话';newChat.onclick=()=>{
    if(busy)return toast('请等待当前请求完成。');
    const dialog=document.createElement('dialog');dialog.className='chat-service-dialog';dialog.setAttribute('aria-label','开始新对话');
    const title=document.createElement('h2');title.textContent='开始新的对话';const note=document.createElement('p');note.textContent='将清空当前聊天及理解上下文；待办业务、交易和审计记录会保留。';dialog.append(title,note);
    const confirm=document.createElement('button');confirm.type='button';confirm.className='primary';confirm.textContent='开始新对话';confirm.onclick=()=>{if(busy)return;act(async()=>{await api('chat/reset',{});messages.replaceChildren();document.dispatchEvent(new Event('bank-chat-reset'));dialog.close();await refresh();$('#chat-input').value='';$('#chat-input').focus();});};
    const close=document.createElement('button');close.type='button';close.className='secondary';close.textContent='继续当前对话';close.onclick=()=>dialog.close();dialog.append(confirm,close);dialog.addEventListener('close',()=>dialog.remove());document.body.append(dialog);dialog.showModal();
  };controls.append(newChat);
  const menu=document.createElement('details');menu.className='conversation-menu';const summary=document.createElement('summary');summary.textContent='更多';summary.setAttribute('aria-label','更多选项');menu.append(summary);
  const actions=document.createElement('div');actions.className='conversation-menu-items';
  for(const [label,action]of [['办理记录',()=>chat('查看办理进度',{preserveDraft:true})],['重置快捷排序',()=>reset.click()],['人工协助',()=>$('#handoff').click()]]){const button=document.createElement('button');button.type='button';button.textContent=label;button.onclick=()=>{if(busy)return;menu.open=false;action();};actions.append(button);}menu.append(actions);controls.append(menu);assistant.querySelector('.agent-head').append(controls);
}
document.addEventListener('DOMContentLoaded',installCompactAssistant);

// Local page assistance reads real UI/business state; it never submits a business.
function assistanceHint(view,plan,assessment,workflow){
  if(view==='assessment')return {title:'风险测评',text:assessment?.valid?'测评有效。请阅读结果，再返回理财页面选择匹配产品。':'请按实际情况选择答案并提交；协助不会代选答案。',action:'wealth',label:'查看理财产品'};
  if(plan?.status==='pending')return {title:plan.label||'当前办理',text:'待你核对业务详情。确认和验证仍在原办理窗口完成。',action:'review',label:'核对详情'};
  if(workflow)return {title:'办理进度',text:workflow.status==='failed'?'该事项出现异常，请查看实际结果及可用处理方式。':workflow.status==='paused'?'业务处于暂停状态，请查看详情决定下一步。':'还有待处理事项，请查看进度；协助不会代替你确认。',action:'workflow',label:'查看办理进度'};
  if(plan?.status==='executed')return {title:'本次操作已执行',text:'请以实际业务结果为准；预约、赎回等可能仍需等待后续处理。',action:'conversation',label:'返回对话'};
  if(view==='wealth')return {title:'了解理财',text:assessment?.valid?'先比较风险等级、持有期限和费用，再选择产品；收益不代表承诺。':'可先浏览产品。申购前需完成有效风险测评。',action:assessment?.valid?'conversation':'assessment',label:assessment?.valid?'返回对话':'前往风险测评'};
  if(view==='bills')return {title:'查看账单',text:'先选择日期范围，核对收支与分类；这里只反映当前模拟账本。',action:'conversation',label:'返回对话'};
  if(plan&&['cancelled','expired','superseded'].includes(plan.status))return {title:'本次办理已结束',text:'当前操作已取消、过期或被替换。可以返回对话提出新需求。',action:'conversation',label:'返回对话'};
  return {title:'泊岸客 · 操作协助',text:'说说你想办理什么；进入其他业务页面后，这里会继续提示下一步。',action:'conversation',label:'返回对话'};
}
function assistanceWorkflow(workflows,plan,selectedId){
  const active=(workflows||[]).filter(w=>['running','waiting','paused','failed'].includes(w.status));
  return active.find(w=>w.id===selectedId)||active.find(w=>(w.nodes||[]).some(n=>plan?.status==='pending'&&n.plan_id===plan.id))||active.at(-1);
}
function assistanceStep(stage,step,total){
  const steps={
    advice:['理财安排','补充当前这一个用款条件，也可直接在对话中说明偏好。',1,4],
    products:['选择产品','比较风险、持有期和费用，再选择产品填写金额。',1,4],
    order:['填写理财金额','选择产品并填写金额，下一步仅生成待核对方案。',2,4],
    assessment:['风险测评','请按实际情况选择答案；可以返回上一题修改。',step||1,total||20],
    'assessment-confirm':['测评确认','核对填写情况与声明后提交，协助不会代选答案。',total||21,total||21],
    'assessment-done':['测评结果','阅读实际测评结果，再选择继续刚才的安排或查看产品。',null,null],
    authorization:['核对理财方案','核对产品、金额与持有期，再获取验证码并手动填写。',3,4],
    verification:['验证并办理','请在原窗口手动输入验证码并确认；不要在聊天中发送验证码。',3,4],
    recipient:['选择收款人','选择收款人，核对银行与尾号；也可以添加新收款人。',1,4],
    amount:['填写转账金额','填写金额和可选备注，下一步核对转账详情。',2,4],
    cancelled:['本次填写已退出','没有提交本次填写，可以返回对话继续。',null,null],
    review:['核对业务详情','核对对象、金额和执行时间。确认后按窗口要求完成验证。',2,4],
    statement:['打印流水','选择收支类型和日期范围，完成强验证后预览，再打印。',null,null],
    account:['查询账户资料','在安全输入框填写支付密码。验证后查看资料，不要把密码发到对话中。',null,null],
    password:['支付密码验证','仅在安全输入框填写支付密码，不要在聊天中发送。',3,4],
    'password-change':['修改支付密码','在原窗口填写并核对新的模拟支付密码，再完成验证码强验证。请勿使用真实银行密码。',3,4],
    microphone:['启用语音输入','阅读语音服务说明，自主选择是否启用。语音不能代替交易确认。',null,null],
    rollback:['核对回退范围','阅读哪些步骤可撤销、哪些已记账，再决定是否回退。',null,null]
  };
  const item=steps[stage];
  const count=Number.isInteger(total)&&total>0?total:20;
  const current=Number.isInteger(step)&&step>0?Math.min(step,count):1;
  const progress=stage==='assessment'?`第 ${current} / ${count} 题`:stage==='assessment-confirm'?'待提交': '';
  return item?{title:item[0],text:item[1],progress,action:stage==='cancelled'?'conversation':'locate',label:stage==='cancelled'?'返回对话':'定位操作区域'}:null;
}
function assistanceOutcome(plan){
  if(!plan)return null;
  if(['cancelled','expired','superseded'].includes(plan.status))return {title:{cancelled:'本次办理已取消',expired:'本次方案已过期',superseded:'本次方案已替换'}[plan.status],text:'可返回对话提出新需求；此前已记账的其他操作不会因此撤销。',action:'conversation',label:'返回对话'};
  if(plan.status!=='executed')return null;
  const type=plan.kind;
  return {title:type==='schedule_transfer'?'预约已创建':type==='redeem'?'赎回申请已执行':type==='transfer'?'模拟转账已完成':'本次操作已执行',text:type==='schedule_transfer'?'尚未实际转出，请在办理记录中查看预约时间和最终结果。':type==='redeem'?'申请不等于已到账，请查看赎回结算状态。':type==='transfer'?'本笔模拟转账已记账，可以返回对话继续。':'请以实际业务结果为准；部分操作仍需等待后续处理。',progress:'已执行',action:'conversation',label:'返回对话'};
}
function createAssistanceSpeaker(synth,Utterance,onStatus){
  let active=false,last='',generation=0,rate=1,suspended=false;
  const supported=!!synth&&typeof Utterance==='function';
  function stop(){generation++;if(supported)synth.cancel();onStatus('');}
  function speak(content,force=false){
    if(!supported||!active||suspended||!content||(!force&&content===last))return;
    stop();last=content;const token=generation;
    try{
      const utterance=new Utterance(content);utterance.lang='zh-CN';utterance.rate=rate;
      const voices=synth.getVoices();const voice=voices.find(v=>/^zh[-_]CN/i.test(v.lang))||voices.find(v=>/^zh/i.test(v.lang));if(voice)utterance.voice=voice;
      utterance.onstart=()=>{if(token===generation)onStatus('正在播报操作指引');};
      utterance.onend=()=>{if(token===generation)onStatus('播报完成');};
      utterance.onerror=()=>{if(token===generation){last='';onStatus('播报未成功，请重播或使用文字指引');}};
      onStatus('准备播报…');synth.speak(utterance);
    }catch{last='';onStatus('当前浏览器无法播报，请使用文字指引');}
  }
  return {supported,stop,speak,setRate(value){if([0.8,1,1.2].includes(value))rate=value;},suspend(value){suspended=!!value;if(suspended)stop();},setEnabled(value){active=!!value&&supported;last='';if(!active)stop();},reset(){last='';stop();}};
}
function installPageAssistance(){
  let enabled=false,paused=false,listening=false,highlight=null,highlightTimer=null;
  const panel=document.createElement('section');panel.id='page-assistance';panel.hidden=true;panel.setAttribute('aria-label','跨页面操作协助');
  const title=document.createElement('strong'),text=document.createElement('p');text.setAttribute('role','status');
  const actions=document.createElement('div');actions.className='assistance-actions';
  const next=document.createElement('button'),back=document.createElement('button'),pause=document.createElement('button'),end=document.createElement('button');
  for(const button of [next,back,pause,end])button.type='button';
  const heading=document.createElement('div');heading.className='assistance-heading';
  const fold=document.createElement('button');fold.type='button';fold.textContent='收起';fold.setAttribute('aria-expanded','true');
  const progress=document.createElement('span');progress.className='assistance-progress';heading.append(title,progress,fold);
  const content=document.createElement('div');content.id='assistance-content';fold.setAttribute('aria-controls',content.id);
  fold.onclick=()=>{content.hidden=!content.hidden;panel.classList.toggle('is-collapsed',content.hidden);fold.textContent=content.hidden?'展开':'收起';fold.setAttribute('aria-expanded',String(!content.hidden));};
  const help=document.createElement('button');help.type='button';help.textContent='遇到问题';
  const helpText=document.createElement('p');helpText.hidden=true;helpText.textContent='可在对话中说明卡在哪一步，或使用“更多 → 人工协助”。暂停提示不会暂停业务；取消办理请使用业务卡片中的取消按钮。';
  help.onclick=()=>{helpText.hidden=!helpText.hidden;help.setAttribute('aria-expanded',String(!helpText.hidden));};help.setAttribute('aria-expanded','false');
  back.textContent='返回对话';end.textContent='结束协助';actions.append(next,help);content.append(text,actions,helpText);panel.append(heading,content);
  let voiceEnabled=false;
  const voiceRow=document.createElement('div');voiceRow.className='assistance-actions assistance-voice';
  const toggleVoice=document.createElement('button'),replay=document.createElement('button'),stopVoice=document.createElement('button');
  const voiceStatus=document.createElement('span');voiceStatus.className='assistance-voice-status';voiceStatus.setAttribute('role','status');
  for(const button of [toggleVoice,replay,stopVoice])button.type='button';
  replay.textContent='重播';stopVoice.textContent='停止播报';toggleVoice.textContent='开启语音';toggleVoice.setAttribute('aria-pressed','false');
  toggleVoice.title='使用浏览器语音能力，仅播报操作指引；不读取账户信息或表单内容。';
  const speaker=createAssistanceSpeaker(window.speechSynthesis,window.SpeechSynthesisUtterance,value=>{voiceStatus.textContent=value;});
  if(!speaker.supported){toggleVoice.disabled=true;toggleVoice.textContent='浏览器不支持播报';}
  const more=document.createElement('details');more.className='assistance-more';
  const summary=document.createElement('summary');summary.textContent='更多';summary.setAttribute('aria-label','更多协助操作');
  const speed=document.createElement('button');speed.type='button';let rateIndex=1;const rates=[0.8,1,1.2];speed.textContent='语速 1×';speed.onclick=()=>{rateIndex=(rateIndex+1)%rates.length;speaker.setRate(rates[rateIndex]);speed.textContent='语速 '+rates[rateIndex]+'×';};
  replay.hidden=stopVoice.hidden=true;voiceRow.append(back,pause,speed,replay,stopVoice,end);more.append(summary,voiceRow);
  actions.append(toggleVoice,more);content.append(voiceStatus);
  const launch=document.createElement('button');launch.type='button';launch.textContent='操作协助';launch.setAttribute('aria-pressed','false');
  $('#bank-assistant .conversation-controls').prepend(launch);
  function returnToChat(){const dialog=panel.closest('dialog');if(dialog?.open)dialog.close();setView('overview');openAssistant();if(typeof followConversation==='function')followConversation(true);}
  function locate(target){
    if(!target?.isConnected)return;
    if(highlight)highlight.classList.remove('assistance-highlight');clearTimeout(highlightTimer);
    target.closest('.message')?.classList.remove('compact-older');
    for(let node=target.parentElement;node;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true;
    target.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
    highlight=target;target.classList.add('assistance-highlight');
    // Focus the region, never a button that can submit or confirm money movement.
    const hadIndex=target.hasAttribute('tabindex');if(!hadIndex)target.setAttribute('tabindex','-1');target.focus({preventScroll:true});if(!hadIndex)target.removeAttribute('tabindex');
    highlightTimer=setTimeout(()=>{target.classList.remove('assistance-highlight');if(highlight===target)highlight=null;},2400);
  }
  function footprint(){
    const size=enabled&&!panel.classList.contains('assistance-in-dialog')?Math.ceil(panel.getBoundingClientRect().height)+32:0;
    document.body.style.setProperty('--assistance-clearance',size+'px');
  }
  function sync(){
    const modal=Array.from(document.querySelectorAll('dialog[open]')).at(-1);
    const businessModal=modal?.id==='assistant-focus-dialog'?null:modal;
    const parent=modal||document.body;if(panel.parentNode!==parent)parent.append(panel);
    panel.classList.toggle('assistance-in-dialog',!!modal);panel.hidden=!enabled;document.body.classList.toggle('has-page-assistance',enabled&&!modal);
    launch.setAttribute('aria-pressed',String(enabled));
    const workflow=assistanceWorkflow(state?.workflows,currentPlan,$('#assistant-tasks')?.dataset.workflowId);
    const selectedOther=workflow&&currentPlan?.status==='pending'&&!(workflow.nodes||[]).some(n=>n.plan_id===currentPlan.id);
    let hint=assistanceHint(currentView,selectedOther?null:currentPlan,state?.account?.assessment,workflow),target=null;
    if(currentPlan?.status==='pending'&&!selectedOther){
      hint={...assistanceStep(currentPlan.kind==='payment_password'?'password-change':'review'),action:'review',label:'定位核对卡片'};
    }
    if(workflow&&(currentPlan?.status!=='pending'||selectedOther)){
      const nodes=workflow.nodes||[],completed=nodes.filter(n=>n.status==='done').length;
      hint.progress=nodes.length?`已完成 ${completed} / ${nodes.length} 项`:'';
    }else if(!workflow){hint=assistanceOutcome(currentPlan)||hint;}
    const candidates=Array.from(document.querySelectorAll('[data-assistance-stage],.recipient-picker,.transfer-amount-card')).filter(n=>!n.classList.contains('wealth-chat-retired')&&n.getClientRects().length);
    const latest=candidates.at(-1);
    const surface=$('#messages').lastElementChild?.contains(latest)?latest:null;
    // A pending authorization is authoritative; old entry cards must not take its place.
    if(surface&&(currentPlan?.status!=='pending'||surface.dataset.assistanceStage==='authorization')){
      const stage=surface.dataset.assistanceStage||(surface.matches('.recipient-picker')?'recipient':'amount');
      const stepHint=assistanceStep(stage,Number(surface.dataset.assistanceStep),Number(surface.dataset.assistanceTotal));
      if(stepHint){hint=stepHint;target=surface;}
    }
    if(businessModal){
      const stages={'review-dialog':'review','statement-dialog':'statement','account-details-dialog':'account','transfer-password-dialog':'password','voice-consent-dialog':'microphone','rollback-dialog':'rollback'};
      const stage=businessModal.id==='review-dialog'&&currentPlan?.kind==='payment_password'?'password-change':stages[businessModal.id];
      hint=assistanceStep(stage)||{title:'当前办理窗口',text:'请阅读当前窗口中的说明后操作；协助不会代填或提交。',action:'locate',label:'定位办理窗口'};
      if(businessModal.id==='existing-workflow-dialog')hint={...assistanceHint(currentView,null,null,workflow),action:'locate',label:'定位办理步骤'};
      target=businessModal.querySelector('#plan-container,form,section,ol')||businessModal;
    }
    if(currentPlan?.status==='pending'&&document.activeElement?.matches('#otp-input,[name="code"]')&&(businessModal||surface?.dataset.assistanceStage==='authorization'))hint=assistanceStep('verification');
    if(businessModal?.id==='review-dialog'&&assistanceOutcome(currentPlan)){hint=assistanceOutcome(currentPlan);target=null;}
    if(state?.account?.locked){hint={title:'账户安全锁定',text:'请先查看安全锁定原因并申请人工协助，不要反复提交业务。',action:'conversation',label:'返回对话'};target=null;}
    const description=paused?'仅暂停提示，业务和预约不会暂停。点击继续可恢复指导。':hint.text;
    if(title.textContent!==(paused?'协助已暂停':hint.title))title.textContent=paused?'协助已暂停':hint.title;
    if(text.textContent!==description)text.textContent=description;
    const progressLabel=paused?'':hint.progress||'';
    if(progress.textContent!==progressLabel)progress.textContent=progressLabel;
    progress.hidden=!progressLabel;
    replay.disabled=paused;stopVoice.disabled=paused;
    // Speak only the fixed guidance, never plan labels, balances, DOM text or form values.
    speaker.suspend(listening||document.hidden||paused);
    if(enabled&&!paused&&!document.hidden&&!listening)speaker.speak(description);
    pause.textContent=paused?'继续协助':'暂停提示';next.textContent=hint.label;next.hidden=paused;next.disabled=!!busy;
    back.hidden=!!businessModal; // Never dismiss an unfinished business form.
    next.onclick=()=>{if(busy||paused)return;if(hint.action==='locate')locate(target);else if(hint.action==='review'){openReviewDialog();requestAnimationFrame(()=>locate(document.querySelector('.wealth-chat-authorization:not(.wealth-chat-retired)')||$('#review-dialog')||$('#plan-container')));}else if(hint.action==='workflow'&&workflow){openExistingWorkflow(workflow,null);requestAnimationFrame(()=>locate($('#existing-workflow-dialog')));}else if(hint.action==='assessment')act(()=>BankWealth.showAssessment());else if(hint.action==='wealth')act(()=>BankWealth.showProducts());else if(!businessModal||(businessModal.id==='review-dialog'&&currentPlan?.status!=='pending'))returnToChat();sync();};
    footprint();
  }
  toggleVoice.onclick=()=>{voiceEnabled=!voiceEnabled;speaker.setEnabled(voiceEnabled);toggleVoice.textContent=voiceEnabled?'关闭语音':'开启语音';toggleVoice.setAttribute('aria-pressed',String(voiceEnabled));replay.hidden=stopVoice.hidden=!voiceEnabled;sync();};
  replay.onclick=()=>{if(enabled&&!paused&&!listening&&!document.hidden)speaker.speak(text.textContent,true);};
  stopVoice.onclick=()=>{speaker.stop();voiceStatus.textContent='已停止，下一步指引更新时将继续播报';};
  function endVoice(){voiceEnabled=false;speaker.setEnabled(false);toggleVoice.textContent=speaker.supported?'开启语音':'浏览器不支持播报';toggleVoice.setAttribute('aria-pressed','false');replay.hidden=stopVoice.hidden=true;}
  launch.onclick=()=>{enabled=!enabled;paused=false;if(!enabled)endVoice();sync();};back.onclick=returnToChat;
  pause.onclick=()=>{paused=!paused;sync();};end.onclick=()=>{enabled=false;paused=false;highlight?.classList.remove('assistance-highlight');clearTimeout(highlightTimer);endVoice();sync();};
  window.addEventListener('pagehide',()=>speaker.stop());
  document.addEventListener('visibilitychange',sync);
  document.addEventListener('bank-voice-activity',event=>{listening=event.detail===true;sync();});
  document.addEventListener('pointerdown',event=>{if(event.target.closest?.('#voice-open'))speaker.stop();},true);
  document.addEventListener('bank-state',sync);
  document.addEventListener('bank-assistance-state',sync);
  document.addEventListener('focusin',event=>{if(!panel.contains(event.target))sync();});
  // Only observe route visibility and modal open/close, not private input values.
  const observer=new MutationObserver(sync);
  observer.observe(document.body,{subtree:true,attributes:true,attributeFilter:['open']});
  for(const view of document.querySelectorAll('.view'))observer.observe(view,{attributes:true,attributeFilter:['class']});
  if($('#assistant-working'))observer.observe($('#assistant-working'),{attributes:true,attributeFilter:['class']});
  new MutationObserver(sync).observe($('#plan-container'),{childList:true,subtree:true});
  new MutationObserver(sync).observe($('#messages'),{childList:true,subtree:true,attributes:true,attributeFilter:['data-assistance-stage','data-assistance-step','data-assistance-total']});
  if(typeof ResizeObserver==='function')new ResizeObserver(footprint).observe(panel);
  sync();
}
document.addEventListener('DOMContentLoaded',installPageAssistance);

function entryReminderText(data){
  if(!data||!Number.isSafeInteger(data.bill_count)||!Number.isSafeInteger(data.subscription_count)||data.bill_count<0||data.subscription_count<0)return '';
  const lines=[];
  if(data.fund_gap===true)lines.push('未来3天的已知收支可能出现资金缺口，可先核对资金日历。预计到账尚未算作可用现金。');
  else if(Number.isSafeInteger(data.fund_due_count)&&data.fund_due_count>0)lines.push(`未来3天有 ${data.fund_due_count} 项已列入日历的支出，可先核对资金安排。`);
  if(Number.isSafeInteger(data.redemption_attention_count)&&data.redemption_attention_count>0)lines.push(`有 ${data.redemption_attention_count} 笔赎回需要核对结算或到账状态。`);
  if(data.bill_count)lines.push(`近30天有 ${data.bill_count} 笔消费达到单笔 ¥3,000 的核对阈值，建议确认是否符合预期。这是规则提示，不代表异常或欺诈。`);
  if(data.subscription_count)lines.push(`今天起未来3天内，有 ${data.subscription_count} 项有效订阅预计扣费，可先核对是否仍需使用。预计日期以本地协议记录为准。`);
  if(Number.isSafeInteger(data.fee_change_count)&&data.fee_change_count>0)lines.push(`有 ${data.fee_change_count} 项订阅存在费用或扣费频次变化，建议核对；详情需确认查询后查看。`);
  return lines.length?'欢迎回来，有几件事想提醒你：\n'+lines.join('\n'):'';
}
function installEntryReminders(){
  const seen=new Set();let identity=null,host=null;
  function show(){
    if(typeof state==='undefined'||!state?.entry_reminders)return;
    if(state.service_reminders)return; // The durable reminder center owns the new entry card.
    const key=JSON.stringify(state.identity||{});
    if(identity!==null&&key!==identity){host?.remove();host=null;}identity=key;
    if(seen.has(key)||moneyHidden||currentView!=='overview')return;
    seen.add(key);
    // Never interrupt a user who has already started speaking during initialization.
    if(document.querySelector('#messages .message.user'))return;
    const data=state.entry_reminders,content=entryReminderText(data);if(!content)return;
    $('#bank-assistant').classList.remove('assistant-home');
    message(content,'assistant');host=$('#messages').lastElementChild;host.classList.add('entry-reminder');
    const reminderHost=host;queueMicrotask(()=>reminderHost.querySelector('.answer-related')?.remove());
    const actions=document.createElement('div');actions.className='entry-reminder-actions';actions.setAttribute('aria-label','主动提醒快捷入口');
    const button=(label,action)=>{const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=label;b.onclick=()=>{if(busy)return;if(key!==JSON.stringify(state.identity||{}))return;action();};actions.append(b);};
    if(typeof BankFunds!=='undefined'&&(data.fund_gap||data.fund_due_count))button('核对未来资金',()=>act(()=>BankFunds.calendar({days:7})));
    if(typeof BankFunds!=='undefined'&&data.redemption_attention_count)button('核对赎回到账',()=>act(()=>BankFunds.tracking()));
    if(actions.children.length<2&&data.bill_count&&/^\d{4}-\d{2}-\d{2}$/.test(data.start)&&/^\d{4}-\d{2}-\d{2}$/.test(data.end))button('核对这些账单',()=>act(()=>BillChat.open(data.start,data.end,true)));
    if(actions.children.length<2){if(data.subscription_count)button('查看即将扣费的订阅',()=>chat('规则：查询订阅',{preserveDraft:true}));
    else if(data.fee_change_count)button('核对订阅费用变化',()=>chat('规则：订阅费用变化',{preserveDraft:true}));}
    button('稍后再看',()=>host?.remove());host.append(actions);
    const note=document.createElement('p');note.className='model-response-note';note.textContent='仅本地模拟提醒；未付款、未取消订阅。订阅详情需你确认后查询。';host.append(note);
  }
  document.addEventListener('bank-state',show);
  document.getElementById('privacy-toggle')?.addEventListener('click',()=>{if(moneyHidden){host?.remove();host=null;}else show();});
  show();
}
document.addEventListener('DOMContentLoaded',installEntryReminders);

'use strict';
const SubscriptionChat={
  identity:null,cancelled:new Set(),
  node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;},
  allowed(identity){if(busy)return false;if(moneyHidden){toast('请先显示金额。');return false;}if(identity!==JSON.stringify(state?.identity||{})){toast('账户已变化，请重新查询订阅。');return false;}return true;},
  action(label,identity,run,guard){const b=this.node('button',label,'secondary');b.type='button';b.onclick=()=>{if(!this.allowed(identity)||guard&&!guard())return;return act(run);};return b;},
  retire(){for(const panel of document.querySelectorAll('.subscription-chat-authorization')){panel.classList.add('subscription-chat-retired');for(const b of panel.querySelectorAll('button'))b.disabled=true;}},
  current(plan){if(currentPlan?.id!==plan.id||currentPlan.status!=='pending'){toast('方案已变化，请查看最新办理进度。');return false;}if(Date.parse(plan.expires)<=Date.now()){toast('方案已过期，请重新查询订阅。');return false;}return true;},
  plan(plan){
    this.retire();
    const host=$('#messages').lastElementChild;if(!host||moneyHidden)return;
    const identity=JSON.stringify(state?.identity||{}),isCancel=plan.kind==='subscription_cancel';
    if(plan.status==='executed'&&!isCancel)return;
    const pending=plan.status==='pending',panel=this.node('section',undefined,pending?'subscription-chat-card subscription-chat-authorization':'subscription-chat-card subscription-chat-result');
    panel.setAttribute('aria-label',pending?(isCancel?'确认取消订阅':'确认查询订阅'):'订阅操作结果');host.append(panel);
    panel.dataset.assistanceStage=pending?'authorization':'completed';panel.dataset.planId=plan.id;
    const title=pending?(isCancel?'取消这项订阅？':'查询我的订阅'):(plan.status==='executed'?'订阅已取消':plan.status==='cancelled'?'已退出本次操作':'本次操作已结束');
    panel.append(this.node('strong',title));
    if(isCancel){panel.append(this.node('p',plan.name,'subscription-chat-name'));const sub=plan.subscription_snapshot;if(sub)panel.append(this.node('p',plan.status==='executed'?`原扣费 ${yuan(sub.amount)} / 次 · 已停用`:`${yuan(sub.amount)} / 次 · ${pending?'下次扣费':'原预计扣费'} ${sub.next_due}`,'subscription-chat-meta'));}
    if(pending){
      panel.append(this.node('p',isCancel?'仅取消本地模拟代扣协议，历史扣费不会退回。确认前订阅仍有效。':'确认后查看代扣金额、下次扣费日期及当前状态；不会取消任何订阅。','subscription-chat-note'));
      if(plan.details)panel.append(this.node('p',plan.details,'subscription-chat-note'));
      panel.append(this.node('small','需你明确确认 · 方案10分钟内有效','subscription-chat-meta'));
      const actions=this.node('div',undefined,'subscription-chat-actions'),error=this.node('p',undefined,'subscription-chat-note');error.setAttribute('role','alert');
      const submit=this.action(isCancel?'确认取消订阅':'确认查询',identity,async()=>{try{error.textContent='';await handleResult(await api('confirm',{plan_id:plan.id,confirmed:true}));}catch(e){error.textContent=e.message;}},()=>this.current(plan));submit.className='primary';
      actions.append(submit,this.action(isCancel?'保留订阅':'暂不查询',identity,async()=>{try{await handleResult(await api('cancel',{plan_id:plan.id}));}catch(e){error.textContent=e.message;}},()=>this.current(plan)));panel.append(actions,error);
    }else{
      panel.append(this.node('p',plan.status==='executed'?'该协议已在本地停用；未向真实商户发送请求，不退还历史扣费。':'本次未执行新的取消，订阅状态以最近一次查询为准。','subscription-chat-note'));
      panel.append(this.finish(identity,plan.id));
    }
  },
  focus(){
    let panel=Array.from(document.querySelectorAll('.subscription-chat-authorization')).find(n=>n.dataset.planId===currentPlan?.id&&!n.querySelector('button')?.disabled);
    if(!panel&&currentPlan){this.plan(currentPlan);panel=$('#messages').lastElementChild?.querySelector('.subscription-chat-authorization');}
    panel?.scrollIntoView({block:'center',behavior:'smooth'});
  },
  finish(identity,planId){return this.action('完成，继续对话',identity,async()=>{if(currentPlan?.id===planId&&currentPlan.status!=='pending')renderPlan(null);$('#chat-input').focus({preventScroll:true});});},
  list(data,host){
    if(!data?.plan_id||!Array.isArray(data.subscriptions)||!host||moneyHidden||host.querySelector('.subscription-chat-list'))return;
    const identity=JSON.stringify(state?.identity||{}),section=this.node('section',undefined,'subscription-chat-card subscription-chat-list');section.setAttribute('aria-label','我的订阅');
    section.append(this.node('strong','我的订阅'));
    if(data.scope_note)section.append(this.node('p',data.scope_note,'subscription-chat-note'));
    for(const sub of data.subscriptions){
      const row=this.node('article',undefined,'subscription-chat-row');row.dataset.subscriptionId=sub.id;
      const info=this.node('div');info.append(this.node('strong',sub.name));
      const active=sub.status==='active'&&!this.cancelled.has(sub.id),meta=this.node('small',active?`${yuan(sub.amount)} / 次 · 下次 ${sub.next_due}`:'已取消','subscription-chat-meta');info.append(meta);row.append(info);
      const button=this.action(active?'取消订阅':'已取消',identity,async()=>{message('取消'+sub.name+'订阅','user');await handleResult(await api('subscriptions/propose-cancel',{query_plan_id:data.plan_id,subscription_id:sub.id}));});button.disabled=!active;button.setAttribute('aria-label',active?'取消'+sub.name:sub.name+'已取消');row.append(button);
      if(sub.charge_insights)this.charges(row,sub,data.plan_id,identity);
      section.append(row);
    }
    if(!data.subscriptions.length)section.append(this.node('p','本次查询范围内没有订阅。','subscription-chat-note'));
    section.append(this.node('p','选择订阅后还需确认取消；历史扣费不受影响。','subscription-chat-note'),this.finish(identity,data.plan_id));
    host.querySelectorAll('.answer-related').forEach(n=>n.remove());host.append(section);
    if(typeof followConversation==='function')followConversation();
  },
  charges(row,sub,qid,identity){
    const facts=sub.charge_insights,m=facts.merchant;
    if(!m)return;
    const group=this.node('div',undefined,'subscription-charge-evidence');group.dataset.merchantId=m.id;
    const alerts=Array.isArray(facts.warnings)?facts.warnings:[];
    if(alerts.length)group.append(this.node('p',alerts[0],'subscription-charge-warning'));
    const details=this.node('details'),summary=this.node('summary',m.blocked?'扣费记录与控制 · 已阻止':'扣费记录与商户控制');details.append(summary);
    for(const h of facts.history||[])details.append(this.node('p',`${h.at.slice(0,10)}　${yuan(h.amount_fen)}`,'subscription-chat-meta'));
    for(const alert of alerts.slice(1))details.append(this.node('p',alert,'subscription-charge-warning'));
    if(facts.frequency)details.append(this.node('p',`${facts.frequency.current_month} 已记录 ${facts.frequency.current_count} 笔；${facts.frequency.previous_month} ${facts.frequency.previous_count} 笔`,'subscription-chat-note'));
    details.append(this.node('p',facts.notice,'subscription-chat-note'));
    details.append(this.node('p','商户阻止适用于本地已绑定该商户的协议，不退款、不改变协议状态；未接入真实银行扣款控制。','subscription-chat-note'));
    const actions=this.node('div',undefined,'subscription-chat-actions');
    const propose=action=>async()=>{await handleResult(await api('merchants/propose',{query_plan_id:qid,subscription_id:sub.id,action}));};
    const control=this.action(m.blocked?'解除扣款阻止':'阻止后续扣款',identity,propose(m.blocked?'unblock':'block'));control.className+=' merchant-proposal';actions.append(control);
    actions.append(this.action('检查扣款限制',identity,async()=>{await handleResult(await api('merchants/check',{query_plan_id:qid,subscription_id:sub.id}));}));
    const demo=this.node('details',undefined,'subscription-charge-demo');demo.append(this.node('summary','验证控制效果（演示）'));
    demo.append(this.node('p','创建一笔与协议金额一致的模拟扣款，需确认及验证码；会改变模拟余额和流水。','subscription-chat-note'));
    const debit=this.action('发起演示扣款',identity,propose('charge'));debit.className+=' merchant-proposal';debit.disabled=sub.status!=='active'||!!m.blocked;demo.append(debit);
    details.append(actions,demo);group.append(details);row.append(group);
  },
  controlUpdate(change,host){
    if(!change||!host)return;
    for(const panel of document.querySelectorAll('.subscription-charge-evidence'))if(panel.dataset.merchantId===change.merchant_id){
      for(const b of panel.querySelectorAll('.merchant-proposal'))b.disabled=true;
      panel.querySelector('summary').textContent=change.blocked?'商户控制已更新 · 已阻止':'商户控制已更新 · 请查询最新状态';
    }
    const identity=JSON.stringify(state?.identity||{});
    host.append(this.action('查询最新订阅状态',identity,async()=>{await handleResult(await api('chat',{text:'规则：查询订阅'}));}));
  },
  update(change){
    if(!change||change.status!=='cancelled')return;this.cancelled.add(change.id);
    for(const row of document.querySelectorAll('.subscription-chat-row'))if(row.dataset.subscriptionId===change.id){const button=row.querySelector('button');if(button){button.disabled=true;button.textContent='已取消';button.setAttribute('aria-label',(row.querySelector('strong')?.textContent||'订阅')+'已取消');}const meta=row.querySelector('small');if(meta)meta.textContent='已取消';}
  },
  privacy(){const identity=JSON.stringify(state?.identity||{}),changed=this.identity!==null&&this.identity!==identity;this.identity=identity;if(changed)this.cancelled.clear();if(changed||moneyHidden)document.querySelectorAll('.subscription-chat-card').forEach(n=>n.remove());}
};
const renderBeforeSubscriptionChat=renderPlan;
const dialogBeforeSubscriptionChat=openReviewDialog;
openReviewDialog=function(mode){
  if(currentPlan?.status==='pending'&&['subscription_list','subscription_cancel'].includes(currentPlan.kind)&&currentPlan.level==='yellow')return SubscriptionChat.focus();
  return dialogBeforeSubscriptionChat(mode);
};
const reviewBeforeSubscriptionChat=renderReviewOptions;
renderReviewOptions=function(plan){
  if(plan&&['subscription_list','subscription_cancel'].includes(plan.kind)&&plan.level==='yellow'){
    document.querySelectorAll('.review-options').forEach(n=>n.remove());return;
  }
  return reviewBeforeSubscriptionChat(plan);
};
renderPlan=function(plan){
  SubscriptionChat.retire();
  if(!plan||!['subscription_list','subscription_cancel'].includes(plan.kind)||(plan.status==='pending'&&plan.level!=='yellow'))return renderBeforeSubscriptionChat(plan);
  currentPlan=plan;$('#plan-container').replaceChildren();renderReviewOptions(null);SubscriptionChat.plan(plan);
};
const resultBeforeSubscriptionChat=handleResult;
handleResult=async function(result){
  const completedQuery=result.subscription_query||(result.plan?.kind==='subscription_list'&&result.plan.status==='executed'?{plan_id:result.plan.id,subscriptions:result.plan.result?.subscriptions||[],scope_note:result.plan.details||''}:null);
  const shown=completedQuery&&!result.savings_subscriptions?{...result,message:`已查到 ${completedQuery.subscriptions.length} 项订阅，可核对费用变化或选择后续操作。取消与商户控制变更需分别确认。`}:result;
  await resultBeforeSubscriptionChat(shown);
  SubscriptionChat.update(result.subscription_update||(result.plan?.kind==='subscription_cancel'&&result.plan.status==='executed'?{id:result.plan.target,status:'cancelled'}:null));
  SubscriptionChat.list(completedQuery,$('#messages').lastElementChild);
  if(result.plan?.status==='executed')SubscriptionChat.controlUpdate(result.plan.result?.merchant_control,$('#messages').lastElementChild);
};
document.addEventListener('bank-state',()=>SubscriptionChat.privacy());
document.addEventListener('click',e=>{if(moneyHidden&&e.target.closest?.('#privacy-toggle'))SubscriptionChat.privacy();});

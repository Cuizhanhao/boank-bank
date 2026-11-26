'use strict';
const BankFlow={
  cards:new Map(),identity:null,
  el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;},
  key(){return JSON.stringify(state?.identity||{});},
  retire(card,text='该步骤已更新，请查看当前办理进度。'){
    card.querySelectorAll('button').forEach(b=>b.disabled=true);const note=card.querySelector('.workflow-route-note');if(note)note.textContent=text;
  },
  render(route,host){
    if(!host||moneyHidden||!route?.steps?.length)return;
    const identity=this.key();this.identity=identity;
    const prior=this.cards.get(route.id);if(prior?.parentNode)prior.remove();
    const card=this.el('section',undefined,'workflow-route');card.dataset.workflowId=route.id;card.dataset.workflowStatus=route.status;card._routeSnapshot=JSON.stringify(route);card.setAttribute('aria-label','办理路径');
    card.append(this.el('strong',route.status==='completed'?'本次办理已完成':'办理路径'));
    const progress=this.el('p',`已完成 ${route.completed}/${route.steps.length} 步`,'workflow-route-progress');card.append(progress);
    const done=route.steps.filter(n=>n.status==='done').at(-1);
    if(done)card.append(this.el('p','已完成：'+done.name,'workflow-route-done'));
    const details=this.el('details');details.open=!!prior?.querySelector('details')?.open;details.append(this.el('summary','查看完整路径'));
    const list=this.el('ol');const labels={done:'已完成',waiting:'待核对',pending:'未开始',failed:'未完成',cancelled:'已取消'};
    for(const n of route.steps){const row=this.el('li',`${n.name} · ${labels[n.status]||'待处理'}`);if(n.id===route.next?.id)row.setAttribute('aria-current','step');list.append(row);}details.append(list);card.append(details);
    const note=this.el('p',route.notice,'workflow-route-note');card.append(note);
    const valid=()=>{if(busy)return false;if(moneyHidden||identity!==this.key()){toast('账户或显示状态已变化，请重新查看办理进度。');return false;}return true;};
    if(route.next){
      const b=this.el('button','下一步：'+route.next.name,'primary');b.type='button';
      b.onclick=()=>{
        if(!valid()||b.disabled)return;
        b.disabled=true;
        if(route.kind==='transfer_entry'){
          card.querySelector('.workflow-route-note').textContent='请在收款人卡片中继续，尚未创建转账。';
          BankTransfer.showPicker();return;
        }
        return act(async()=>{try{
          await handleResult(await api('workflow/next',{id:route.id,node_id:route.next.id,token:route.next.token}));
        }catch(e){note.textContent=e.message;b.disabled=false;}});
      };card.append(b);
    }else if(route.status==='waiting'&&route.waiting_plan_id){
      const b=this.el('button','核对当前操作','secondary');b.type='button';b.onclick=()=>{if(!valid())return;
        if(currentPlan?.id===route.waiting_plan_id&&currentPlan.status==='pending')openReviewDialog();else toast('请刷新办理状态后核对。');};card.append(b);
    }else if(route.status==='paused'||route.status==='failed'){
      note.textContent=route.status==='failed'?'当前步骤未完成，后续步骤已停止。可修正条件或查看办理进度。':'办理已暂停，可在办理进度中恢复。';
    }else if(['completed','cancelled','handoff'].includes(route.status)){
      note.textContent={completed:'各步骤已处理；预约或赎回到账请以业务记录为准。',cancelled:'未执行步骤已停止，已完成结果保留。',handoff:'已转入本机人工处理。'}[route.status];
      const b=this.el('button','完成，继续对话','text-button');b.type='button';b.onclick=()=>{if(valid())$('#chat-input').focus({preventScroll:true});};card.append(b);
    }
    host.append(card);this.cards.set(route.id,card);
    if(typeof followConversation==='function')followConversation();
  },
  sync(){
    const identity=this.key();
    if(moneyHidden||(this.identity!==null&&this.identity!==identity)){
      for(const c of this.cards.values())c.remove();this.cards.clear();this.identity=identity;return;
    }
    this.identity=identity;
    const routes=state?.workflow_navigation||[];
    for(const [id,card]of this.cards){
      if(!card.parentNode){this.cards.delete(id);continue;}
      const latest=routes.find(r=>r.id===id);
      if(latest){if(JSON.stringify(latest)!==card._routeSnapshot)this.render(latest,card.parentNode);}
      else if(!id.startsWith('entry-')&&!['completed','cancelled','handoff'].includes(card.dataset.workflowStatus))this.retire(card,'办理状态已更新，已完成或停止的步骤不会再次执行。');
    }
    if(!busy){const active=routes[0];if(active&&!this.cards.has(active.id)){
      message('还有待继续的办理事项。','assistant');this.render(active,$('#messages').lastElementChild);
    }}
  }
};
const beforeWorkflowNavigation=handleResult;
handleResult=async function(result){
  // Keep the path in the conversation instead of opening each tool's legacy page.
  await beforeWorkflowNavigation(result.workflow_navigation?{...result,view:undefined}:result);
  if(result.workflow_navigation){
    BankFlow.render(result.workflow_navigation,$('#messages').lastElementChild);
    if(typeof followConversation==='function')followConversation(true);
    requestAnimationFrame(()=>BankFlow.cards.get(result.workflow_navigation.id)?.scrollIntoView({block:'nearest'}));
  }
};
document.addEventListener('bank-state',()=>BankFlow.sync());
document.addEventListener('bank-idle',()=>BankFlow.sync());
document.addEventListener('DOMContentLoaded',()=>BankFlow.sync());

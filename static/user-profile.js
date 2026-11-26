'use strict';
const BankProfile={
  identity:null,
  node(tag,text,cls){return BankInsights.node(tag,text,cls);},
  label(key,value){const labels={liquidity:'取用偏好',reserve_fen:'生活费预留',accept_loss:'承担亏损',risk_ceiling:'主动风险上限'};return (labels[key]||key)+'：'+(key==='liquidity'?{instant:'须立即到账',flexible:'接受等待，不锁定',locked:'接受持有期'}[value]:key==='reserve_fen'?yuan(value):key==='accept_loss'?(value?'能承担':'不能承担'):key==='risk_ceiling'?'R'+value:value);},
  button(label,fn){const b=this.node('button',label,'secondary');b.type='button';const identity=JSON.stringify(state?.identity||{});b.onclick=()=>{if(!BankInsights.valid(identity))return;act(async()=>{try{await fn();}catch(e){toast(e.message);}});};return b;},
  async open(){await handleResult({...await api('profile/status',{}),show_personalization_settings:true});},
  consent(form,label){const l=this.node('label',undefined,'insight-consent'),c=this.node('input');c.type='checkbox';c.required=true;c.setAttribute('aria-label',label);l.append(c,this.node('span',label));form.append(l);return c;},
  field(form,label,type='text'){const l=this.node('label',label),i=this.node(type==='select'?'select':'input');if(type!=='select')i.type=type;i.setAttribute('aria-label',label);l.append(i);form.append(l);return i;},
  options(select,rows){for(const [v,label]of rows){const o=this.node('option',label);o.value=String(v);select.append(o);}},
  wire(form,label,run){const button=this.node('button',label,'secondary');button.type='submit';const error=this.node('p',undefined,'insight-error');error.setAttribute('role','alert');form.append(button,error);const identity=JSON.stringify(state?.identity||{});form.onsubmit=e=>{e.preventDefault();if(!BankInsights.valid(identity))return;act(async()=>{try{await run();}catch(err){error.textContent=err.message;}});};},
  show(data,host){
    if(!host||moneyHidden)return;
    document.querySelectorAll('.user-profile-card,.profile-candidate-card').forEach(n=>n.remove());
    this.identity=JSON.stringify(state?.identity||{});
    const card=BankInsights.card(host,'个性化设置');card.classList.add('user-profile-card');
    BankInsights.note(card,'使用已确认的偏好辅助后续建议。演示账户由访客共享，请只填写虚构资料。');
    if(!data.allowed){BankInsights.note(card,'当前无法使用个性化服务。');return;}
    const send=async(action,body)=>handleResult({...await api('profile/'+action,{...body,revision:data.revision,confirmed:true}),show_personalization_settings:true});
    const form=this.node('form'),enabled=this.field(form,'使用已保存偏好提供个性化建议','checkbox'),financial=this.field(form,'允许在本地分析收支与持仓','checkbox');enabled.checked=!!data.enabled;financial.checked=!!data.financial;
    BankInsights.note(form,'偏好在本地保存，可关闭或清除；不会因此自动购买，也不会向模型发送整份资料。');
    const consent=this.consent(form,'已了解用途，确认保存设置');this.wire(form,'保存设置',()=>consent.checked&&send('settings',{enabled:enabled.checked,financial:financial.checked}));card.append(form);
    const clear=BankInsights.detail(card,'清除已保存偏好与目标');BankInsights.note(clear,'清除并关闭个性化使用，不删除账本或已完成业务。');clear.append(this.button('确认清除并关闭',()=>send('clear',{})));
    BankInsights.finish(card);
  },
  candidate(data,host){
    this.identity=JSON.stringify(state?.identity||{});
    if(!host||moneyHidden)return;document.querySelectorAll('.profile-candidate-card').forEach(n=>n.remove());const c=BankInsights.card(host,'以后也按这个偏好推荐？');c.classList.add('profile-candidate-card');
    for(const [k,v]of Object.entries(data.values)){
      BankInsights.note(c,this.label(k,v));
      if(data.source==='model_candidate'&&data.evidence?.[k])BankInsights.note(c,'依据你的话：“'+data.evidence[k]+'”');
    }
    if(data.source==='model_candidate')BankInsights.note(c,'这是待核对的理解，尚未用于筛选；如有偏差可忽略后重新说明。');
    BankInsights.note(c,'确认后本地保存180天；到期不再使用，可随时删除。');
    if(data.shared)BankInsights.note(c,'演示偏好由所有访客共享，请使用虚构资料。');
    const body={candidate:data.id,revision:data.revision,confirmed:true};
    c.append(this.button('确认长期保存',async()=>{const result=await api('profile/accept',body);await handleResult(result);c.remove();if(!result.wealth_advice)await handleResult(await api('wealth/advice',{guided:true,offer_memory:false}));}),
      this.button('仅本次使用',async()=>{await handleResult(await api('profile/use',body));c.remove();}),
      this.button('忽略',async()=>{await handleResult(await api('profile/dismiss',body));c.remove();}));
  }
};
const beforeProfileResult=handleResult;
handleResult=async function(result){
  const display={...result};
  if(result.user_profile){display.message=result.user_profile.enabled?'个性化建议已开启。可在“更多 → 个性化设置”调整或清除已保存的偏好。':'个性化服务尚未开启。可在“更多 → 个性化设置”自行选择。';delete display.user_profile;}
  await beforeProfileResult(display);const host=$('#messages').lastElementChild;
  if(result.user_profile&&result.show_personalization_settings)BankProfile.show(result.user_profile,host);
  if(result.profile_candidate)BankProfile.candidate(result.profile_candidate,host);
  if(typeof followConversation==='function')followConversation();
};
document.addEventListener('bank-state',()=>{if(moneyHidden||BankProfile.identity!==JSON.stringify(state?.identity||{}))document.querySelectorAll('.user-profile-card,.profile-candidate-card').forEach(n=>n.remove());});
document.addEventListener('DOMContentLoaded',()=>{const menu=document.querySelector('.conversation-menu-items');if(!menu)return;const b=BankProfile.node('button','个性化设置');b.type='button';b.onclick=()=>{if(busy)return;menu.closest('details').open=false;act(()=>BankProfile.open());};menu.append(b);});

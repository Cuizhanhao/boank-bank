'use strict';
const RedemptionChat={
  generation:0,identity:null,
  node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;},
  async query(){await setView('overview');openAssistant();if(moneyHidden)return toast('请先显示金额。');await handleResult(await api('chat',{text:'规则：查看我的持仓'}));},
  render(data,host){
    if(!data||!host||moneyHidden||host.querySelector('.redemption-chat-card'))return;
    for(const old of document.querySelectorAll('.redemption-chat-card'))for(const b of old.querySelectorAll('button'))b.disabled=true;
    const generation=++this.generation,identity=JSON.stringify(state?.identity||{}),card=this.node('section',undefined,'redemption-chat-card');card.setAttribute('aria-label','持仓与赎回');
    card.append(this.node('strong','我的持仓 · 申请赎回'));
    for(const h of data.holdings){
      const row=this.node('article',undefined,'redemption-chat-row'),info=this.node('div'),heading=this.node('div',undefined,'redemption-holding-head');
      const status=this.node('span',h.status_label,'redemption-status'+(h.can_apply_redeem?' is-ready':' is-unavailable'));heading.append(this.node('strong',h.name),status);info.append(heading,this.node('p','持仓本金 '+yuan(h.amount_fen)+' · 可申请 '+yuan(h.available_fen)));
      if(!h.can_apply_redeem&&h.unlock_at&&!data.account_locked)info.append(this.node('small','预计 '+h.unlock_at.slice(0,19).replace('T',' ')+' 满足持有期','redemption-chat-meta'));
      if(Number.isInteger(h.settlement_days))info.append(this.node('small',`申请后模拟 T+${h.settlement_days} 自然日到账${h.fee_note?' · '+h.fee_note:''}`,'redemption-chat-meta'));
      const button=this.node('button',h.can_apply_redeem?'赎回':'暂不可赎回',h.can_apply_redeem?'primary':'secondary');button.type='button';button.disabled=!h.can_apply_redeem;button.setAttribute('aria-label',(h.can_apply_redeem?'赎回':'暂不可赎回')+h.name);
      button.onclick=()=>{if(busy||!h.can_apply_redeem)return;if(moneyHidden)return toast('请先显示金额。');if(identity!==JSON.stringify(state?.identity||{}))return toast('账户已变化，请重新查询持仓。');if(generation!==this.generation)return toast('持仓已刷新，请使用最新列表。');return act(()=>BankWealth.openOrder('redeem',h.product));};row.append(info,button);card.append(row);
    }
    if(!data.holdings.length)card.append(this.node('p',data.pending.length?'当前没有可再次赎回的持仓本金，下列申请仍在结算。':'当前暂无持仓，无需办理赎回。','redemption-chat-note'));
    if(data.pending.length){card.append(this.node('strong','赎回结算中'));
      for(const item of data.pending)card.append(this.node('p',`${item.name} · ${yuan(item.amount_fen)} · ${item.status_label} · 预计 ${item.due.slice(0,19).replace('T',' ')}`,'redemption-chat-note'));
    }
    card.append(this.node('p',data.note+'提交须核对并输入模拟验证码。','redemption-chat-note'));
    const done=this.node('button','继续对话','text-button');done.type='button';done.onclick=()=>{if(!busy)$('#chat-input').focus({preventScroll:true});};card.append(done);
    host.querySelectorAll('.answer-related').forEach(n=>n.remove());host.append(card);if(typeof followConversation==='function')followConversation();
  },
  privacy(){const identity=JSON.stringify(state?.identity||{}),changed=this.identity!==null&&identity!==this.identity;this.identity=identity;if(changed||moneyHidden){this.generation++;document.querySelectorAll('.redemption-chat-card').forEach(n=>n.remove());}}
};
BankWealth.showHoldings=()=>RedemptionChat.query();
const resultBeforeRedemptionChat=handleResult;
handleResult=async function(result){await resultBeforeRedemptionChat(result);RedemptionChat.render(result.redemption_holdings,$('#messages').lastElementChild);};
document.addEventListener('bank-state',()=>RedemptionChat.privacy());
document.addEventListener('bank-chat-reset',()=>{RedemptionChat.generation++;});
document.addEventListener('click',e=>{if(moneyHidden&&e.target.closest?.('#privacy-toggle'))RedemptionChat.privacy();});

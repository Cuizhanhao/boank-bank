'use strict';
const SavingsActions={
  seen:new Set(),
  identity:null,
  node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;},
  allowed(identity){if(busy)return false;if(moneyHidden){toast('请先显示金额。');return false;}if(identity!==JSON.stringify(state?.identity||{})){toast('账户已变化，请重新分析。');return false;}return true;},
  button(label,action,identity){const b=this.node('button',label,'secondary');b.type='button';b.onclick=()=>{if(this.allowed(identity))action();};return b;},
  render(context,host){
    if(!context?.id||!host||moneyHidden||host.querySelector('.savings-followthrough'))return;
    host.querySelectorAll('.answer-related,.cashflow-next').forEach(n=>n.remove());
    const identity=JSON.stringify(state?.identity||{}),panel=this.node('section',undefined,'savings-followthrough');panel.setAttribute('aria-label','继续省钱分析');
    const title=this.node('p','接下来，你可以','savings-next-title'),actions=this.node('div',undefined,'savings-next-actions');
    const scope=this.node('p',`${context.start} — ${context.end}`+(context.categories.length?' · '+context.categories.join('、'):''),'savings-scope');
    const detail=this.node('div',undefined,'savings-detail');detail.setAttribute('aria-live','polite');
    const valid=()=>{if(Date.parse(context.expires)<=Date.now()){detail.replaceChildren(this.node('p','这次分析已过期，请重新分析后继续。','savings-note'));return false;}return true;};
    if(context.count){
      actions.append(this.button('查看相关消费',()=>{if(!valid())return;act(async()=>{detail.replaceChildren(this.node('p','正在核对本次分析的消费记录…','savings-note'));try{const r=await api('savings/transactions',{context_id:context.id});this.transactions(r.savings_transactions,detail);}catch(e){detail.replaceChildren(this.node('p',e.message,'savings-note'));}});},identity));
      if(context.subscription_hint!==false)actions.append(this.button('核对重复订阅',()=>{if(!valid())return;act(async()=>{await handleResult(await api('savings/subscriptions',{context_id:context.id}));});},identity));
    }
    actions.append(this.button('设置消费提醒',()=>{if(valid())this.reminderForm(context,detail,identity);},identity));
    panel.append(title,scope,actions,detail);const before=host.querySelector('.bill-chart-card,.reply-tools,.answer-related');if(before)host.insertBefore(panel,before);else host.append(panel);
  },
  transactions(data,slot){
    slot.replaceChildren();if(!data)return;
    slot.append(this.node('p',`${data.start} — ${data.end}`,'savings-scope'));
    for(const row of data.rows){const item=this.node('article',undefined,'savings-expense-row'),info=this.node('div');info.append(this.node('strong',row.name),this.node('small',row.at.slice(0,10)+' · '+row.category));item.append(info,this.node('strong','−'+yuan(Math.abs(row.amount))));slot.append(item);}
    if(!data.rows.length)slot.append(this.node('p','相关记录已不存在，或本次范围内没有消费。'));
    slot.append(this.node('p',data.note,'savings-note'));
  },
  reminderForm(context,slot,identity){
    slot.replaceChildren();const form=this.node('form',undefined,'savings-reminder-form');
    form.append(this.node('p','沿用分析范围，确认统计方式和提醒金额；在页面更新状态时检查。'+(context.analysis_exclusion?'临时剔除不影响提醒，提醒仍统计真实已记录消费。':''),'savings-note'));
    const label=this.node('label','提醒范围'),select=this.node('select');select.name='category';select.setAttribute('aria-label','消费提醒范围');
    for(const [value,text]of [['',context.categories.length?context.categories.join('、'):'本期全部消费'],...context.available_categories.map(c=>[c,c])]){const option=this.node('option',text);option.value=value;select.append(option);}label.append(select);form.append(label);
    const days=Math.round((Date.parse(context.end)-Date.parse(context.start))/86400000)+1,modeLabel=this.node('label','统计方式'),mode=this.node('select');mode.name='mode';mode.setAttribute('aria-label','消费提醒统计方式');
    for(const [value,text]of [['rolling',`沿用近${days}天，持续更新`],['monthly','每个自然月，持续更新'],['fixed','仅本次分析的起止日期']]){const option=this.node('option',text);option.value=value;mode.append(option);}mode.value=context.start.endsWith('-01')&&context.start.slice(0,7)===context.end.slice(0,7)?'monthly':'rolling';modeLabel.append(mode);form.append(modeLabel);
    const amountLabel=this.node('label','累计消费达到（元）'),input=this.node('input');input.name='amount';input.inputMode='decimal';input.required=true;input.placeholder='填写你希望提醒的金额';input.setAttribute('aria-label','消费提醒金额');amountLabel.append(input);form.append(amountLabel);
    const submit=this.node('button','确认保存提醒','primary');submit.type='submit';const error=this.node('p',undefined,'savings-note');error.setAttribute('role','alert');form.append(submit,error);
    form.onsubmit=e=>{e.preventDefault();if(!this.allowed(identity))return;let limit;try{limit=BankTransfer.amount(input.value.trim());}catch(e){error.textContent=e.message;return;}
      const body={context_id:context.id,category:select.value,mode:mode.value,limit_fen:limit,confirmed:true};
      act(async()=>{submit.disabled=true;try{const r=await api('savings/reminder',body);const item=r.spending_reminder;this.seen.add(item.id+':'+item.start+':'+item.end+':'+item.total_fen);slot.replaceChildren();this.reminderCard(item,slot,identity);await refresh();}catch(e){error.textContent=e.message;submit.disabled=false;}});
    };slot.append(form);input.focus();
  },
  reminderCard(item,host,identity){
    this.seen.add(item.id+':'+item.start+':'+item.end+':'+item.total_fen);
    const card=this.node('section',undefined,'spending-reminder-card');card.append(this.node('strong',item.triggered?'消费提醒 · 已达到提醒金额':'消费提醒 · 已保存'),this.node('p',`${item.start} — ${item.end} · ${item.categories.length?item.categories.join('、'):'全部消费'}`,'savings-scope'),this.node('p',`已记录 ${yuan(item.total_fen)} / 提醒金额 ${yuan(item.limit_fen)}`));
    if(item.triggered)card.classList.add('is-warning');
    const note=this.node('p',item.period_ended?'这个期间已结束，当前提醒只核对既有记录。':(item.mode==='rolling'?`按最近${item.days}天持续统计。`:item.mode==='monthly'?'按自然月持续统计。':'')+'网站打开并更新状态时检查；不发送短信，不会自动扣款。','savings-note');card.append(note);
    const close=this.button('关闭这项提醒',()=>act(async()=>{await api('savings/reminder/disable',{id:item.id,confirmed:true});close.disabled=true;close.textContent='已关闭';card.firstElementChild.textContent='消费提醒 · 已关闭';note.textContent='这项提醒不会继续检查。';card.classList.remove('is-warning');await refresh();}),identity);card.append(close);host.append(card);
  },
  subscriptions(data,host){
    if(!data||!host||moneyHidden)return;
    const section=this.node('section',undefined,'savings-subscription-result');section.append(this.node('p',`核对范围 ${data.start} — ${data.end}`,'savings-scope'));
    for(const row of data.candidates){const item=this.node('article',undefined,'savings-expense-row'),info=this.node('div');info.append(this.node('strong',row.name),this.node('small',`${row.months} 个有记录月份 · ${row.occurrences} 笔 · 每笔 ${yuan(row.minimum)}${row.maximum!==row.minimum?' 至 '+yuan(row.maximum):''}`));item.append(info);section.append(item);}
    if(!data.candidates.length)section.append(this.node('p','没有找到本次范围相关的跨月近似金额候选；记录不足时也可能无法识别。','savings-note'));
    section.append(this.node('p',data.note,'savings-note'));
    const identity=JSON.stringify(state?.identity||{});
    if(typeof SubscriptionChat==='undefined'){
      for(const sub of data.subscriptions){const row=this.node('article',undefined,'savings-expense-row'),info=this.node('div');info.append(this.node('strong',sub.name),this.node('small',sub.status==='active'?`${yuan(sub.amount)} · 下次 ${sub.next_due}`:'已取消'));row.append(info);if(sub.status==='active')row.append(this.button('申请取消',()=>chat('规则：取消'+sub.name+'订阅',{preserveDraft:true}),identity));section.append(row);}
      if(data.subscriptions.length)section.append(this.node('p','申请取消只生成待确认方案，仍需你再次核对。','savings-note'));
    }
    host.querySelectorAll('.answer-related').forEach(n=>n.remove());host.append(section);
  },
  updates(){
    const identity=JSON.stringify(state?.identity||{});
    if(this.identity!==null&&this.identity!==identity){this.seen.clear();document.querySelectorAll('.savings-followthrough,.savings-subscription-result,.spending-reminder-card').forEach(n=>n.remove());}this.identity=identity;
    if(moneyHidden){document.querySelectorAll('.savings-followthrough,.savings-subscription-result,.spending-reminder-card').forEach(n=>n.remove());return;}
    if(busy){clearTimeout(this.updateTimer);this.updateTimer=setTimeout(()=>this.updates(),400);return;}
    for(const item of state?.spending_reminders||[]){const key=item.id+':'+item.start+':'+item.end+':'+item.total_fen;if(!item.triggered||this.seen.has(key))continue;this.seen.add(key);message('你设置的消费提醒已达到金额，可核对记录或关闭提醒。','assistant',{spending_reminder_list:[]});this.reminderCard(item,$('#messages').lastElementChild,identity);}
  }
};
const resultBeforeSavings=handleResult;
handleResult=async function(result){await resultBeforeSavings(result);const host=$('#messages').lastElementChild;SavingsActions.render(result.savings_followup,host);SavingsActions.subscriptions(result.savings_subscriptions,host);if(Array.isArray(result.spending_reminder_list)){if(!result.spending_reminder_list.length)host?.append(SavingsActions.node('p','当前会话没有有效消费提醒。','savings-note'));for(const item of result.spending_reminder_list)SavingsActions.reminderCard(item,host,JSON.stringify(state?.identity||{}));}};
document.addEventListener('bank-state',()=>SavingsActions.updates());
document.addEventListener('click',event=>{if(moneyHidden&&event.target.closest?.('#privacy-toggle'))SavingsActions.updates();});
if(typeof module!=='undefined')module.exports=SavingsActions;

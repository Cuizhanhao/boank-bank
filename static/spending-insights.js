'use strict';
const SpendingInsights={
  generation:0,identity:null,
  node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;},
  button(label,ref,description,identity,generation){
    const b=this.node('button',label,'text-button');b.type='button';
    b.onclick=()=>{if(busy)return;if(moneyHidden)return toast('请先显示金额。');if(identity!==JSON.stringify(state?.identity||{}))return toast('账户已变化，请重新查询。');if(generation!==this.generation)return toast('分析范围已更新，请使用最新回复中的记录。');
      chat('分析时排除 '+ref,{preserveDraft:true,displayText:'只在分析中剔除 '+description+'，重新分析。'});
    };return b;
  },
  render(result,host){
    if(result.bill_display==='records')return;
    if(!host||moneyHidden)return;
    const info=result.spending_insights||result.report?.spending_insights,view=result.analysis_view||result.report?.analysis_view;
    const identity=JSON.stringify(state?.identity||{});
    if(Array.isArray(result.bill_exclusion_choices)&&result.bill_exclusion_choices.length){
      const group=this.node('div',undefined,'spending-exclusion-choices');group.setAttribute('aria-label','选择临时剔除的消费');
      for(const item of result.bill_exclusion_choices){if(!/^E-[a-f0-9]{12}$/.test(item.ref))continue;group.append(this.button(item.label,item.ref,item.label,identity,this.generation));}host.append(group);
    }
    if(!info||host.querySelector('.spending-insight-evidence'))return;
    const generation=++this.generation;
    if(view?.kind==='exclusion'&&Number.isSafeInteger(view.baseline_expense_fen)&&Number.isSafeInteger(view.adjusted_expense_fen)){const card=this.node('section',undefined,'spending-whatif');card.setAttribute('aria-label','临时分析口径');
      card.append(this.node('strong',view.excluded?.length?'已临时剔除消费':'已恢复不剔除的分析口径'),this.node('p',`原范围 ${yuan(view.baseline_expense_fen)} → 本次分析 ${yuan(view.adjusted_expense_fen)}`));
      for(const r of view.excluded||[])card.append(this.node('p',`${r.date} · ${r.merchant} · ${yuan(r.amount_fen)}`,'spending-insight-note'));
      card.append(this.node('p','仅改变分析口径，实际账本没有删除、退款或改账。订阅与消费提醒仍核对真实记录。','spending-insight-note'));
      if(view.excluded?.length){const restore=this.node('button','恢复原始口径','text-button');restore.type='button';restore.onclick=()=>{if(!busy&&!moneyHidden&&generation===this.generation&&identity===JSON.stringify(state?.identity||{}))chat('恢复原始口径',{preserveDraft:true});};card.append(restore);}
      host.insertBefore(card,host.querySelector('.savings-followthrough,.bill-chart-card,.reply-tools')||null);
    }
    const details=this.node('details',undefined,'spending-insight-evidence');details.append(this.node('summary',`消费洞察依据 · ${info.merchant_count} 个商户 · ${info.count} 笔`));
    const coverage=info.coverage;details.append(this.node('p',`原账本有记录 ${coverage.current.days_with_records} 天，范围共 ${coverage.current.calendar_days} 天；前期有记录 ${coverage.previous.days_with_records} 天。数据完整性未经确认，有记录天数不是完整率。`,'spending-insight-note'));
    const c=info.comparison;details.append(this.node('p',`可比范围：${c.start} — ${c.end}（${c.previous_days}天）；本期 ${c.current_days} 天。${c.has_records?'仅比较已记录消费。':'缺少前期记录，不计算增长比例。'}`,'spending-insight-note'));
    for(const m of info.merchants){const row=this.node('div',undefined,'spending-merchant');row.append(this.node('strong',m.merchant),this.node('span',`${m.count} 笔 · ${m.active_days} 个消费日 · ${yuan(m.amount_fen)}`));details.append(row);}
    const purchases=this.node('details');purchases.append(this.node('summary','核对较大消费，或临时剔除重算'));
    for(const r of info.largest_purchases){const row=this.node('div',undefined,'spending-merchant'),text=this.node('div');text.append(this.node('strong',r.merchant),this.node('small',`${r.date} · ${yuan(r.amount_fen)} · 占本期 ${r.share_percent}%`));row.append(text,this.button('临时剔除',r.ref,r.date+' '+r.merchant+' '+yuan(r.amount_fen),identity,generation));purchases.append(row);}
    purchases.append(this.node('p','仅出现一笔不等于一次性消费；需结合用途核对。','spending-insight-note'));details.append(purchases);
    host.insertBefore(details,host.querySelector('.reply-tools,.answer-related')||null);
  }
};
const handleBeforeSpendingInsights=handleResult;
handleResult=async function(result){await handleBeforeSpendingInsights(result);SpendingInsights.render(result,$('#messages').lastElementChild);};
document.addEventListener('bank-state',()=>{const identity=JSON.stringify(state?.identity||{});const changed=SpendingInsights.identity!==null&&SpendingInsights.identity!==identity;SpendingInsights.identity=identity;if(moneyHidden||changed)document.querySelectorAll('.spending-insight-evidence,.spending-whatif,.spending-exclusion-choices').forEach(n=>n.remove());});

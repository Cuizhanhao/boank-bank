'use strict';
// Read-only bill presentation. Queries remain server-side; no financial actions here.
const BillChat={
  node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;},
  button(label,action){const identity=JSON.stringify(state?.identity||{});const b=this.node('button',label,'secondary');b.type='button';b.onclick=()=>{if(busy)return;if(moneyHidden)return toast('请先显示金额。');if(identity!==JSON.stringify(state?.identity||{}))return toast('账户已变化，请重新查询。');action();};return b;},
  recentStart(today){const [y,m,d]=today.split('-').map(Number),last=new Date(Date.UTC(y,m-3,0)),start=new Date(Date.UTC(last.getUTCFullYear(),last.getUTCMonth(),Math.min(d,last.getUTCDate())));return start.toISOString().slice(0,10);},
  rows(report,direction){return report.transactions.filter(t=>direction==='income'?t.amount>0:direction==='outflow'?t.amount<0:true);},
  async open(start,end,review=false){
    if(moneyHidden)return toast('请先显示金额，再查看账单。');
    const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
    const result=await api('report',{start:start||this.recentStart(today),end:end||today});
    await handleResult({...result,bill_display:review?'review':'records',bill_review:review});
  },
  render(report,host,review=false,hasSavings=false,mode='analysis',direction='all'){
    if(!host||!report)return;
    host.querySelectorAll('.cashflow-next,.answer-related').forEach(n=>n.remove());
    const panel=this.node('section',undefined,'bills-chat-card');panel.setAttribute('aria-label','对话内账单');
    panel.append(this.node('p',`${report.start} 至 ${report.end}`,'bills-period'));
    if(mode==='records'){
      const totals=this.node('div',undefined,'bills-top');
      totals.append(this.node('span',`收入 ${yuan(this.rows(report,'income').reduce((s,t)=>s+t.amount,0))}`),this.node('span',`支出 ${yuan(-this.rows(report,'outflow').reduce((s,t)=>s+t.amount,0))}`));panel.append(totals);
      const tabs=this.node('div',undefined,'bills-actions');tabs.setAttribute('aria-label','收支筛选');
      const count=this.node('p',undefined,'bills-note'),list=this.node('div'),more=this.button('查看更多',()=>{limit+=10;draw();});
      let selected=['all','income','outflow'].includes(direction)?direction:'all',limit=10;
      const draw=()=>{const rows=this.rows(report,selected);count.textContent=`${rows.length} 笔 · 已显示 ${Math.min(rows.length,limit)} 笔`;list.replaceChildren();
        for(const row of rows.slice(0,limit)){const item=this.node('details',undefined,'bills-row'),line=this.node('summary'),info=this.node('span');info.append(this.node('span',row.name),this.node('small',`${row.at.slice(0,10)} · ${row.category||row.kind}`));line.append(info,this.node('strong',(row.amount>0?'+':'−')+yuan(Math.abs(row.amount))));item.append(line,this.node('p','流水编号：'+row.id));if(row.memo)item.append(this.node('p','备注：'+row.memo));list.append(item);}
        if(!rows.length)list.append(this.node('p','当前筛选没有交易记录。','muted'));more.hidden=rows.length<=limit;
        for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.dataset.direction===selected));};
      for(const [key,label]of [['all','全部'],['income','收入'],['outflow','支出']]){const b=this.button(label,()=>{selected=key;limit=10;draw();});b.dataset.direction=key;tabs.append(b);}
      panel.append(tabs,count,list,more);draw();
      panel.append(this.button('分析本期账单',()=>chat(`分析${report.start}到${report.end}的消费账单，说明主要消费依据，不要把必要开支当作浪费。`,{preserveDraft:true})));
      const dates=this.node('details');dates.append(this.node('summary','调整日期'));const form=this.node('form');form.innerHTML='<label>开始日期<input name="start" type="date" required></label><label>结束日期<input name="end" type="date" required></label><button class="secondary">查看账单</button>';form.elements.start.value=report.start;form.elements.end.value=report.end;form.onsubmit=e=>{e.preventDefault();if(!busy)act(()=>this.open(form.elements.start.value,form.elements.end.value));};dates.append(form);panel.append(dates,this.node('p','支出含转账和申购等出账；消费分析另按消费流水统计。仅展示本地已记录数据。','bills-note'));host.append(panel);return;
    }
    const summary=this.node('div',undefined,'bills-summary');summary.append(this.node('span','消费合计'),this.node('strong',yuan(report.expense)));
    summary.append(this.node('small',`${report.transactions.length} 笔流水 · ${report.anomalies.length} 笔规则提示`));panel.append(summary);
    const categories=Object.entries(report.categories||{}).sort((a,b)=>b[1]-a[1]);
    if(categories.length){const top=this.node('div',undefined,'bills-top');for(const [name,amount]of categories.slice(0,3))top.append(this.node('span',`${name} ${yuan(amount)}`));panel.append(top);}
    const details=this.node('details');details.open=review;details.append(this.node('summary',review?'需要核对的消费':'查看相关流水'));
    const filters=this.node('div',undefined,'bills-filters'),list=this.node('div'),more=this.button('再看5笔',()=>{limit+=5;renderRows();});
    const type=this.node('select');type.setAttribute('aria-label','流水范围');for(const [value,label]of [['expense','消费流水'],['all','全部流水'],['review','待核对消费'],...categories.map(([name])=>['category:'+name,name])]){const o=this.node('option',label);o.value=value;type.append(o);}type.value=review?'review':'expense';filters.append(type);
    let limit=5;
    const renderRows=()=>{list.replaceChildren();const rows=type.value==='review'?report.anomalies:type.value==='expense'?report.transactions.filter(t=>t.kind==='expense'):type.value.startsWith('category:')?report.transactions.filter(t=>t.kind==='expense'&&t.category===type.value.slice(9)):report.transactions;
      for(const row of rows.slice(0,limit)){const item=this.node('details',undefined,'bills-row');const line=this.node('summary');line.append(this.node('span',row.name),this.node('strong',(row.amount>0?'+':'−')+yuan(Math.abs(row.amount))));item.append(line,this.node('p',`${row.at.slice(0,10)} · ${row.category||row.kind}`),this.node('p','流水编号：'+row.id));if(row.memo)item.append(this.node('p','备注：'+row.memo));list.append(item);}
      if(!rows.length)list.append(this.node('p','当前范围没有匹配记录。','muted'));more.hidden=rows.length<=limit;
    };
    type.onchange=()=>{limit=5;renderRows();};renderRows();details.append(filters,list,more,this.node('p','大额消费仅按单笔≥¥3,000提示，不代表浪费或欺诈。','bills-note'));panel.append(details);
    const settings=this.node('details');settings.append(this.node('summary','日期与报告'));
    const form=this.node('form');form.innerHTML='<label>开始日期<input name="start" type="date" required></label><label>结束日期<input name="end" type="date" required></label><button class="secondary">更新账单</button>';
    form.elements.start.value=report.start;form.elements.end.value=report.end;form.onsubmit=e=>{e.preventDefault();if(!busy)act(()=>this.open(form.elements.start.value,form.elements.end.value));};settings.append(form);
    const months=this.node('div',undefined,'bills-top');for(const [month,amount]of Object.entries(report.monthly||{}))months.append(this.node('span',`${month} ${yuan(amount)}`));settings.append(months);
    if(report.comparison){const c=report.comparison;settings.append(this.node('p',c.has_records?`较 ${c.start} 至 ${c.end} 已记录消费差额 ${yuan(c.change)}。${c.note}`:c.note,'bills-note'));}
    settings.append(this.button('导出本期报告',()=>downloadJSON(report,'bank-report.json')),this.button('打印流水',()=>openStatement({start:report.start,end:report.end,direction:'all'})));panel.append(settings);
    const actions=this.node('div',undefined,'bills-actions');
    actions.append(this.button('看看哪里能省钱',()=>chat(`分析${report.start}到${report.end}的消费，提出两项节省建议并说明依据，不要把必要开支当作浪费。`,{preserveDraft:true})),this.button('检查订阅',()=>chat('规则：查询订阅',{preserveDraft:true})),this.button('安排理财',()=>chat('我要理财',{preserveDraft:true})));if(!hasSavings)panel.append(actions);
    panel.append(this.node('p','仅统计已记录数据；消费不含转账与理财申购。','bills-note'));host.append(panel);
  }
};
const viewBeforeBills=setView;
setView=async function(view){if(view!=='bills')return viewBeforeBills(view);return BillChat.open();};
const resultBeforeBills=handleResult;
handleResult=async function(result){
  // A report is attached once to its own reply, never on every account refresh.
  const billing=result.report||result.view==='bills';
  if(!billing)return resultBeforeBills(result);
  await viewBeforeBills('overview');openAssistant();
  await resultBeforeBills({...result,view:'overview',message:result.report?(result.bill_display==='records'?result.message:result.bill_review?'以下是这段时间需要核对的消费，可展开查看依据。':result.message||'账单已整理好，明细和日期筛选可以按需展开。'):result.message});
  const host=$('#messages').lastElementChild;
  if(result.report)BillChat.render(result.report,host,!!result.bill_review,!!result.savings_followup,result.bill_display||'analysis',result.bill_direction||'all');
  else{const b=BillChat.button('展开账单与明细',()=>act(()=>BillChat.open()));host?.append(b);}
  if(typeof followConversation==='function')followConversation(true);
  if(typeof requestAnimationFrame==='function')requestAnimationFrame(()=>host?.scrollIntoView({block:'start',behavior:'smooth'}));
};
let billIdentity=null;
document.addEventListener('bank-state',()=>{const identity=JSON.stringify(state?.identity||{});if(moneyHidden||(billIdentity!==null&&billIdentity!==identity))document.querySelectorAll('.bills-chat-card').forEach(n=>n.remove());billIdentity=identity;});

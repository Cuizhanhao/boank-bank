'use strict';
const BankInsights={
  identity:null,
  node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;},
  valid(identity,allowHidden=false){if(busy)return false;if(moneyHidden&&!allowHidden){toast('请先显示金额。');return false;}if(identity!==JSON.stringify(state?.identity||{})){toast('账户已变化，请重新查询。');return false;}return true;},
  amount(value){return /^0(?:\.0{1,2})?$/.test(value.trim())?0:BankTransfer.amount(value);},
  button(label,identity,run){const b=this.node('button',label,'secondary');b.type='button';b.onclick=()=>{if(this.valid(identity))return act(run);};return b;},
  card(host,title){const card=this.node('section',undefined,'insight-chat-card');card.append(this.node('strong',title));host.append(card);return card;},
  note(host,text){host.append(this.node('p',text,'insight-note'));},
  line(host,label,value){const p=this.node('p',undefined,'insight-line');p.append(this.node('span',label),this.node('b',value));host.append(p);},
  detail(host,title){const d=this.node('details');d.append(this.node('summary',title));host.append(d);return d;},
  finish(host){const b=this.node('button','完成，继续对话','text-button');b.type='button';b.onclick=()=>$('#chat-input').focus({preventScroll:true});host.append(b);},
  portfolio(data,host){
    if(!host||moneyHidden)return;const identity=JSON.stringify(state?.identity||{}),card=this.card(host,'持仓整体分析');
    this.line(card,'持仓本金',yuan(data.principal_fen));this.line(card,'当前可申请赎回',yuan(data.redeemable_now_fen));
    if(data.largest_position)this.note(card,`最大单项：${data.largest_position.name}，占 ${(data.largest_position.share_bps/100).toFixed(2)}%`);
    const distribution=this.detail(card,'风险分布与解锁安排');
    for(const r of data.risk_distribution){const row=this.node('div',undefined,'insight-risk-row');row.append(this.node('span',r.label));const progress=this.node('progress');progress.max=data.principal_fen||1;progress.value=r.amount_fen;progress.setAttribute('aria-label',r.label+'持仓本金占比');row.append(progress,this.node('span',yuan(r.amount_fen)));distribution.append(row);}
    for(const p of data.positions)this.note(distribution,`${p.name} · ${p.risk} · ${yuan(p.amount_fen)} · ${p.estimated_arrival_date?'最早模拟到账 '+p.estimated_arrival_date:'解锁资料待核对'}${data.funding?(p.meets_deadline?' · 满足所选日期':' · 不计入日期内可用持仓'):''}`);
    if(data.pending?.length){const d=this.detail(card,'本会话待结算赎回');for(const p of data.pending)this.note(d,`${p.name} ${yuan(p.amount_fen)} · ${p.due.slice(0,10)} · ${p.status}`);}
    if(data.funding){const f=data.funding;this.line(card,'已知预约转出',yuan(f.scheduled_outflow_fen));this.line(card,'预约后现金参考',yuan(f.cash_after_commitments_fen));this.line(card,'日期内可另行申请赎回',yuan(f.eligible_redemption_fen));this.line(card,'参考资金缺口',yuan(f.remaining_shortfall_fen));this.note(card,f.notice);}
    const formDetail=this.detail(card,'按用款日期测算');const form=this.node('form');
    const a=this.node('label','用款金额（元）'),amt=this.node('input');amt.type='number';amt.min='0';amt.step='.01';amt.required=true;amt.setAttribute('aria-label','持仓测算用款金额');if(data.funding)amt.value=String(data.funding.need_fen/100);a.append(amt);
    const l=this.node('label','用款日期'),day=this.node('input');day.type='date';day.required=true;day.setAttribute('aria-label','持仓测算用款日期');if(data.funding)day.value=data.funding.by_date;l.append(day);
    const submit=this.node('button','重新测算','secondary');submit.type='submit';const error=this.node('p',undefined,'insight-error');error.setAttribute('role','alert');form.append(a,l,submit,error);formDetail.append(form);
    form.onsubmit=e=>{e.preventDefault();if(!this.valid(identity))return;act(async()=>{try{await handleResult(await api('portfolio/analysis',{need_fen:this.amount(amt.value),by_date:day.value}));}catch(err){error.textContent=err.message;}});};
    card.append(this.button('查看持仓与赎回入口',identity,async()=>handleResult(await api('chat',{text:'规则：申请赎回'}))));this.note(card,data.notice);this.finish(card);
  },
  travel(data,host){
    if(!host||moneyHidden)return;const identity=JSON.stringify(state?.identity||{}),card=this.card(host,'旅行预算'),p=data.preferences;
    if(p.destination)this.note(card,'目的地：'+p.destination+(p.days?` · ${p.days}天`:''));
    if(data.funding){const f=data.funding;this.line(card,'旅行预算',yuan(f.travel_budget_fen));this.line(card,'生活费预留',yuan(f.reserve_fen));this.line(card,'已知预约转出',yuan(f.scheduled_outflow_fen));this.line(card,f.shortfall_fen?'参考缺口':'安排后参考剩余',yuan(f.shortfall_fen||f.remaining_fen));
      const allocation=this.detail(card,'查看示例预算分配');for(const r of data.allocation)this.line(allocation,`${r.label} ${r.percent}%`,yuan(r.amount_fen));
    }
    const edit=this.detail(card,data.question?'补充这项条件':'调整旅行条件');if(data.question)edit.open=true;const form=this.node('form');const fields={};
    const configs=[['budget_fen','旅行预算（元）','number'],['reserve_fen','生活费预留（元）','number'],['departure','出发日期','date'],['days','行程天数','number'],['destination','目的地','text']];
    for(const [key,label,type]of configs){if(data.question&&key!==data.question)continue;const l=this.node('label',label),input=this.node('input');input.type=type;input.setAttribute('aria-label',label);if(type==='number'){input.min=key==='days'?'1':'0';input.step=key==='days'?'1':'.01';}if(p[key]!==undefined)input.value=String(key.endsWith('_fen')?p[key]/100:p[key]);fields[key]=input;l.append(input);form.append(l);}
    if(!data.question){const ratios=this.detail(form,'调整五项分配比例（合计100%）');for(const r of data.allocation){const l=this.node('label',r.label+'占比（%）'),i=this.node('input');i.type='number';i.min='0';i.max='100';i.step='1';i.value=String(r.percent);i.setAttribute('aria-label',r.label+'预算占比');fields['ratio:'+r.label]=i;l.append(i);ratios.append(l);}}
    const submit=this.node('button',data.question?'继续测算':'更新预算','secondary');submit.type='submit';const error=this.node('p',undefined,'insight-error');error.setAttribute('role','alert');form.append(submit,error);edit.append(form);
    form.onsubmit=e=>{e.preventDefault();if(!this.valid(identity))return;const patch={};try{for(const [key,input]of Object.entries(fields)){if(!input.value.trim())continue;if(key.startsWith('ratio:')){patch.split_percent??={};patch.split_percent[key.slice(6)]=Number(input.value);}else patch[key]=key.endsWith('_fen')?this.amount(input.value):key==='days'?Number(input.value):input.value;}act(async()=>{try{await handleResult(await api('travel/budget',{patch}));}catch(err){error.textContent=err.message;}});}catch(err){error.textContent=err.message;}};
    this.note(card,data.notice);card.append(this.button('核对订阅支出',identity,async()=>handleResult(await api('chat',{text:'规则：查询订阅'}))));this.finish(card);
  },
  privacy(data,host){
    if(!host)return;const identity=JSON.stringify(state?.identity||{}),card=this.card(host,'模型数据使用设置');this.note(card,'当前模式：'+data.label);
    const form=this.node('form'),l=this.node('label','数据使用模式'),select=this.node('select');select.setAttribute('aria-label','模型数据使用模式');
    for(const [v,name]of [['local','仅本地：不调用模型'],['summary','仅汇总：问题与汇总事实'],['details','必要明细：工具事实与有限上下文']]){const o=this.node('option',name);o.value=v;select.append(o);}select.value=data.mode;l.append(select);form.append(l);this.note(form,data.notice);
    const consentLabel=this.node('label',undefined,'insight-consent'),consent=this.node('input');consent.type='checkbox';consent.required=true;consent.setAttribute('aria-label','确认本会话数据使用范围');consentLabel.append(consent,this.node('span','我已核对，确认对后续请求使用所选范围'));form.append(consentLabel);
    const save=this.node('button','保存本会话设置','secondary');save.type='submit';const error=this.node('p',undefined,'insight-error');error.setAttribute('role','alert');form.append(save,error);card.append(form);
    form.onsubmit=e=>{e.preventDefault();if(!this.valid(identity,true)||!consent.checked)return;act(async()=>{try{await handleResult(await api('privacy/settings',{mode:select.value,confirmed:true}));}catch(err){error.textContent=err.message;}});};
    const history=this.detail(card,'最近模型请求记录');if(!data.usage.length)this.note(history,'本会话暂无模型请求元数据。');for(const u of data.usage)this.usageLine(history,u);this.finish(card);
  },
  usageLine(host,u){this.note(host,`${u.at.slice(0,19).replace('T',' ')} · ${u.label} · ${u.destination||u.provider} · ${u.model}`);this.note(host,`发送内容：${u.included.join('、')}；工具字段：${Object.entries(u.fact_fields||{}).map(([t,fs])=>t+'('+fs.join(', ')+')').join('；')||'无工具观察事实'}。${u.status}`);},
  usage(data,host){if(!host||!data?.requests?.length)return;const d=this.detail(host,'本次模型数据使用');d.className='insight-usage';this.note(d,data.note);for(const r of data.requests)this.usageLine(d,r);},
  privacyChange(){const key=JSON.stringify(state?.identity||{});if((this.identity!==null&&this.identity!==key)||moneyHidden)document.querySelectorAll('.insight-chat-card,.insight-usage').forEach(n=>n.remove());this.identity=key;}
};
const beforeBankInsights=handleResult;
handleResult=async function(result){await beforeBankInsights(result);const host=$('#messages').lastElementChild;if(result.portfolio_analysis)BankInsights.portfolio(result.portfolio_analysis,host);if(result.travel_budget)BankInsights.travel(result.travel_budget,host);if(result.model_privacy)BankInsights.privacy(result.model_privacy,host);BankInsights.usage(result.model_data_usage,host);if(typeof followConversation==='function')followConversation();};
document.addEventListener('bank-state',()=>BankInsights.privacyChange());
document.addEventListener('click',e=>{if(moneyHidden&&e.target.closest?.('#privacy-toggle'))BankInsights.privacyChange();});
document.addEventListener('DOMContentLoaded',()=>{
  const menu=document.querySelector('.conversation-menu-items');if(!menu)return;
  for(const [label,text]of [['数据使用与隐私','数据使用设置']]){const b=BankInsights.node('button',label);b.type='button';b.onclick=()=>{if(busy)return;menu.closest('details').open=false;act(async()=>handleResult(await api('chat',{text})));};menu.append(b);}
});

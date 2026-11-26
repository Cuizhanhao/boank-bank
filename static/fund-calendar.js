'use strict';
const BankFunds={
  last:null,identity:null,
  node(...a){return BankInsights.node(...a);},
  button(text,run){return BankInsights.button(text,JSON.stringify(state?.identity||{}),run);},
  note(host,text){BankInsights.note(host,text);},
  card(host,title,cls){document.querySelectorAll('.'+cls).forEach(n=>n.remove());const card=BankInsights.card(host,title);card.classList.add(cls);return card;},
  async calendar(query={}){await handleResult(await api('calendar/query',query));},
  async tracking(job_id){await handleResult(await api('redemption/tracking',job_id?{job_id}:{}));},
  arrangement(data,host){
    if(!host||moneyHidden)return;const card=this.card(host,'本次资金安排','fund-arrangement-card');
    const goal=data.goal||{};BankInsights.line(card,'当前可用现金',yuan(data.available_fen));
    if(Number.isSafeInteger(goal.need_fen))BankInsights.line(card,'本次用款'+(goal.by_date?' · '+goal.by_date:''),yuan(goal.need_fen));
    if(Number.isSafeInteger(goal.reserve_fen))BankInsights.line(card,'另外保留备用金',yuan(goal.reserve_fen));
    if(goal.protect_term)this.note(card,'按你的条件：保留最低持有期不少于30天的产品。');
    if(Number.isSafeInteger(data.gap_fen)){BankInsights.line(card,'不依赖预计收入的缺口',yuan(data.gap_fen));if(data.reference_gap_fen!==data.gap_fen)this.note(card,'含预计收入的参考缺口 '+yuan(data.reference_gap_fen)+'；预计收入尚未到账。');}
    if(data.missing?.[0]==='already_planned'){for(const m of data.matching_events||[])this.note(card,m.date+' · '+m.name+' · '+yuan(m.amount_fen));
      if(data.matching_events?.length)card.append(this.button('是，已包含在日历中',async()=>handleResult(await api('calendar/arrangement',{already_planned:true}))));
      card.append(this.button('这是另外一笔用款',async()=>handleResult(await api('calendar/arrangement',{already_planned:false}))));
    }else if(data.missing?.length){const key=data.missing[0],labels={need_fen:'本次用款金额（元）',reserve_fen:'另外保留的备用金（元）',by_date:'具体用款日期'},form=this.node('form'),input=this.field(form,labels[key],key==='by_date'?'date':'number');input.required=true;if(key!=='by_date'){input.min=key==='reserve_fen'?'0':'.01';input.step='.01';}
      this.wire(form,'补充并继续分析',async()=>{const text=key==='by_date'?input.value:key==='reserve_fen'?'另外保留'+input.value+'元备用金':'本次用款'+input.value+'元';await handleResult(await api('chat',{text}));});card.append(form);
    }
    for(const [index,o]of (data.options||[]).entries()){const row=this.node('article',undefined,'fund-event');row.append(this.node('strong','方案'+(index+1)+' · '+o.name));BankInsights.line(row,'备选赎回本金',yuan(o.amount_fen));this.note(row,'预计 '+o.estimated_at.slice(0,19).replace('T',' ')+' 到账 · '+o.label);this.note(row,o.fee_note);row.append(this.button('选择方案'+(index+1)+'，核对赎回',async()=>handleResult(await api('calendar/propose',{revision:data.revision,option_id:o.id,confirmed:true}))));card.append(row);}
    if(data.proposal_status==='pending'){this.note(card,'已有待确认方案；条件变化时请先处理原方案。');card.append(this.button('继续核对原方案',async()=>handleResult(await api('calendar/propose',{revision:data.revision,option_id:'current',confirmed:true}))));}
    if(data.proposal_status==='executed'){this.note(card,'原赎回已受理；受理不等于到账，不重复赎回。');card.append(this.button('核对原赎回到账',async()=>handleResult(await api('calendar/propose',{revision:data.revision,option_id:'current',confirmed:true}))));}
    const evidence=BankInsights.detail(card,'查看持仓与时间依据');for(const c of data.candidates||[])this.note(evidence,c.name+' · 持仓本金 '+yuan(c.amount_fen)+' · '+(c.estimated_at?'预计 '+c.estimated_at.slice(0,10):'到账规则待核对')+(c.reasons.length?' · '+c.reasons.join('；'):''));
    this.note(card,data.notice);card.append(this.button('重新核对资金安排',async()=>handleResult(await api('calendar/arrangement',{}))));BankInsights.finish(card);
  },
  shortDate(value){const match=/^\d{4}-(\d{2})-(\d{2})$/.exec(value||'');return match?Number(match[1])+'月'+Number(match[2])+'日':String(value||'');},
  calendarMoney(value){return value<0?'−'+yuan(-value):yuan(value);},
  axisMoney(fen,range=Infinity){const value=fen/100,abs=Math.abs(value);return (value<0?'−':'')+'¥'+(abs>=10000&&range>=100000?(abs/10000).toLocaleString('zh-CN',{maximumFractionDigits:2})+'万':abs.toLocaleString('zh-CN',{maximumFractionDigits:2}));},
  chart(data){
    const points=data.points;if(!Array.isArray(points)||!points.length||points.some(p=>!Number.isSafeInteger(p.conservative_fen)||!Number.isSafeInteger(p.reference_fen)))return this.node('p','图表数据待核对。');
    const values=points.flatMap(p=>[p.conservative_fen,p.reference_fen]),min=Math.min(...values),max=Math.max(...values),padding=Math.max((max-min)*.16,Math.abs(max)*.00001,100),lo=min-padding,hi=max+padding,span=hi-lo;
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 640 170');svg.setAttribute('role','img');svg.setAttribute('aria-label','未来资金走势：实线为保守测算，虚线为含预计收入的参考情景，纵轴自适应');
    const el=(tag,attrs,text)=>{const n=document.createElementNS(svg.namespaceURI,tag);for(const [k,v]of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;return n;};
    const x=i=>78+i*544/Math.max(1,points.length-1),y=value=>22+(hi-value)/span*105;
    for(const value of (max-min>padding?[max,(max+min)/2,min]:[hi,(hi+lo)/2,lo]).filter((v,i,a)=>a.indexOf(v)===i)){const line=el('line',{x1:78,x2:622,y1:y(value),y2:y(value),stroke:'#e8e8e8','stroke-dasharray':'3 5'});svg.append(line,el('text',{x:67,y:y(value)+4,'text-anchor':'end',fill:'#858585','font-size':10},this.axisMoney(value,span)));}
    if(min<=0&&max>=0)svg.append(el('line',{x1:78,x2:622,y1:y(0),y2:y(0),stroke:'#b87924','stroke-dasharray':'3 4'}));
    for(const [key,dashed]of [['reference_fen',true],['conservative_fen',false]]){const line=el('path',{d:points.map((p,i)=>(i?'L':'M')+x(i).toFixed(2)+' '+y(p[key]).toFixed(2)).join(' '),fill:'none',stroke:dashed?'#9c9c9c':'#262626','stroke-width':dashed?1.8:2.4,'stroke-linecap':'round','stroke-linejoin':'round'});if(dashed)line.setAttribute('stroke-dasharray','5 5');svg.append(line);}
    for(const index of [...new Set([0,Math.floor((points.length-1)/2),points.length-1])]){const p=points[index];svg.append(el('text',{x:x(index),y:156,'text-anchor':index===0?'start':index===points.length-1?'end':'middle',fill:'#858585','font-size':10},this.shortDate(p.date)));}
    const last=points[points.length-1],dot=el('circle',{cx:x(points.length-1),cy:y(last.conservative_fen),r:3.6,fill:'#262626',stroke:'#fff','stroke-width':2});dot.append(el('title',{},last.date+' · 保守 '+yuan(last.conservative_fen)+' · 含预计收入 '+yuan(last.reference_fen)));svg.append(dot);return svg;
  },
  field(form,label,type='text'){const l=this.node('label',label),i=this.node(type==='select'?'select':'input');if(type!=='select')i.type=type;i.setAttribute('aria-label',label);l.append(i);form.append(l);return i;},
  options(select,values){for(const [v,t]of values){const o=this.node('option',t);o.value=v;select.append(o);}},
  wire(form,label,run){const submit=this.node('button',label,'secondary'),err=this.node('p',undefined,'insight-error');submit.type='submit';err.setAttribute('role','alert');form.append(submit,err);const identity=JSON.stringify(state?.identity||{});form.onsubmit=e=>{e.preventDefault();if(!BankInsights.valid(identity))return;act(async()=>{try{await run();}catch(error){err.textContent=error.message;}});};},
  calendarCard(data,host){
    if(!host||moneyHidden)return;document.querySelectorAll('.fund-question-card,.fund-duplicates-card,.fund-delay-card').forEach(n=>n.remove());this.last=data;this.identity=JSON.stringify(state?.identity||{});
    const card=this.card(host,'未来资金日历','fund-calendar-card');card.setAttribute('aria-label','未来资金日历');
    const toolbar=this.node('div',undefined,'fund-calendar-toolbar'),period=this.node('span',this.shortDate(data.start)+' — '+this.shortDate(data.end),'fund-calendar-period'),ranges=this.node('div',undefined,'fund-calendar-ranges');ranges.setAttribute('aria-label','日历时间范围');
    for(const days of [7,30,90]){const b=this.button(days+'天',()=>this.calendar({...data.query,days}));b.setAttribute('aria-pressed',String(data.days===days));ranges.append(b);}toolbar.append(period,ranges);card.append(toolbar);
    const stats=this.node('div',undefined,'fund-calendar-stats');
    for(const [label,value,note]of [['当前可用现金',data.starting_fen,'已扣除现有预留'],['保守测算最低余额',data.minimum_fen,'未来'+data.days+'天 · 不计预计收入']]){const tile=this.node('div',undefined,'fund-calendar-stat'+(value<0?' is-warning':''));tile.append(this.node('span',label),this.node('strong',this.calendarMoney(value)),this.node('small',note));stats.append(tile);}card.append(stats);
    if(data.first_gap_date){const warning=this.node('div',undefined,'fund-calendar-warning');warning.setAttribute('role','note');warning.append(this.node('strong',this.shortDate(data.first_gap_date)+'起可能出现资金缺口'),this.node('span','先核对用款与到账安排，预计收入尚未算作现金。'));card.append(warning);}
    const chart=this.node('section',undefined,'fund-calendar-chart'),chartHead=this.node('div',undefined,'fund-calendar-chart-head');chartHead.append(this.node('strong','可用资金走势'),this.node('span','纵轴自适应'));chart.append(chartHead,this.chart(data));
    const legend=this.node('div',undefined,'fund-calendar-legend');legend.append(this.node('span','保守测算','fund-legend-solid'),this.node('span','含预计收入','fund-legend-dashed'));chart.append(legend);card.append(chart);
    if(data.scenario)this.note(card,'情景测算 · 未修改日历计划或银行任务。');
    if(data.funding){const f=data.funding,check=this.node('div',undefined,'fund-calendar-check');check.append(this.node('div',this.shortDate(f.date)+'用款 '+yuan(f.need_fen)),this.node('strong','保守缺口 '+yuan(f.conservative_shortfall_fen),f.conservative_shortfall_fen>0?'fund-warning':''));card.append(check);
      if(f.reference_shortfall_fen!==f.conservative_shortfall_fen)this.note(card,'含此前预计收入的参考缺口 '+yuan(f.reference_shortfall_fen)+'；不是当前可用现金。');
      if(f.same_day_expected_fen){const caution=this.node('p','同日预计收入 '+yuan(f.same_day_expected_fen)+' 未当作付款前可用现金。','fund-warning');card.append(caution);}}
    const actions=this.node('div',undefined,'fund-calendar-actions');actions.append(this.button('检查赎回安排',async()=>handleResult(await api('redemption/preview',{context_id:data.context_id}))),this.button('跟踪赎回到账',()=>this.tracking()));card.append(actions);
    const timeline=this.node('section',undefined,'fund-calendar-timeline'),head=this.node('div',undefined,'fund-calendar-timeline-head');head.append(this.node('strong','收支事项'),this.node('span',data.events.length+'项','fund-calendar-count'));timeline.append(head);
    const filter=this.field(timeline,'查看哪天','select');filter.parentNode?.classList.add('fund-calendar-filter');this.options(filter,[['','全部日期'],...[...new Set(data.events.map(e=>e.date))].map(d=>[d,this.shortDate(d)])]);
    const list=this.node('div'),more=this.button('',()=>{expanded=!expanded;render();});more.classList.add('fund-calendar-more');timeline.append(list,more);let expanded=false;
    const states={scheduled:'已授权预约',processing:'赎回处理中',planned:'用户计划 · 未付款',reserved:'已预留',waiting:'待预留',blocked:'受阻 · 需核对',overdue:'已超时',unknown:'结果待核实',estimated:'协议预计',hypothetical:'额外用款假设',completed:'记账待核实'};
    const render=()=>{list.replaceChildren();const events=data.events.filter(e=>!filter.value||e.date===filter.value),visible=expanded?events:events.slice(0,3);let previousDate=null;
      for(const e of visible){if(e.date!==previousDate){list.append(this.node('div',this.shortDate(e.date),'fund-calendar-day'));previousDate=e.date;}
        const row=this.node('article',undefined,'fund-calendar-item'),main=this.node('div',undefined,'fund-calendar-item-main'),info=this.node('div',undefined,'fund-calendar-item-info'),amount=this.node('strong',(e.direction==='expense'?'−':'+')+yuan(e.amount_fen),'fund-calendar-item-amount');
        info.append(this.node('strong',e.name),this.node('span',(e.direction==='expense'?'计划支出':'预计收入')+' · '+(states[e.state]||e.state),'fund-calendar-item-state'+(['blocked','overdue','unknown'].includes(e.state)?' is-warning':'')));main.append(info,amount);row.append(main);
        if(!e.counted)this.note(row,e.covered_by_schedule?'由关联预约或实际记账覆盖，不重复计算。':e.state==='reserved'?'已从可用余额预留，不再次扣减。':'本项未计入本次余额变化，请核对实际状态。');
        const tools=this.node('div',undefined,'fund-calendar-item-tools');
        if(e.job_id){tools.append(this.button('核对到账状态',()=>this.tracking(e.job_id)));if(e.state==='processing')tools.append(this.button('假设晚2天到账',()=>this.calendar({...data.query,delay_job_id:e.job_id,delay_days:2})));}
        if(e.source==='user_plan'&&e.direction==='expense')tools.append(this.button('检查这笔用款',()=>this.calendar({target_id:e.id})));
        if(e.source==='user_plan'&&e.owned){const del=BankInsights.detail(tools,'取消这条日历计划');this.note(del,'仅移除日历事项，不撤销预约，不付款或退款。');del.append(this.button('确认取消日历计划',async()=>handleResult(await api('calendar/cancel-plan',{id:e.id,revision:e.revision,confirmed:true}))));}
        if(tools.children.length)row.append(tools);list.append(row);
      }
      if(!events.length){const empty=this.node('div',undefined,'fund-calendar-empty');empty.append(this.node('strong','暂无已列入事项'),this.node('span','可以添加收支计划；这不代表没有其他支出。'));list.append(empty);}
      more.hidden=events.length<=3;more.textContent=expanded?'收起事项':'展开其余'+(events.length-3)+'项';
    };filter.onchange=()=>{expanded=false;render();};render();card.append(timeline);
    const manage=BankInsights.detail(card,'管理计划与用款测算');manage.classList.add('fund-calendar-manage');this.planForm(manage,data);this.checkForm(manage,data);
    const evidence=BankInsights.detail(card,'测算口径与每日依据');evidence.classList.add('fund-calendar-evidence');this.note(evidence,data.notice);if(data.funding)this.note(evidence,data.funding.notice);
    const table=this.node('table'),thead=this.node('thead'),tr=this.node('tr');for(const label of ['日期','保守余额','参考日终'])tr.append(this.node('th',label));thead.append(tr);table.append(thead);const tbody=this.node('tbody');
    for(const p of data.points){const row=this.node('tr');row.append(this.node('td',this.shortDate(p.date)),this.node('td',this.calendarMoney(p.conservative_fen)),this.node('td',this.calendarMoney(p.reference_fen)));tbody.append(row);}table.append(tbody);evidence.append(table);
    if(!data.subscription_authorized){const subscription=this.node('div',undefined,'fund-calendar-subscription');subscription.append(this.node('span','订阅尚未纳入 · 查询需确认'),this.button('查询订阅',async()=>handleResult(await api('chat',{text:'规则：查询订阅'}))));card.append(subscription);}
    const footer=this.node('div',undefined,'fund-calendar-footer');footer.append(this.node('span','仅测算已知事项 · 预计收入不等于现金'));BankInsights.finish(footer);card.append(footer);
  },
  checkForm(card,data){const d=BankInsights.detail(card,'检查指定日期的钱够不够'),form=this.node('form'),amount=this.field(form,'本次额外用款金额（元）','number'),date=this.field(form,'用款日期','date');amount.min='.01';amount.step='.01';amount.required=true;date.required=true;date.min=data.start;this.note(form,'这是额外用款假设；已有计划请从日期明细选择，避免重复计算。');this.wire(form,'只测算，不付款',async()=>this.calendar({need_fen:BankTransfer.amount(amount.value),by_date:date.value}));d.append(form);},
  planForm(card,data){const d=BankInsights.detail(card,'添加或修改收支计划'),form=this.node('form'),pick=this.field(form,'选择计划','select');const editable=data.events.filter(e=>e.source==='user_plan'&&e.owned);this.options(pick,[['','新增计划'],...editable.map(e=>[e.id,e.name+' · '+e.date])]);
    const title=this.field(form,'计划名称'),direction=this.field(form,'计划收支方向','select'),amount=this.field(form,'计划金额（元）','number'),date=this.field(form,'计划日期','date');this.options(direction,[['expense','支出'],['income','预计收入']]);title.required=true;title.maxLength=24;amount.min='.01';amount.step='.01';amount.required=true;date.required=true;date.min=data.start;
    if(data.funding&&!data.funding.already_in_calendar){amount.value=String(data.funding.need_fen/100);date.value=data.funding.date;}
    pick.onchange=()=>{const e=editable.find(e=>e.id===pick.value);if(e){title.value=e.name;amount.value=String(e.amount_fen/100);direction.value=e.direction;date.value=e.original_date||e.date;}};
    this.note(form,'计划用于测算和站内提醒，不授权扣款、借款或赎回。预计收入不当作当前现金。');this.wire(form,'核对后保存计划（不付款）',async()=>{const e=editable.find(e=>e.id===pick.value);await handleResult(await api('calendar/plan',{name:title.value.trim(),direction:direction.value,amount_fen:BankTransfer.amount(amount.value),due:date.value,confirmed:true,...(e?{id:e.id,revision:e.revision,...(e.linked_job?{linked_job:e.linked_job}:{})}:{})}));});d.append(form);},
  trackingCard(data,host){if(!host||moneyHidden)return;const card=this.card(host,'赎回到账跟踪','fund-tracking-card');this.note(card,'核对时间 '+data.as_of.slice(0,19).replace('T',' '));
    for(const r of data.items){const row=this.node('article',undefined,'fund-event');row.append(this.node('strong',r.name+' · '+yuan(r.amount_fen)),this.node('p',r.status_label,r.state==='arrived'?'safe-text':'fund-status'));this.note(row,'预计 '+r.due.slice(0,19).replace('T',' '));if(r.receipt)this.note(row,'实际入账 '+r.arrived_at.slice(0,19).replace('T',' ')+' · 凭证 '+r.receipt);if(r.reason)this.note(row,r.reason);
      const history=BankInsights.detail(row,'查看核验记录');for(const h of r.history)this.note(history,h.at.slice(0,19).replace('T',' ')+' · '+h.state+' · '+(h.source==='engine'?'执行器记录':'查询核验'));
      row.append(this.button('重新核对这笔',()=>this.tracking(r.id)));
      if(r.can_cancel){const cancel=BankInsights.detail(row,'撤销未结算申请');this.note(cancel,'仅在当前模拟规则允许且尚未到账时撤销，并恢复原持仓；不退回已到账资金。');cancel.append(this.button('确认撤销该申请',async()=>{await handleResult(await api('job/cancel',{id:r.id}));await this.tracking(r.id);}));}card.append(row);
    }
    if(data.truncated)this.note(card,'共 '+data.total+' 项，本卡展示最近30项；可按申请编号单独核对。');this.note(card,data.notice);card.append(this.button('刷新赎回状态',()=>this.tracking()),this.button('查看资金日历',()=>this.calendar(this.last?.query||{})),this.button('查看持仓',()=>BankWealth.showHoldings()));BankInsights.finish(card);
  },
  preview(data,host){if(!host||moneyHidden)return;const card=this.card(host,'核对可赎回资金','fund-preview-card');if(data.by_date)this.note(card,'用款日 '+data.by_date+'；同日预计到账不保证赶上付款。');
    for(const p of data.items){const row=this.node('article',undefined,'fund-event');row.append(this.node('strong',p.name+' · 持仓本金 '+yuan(p.amount_fen)));this.note(row,p.estimated_at?'预计 '+p.estimated_at.slice(0,19).replace('T',' ')+' 可处理到账':'解锁或产品规则待核对');if(data.by_date)this.note(row,p.before_deadline?'按模拟规则预计早于用款日':p.same_day_uncertain?'与付款同日，存在时序风险':'预计无法提前覆盖用款日');const b=this.button(p.can_apply_now?'填写赎回金额':'当前不能申请',()=>BankWealth.openOrder('redeem',p.product));b.disabled=!p.can_apply_now;row.append(b);card.append(row);}this.note(card,data.notice);BankInsights.finish(card);
  },
  question(data,host){const card=this.card(host,'补充用款条件','fund-question-card'),form=this.node('form'),input=this.field(form,data.field==='need_fen'?'用款金额（元）':'具体用款日期',data.field==='need_fen'?'number':'date');input.required=true;if(data.field==='need_fen'){input.min='.01';input.step='.01';}this.wire(form,'继续测算',async()=>handleResult(await api('calendar/message',{text:data.field==='need_fen'?input.value+'元':input.value})));card.append(form);},
  duplicates(data,host){const card=this.card(host,'核对重复事项','fund-duplicates-card');this.note(card,'可能是同一笔用款，请选择后再保存。不会变更已有预约。');for(const r of data.candidates)card.append(this.button('关联预约：'+r.name,async()=>handleResult(await api('calendar/plan',{...data.draft,linked_job:r.id}))));card.append(this.button('确认为另一笔独立支出',async()=>handleResult(await api('calendar/plan',{...data.draft,separate:true}))));},
  delayChoices(data,host){const card=this.card(host,'选择赎回申请','fund-delay-card');for(const r of data.items)card.append(this.button(r.name+' · 假设晚'+data.delay_days+'天',()=>this.calendar({...data.query,delay_job_id:r.id,delay_days:data.delay_days})));if(!data.items.length)this.note(card,'当前没有可做延迟情景的处理中赎回。');}
};
const resultBeforeFunds=handleResult;
handleResult=async function(result){await resultBeforeFunds(result);const host=$('#messages').lastElementChild;if(result.funding_advice)BankFunds.arrangement(result.funding_advice,host);if(result.plan?.kind==='redeem'&&result.plan.status==='executed'&&result.plan.result?.job_id)host.append(BankFunds.button('跟踪这笔赎回到账',()=>BankFunds.tracking(result.plan.result.job_id)));if(result.plan?.kind==='subscription_list'&&result.plan.status==='executed'&&BankFunds.last&&!moneyHidden)host.append(BankFunds.button('更新资金日历',()=>BankFunds.calendar(BankFunds.last.query)));if(result.fund_calendar)BankFunds.calendarCard(result.fund_calendar,host);if(result.redemption_tracking)BankFunds.trackingCard(result.redemption_tracking,host);if(result.redemption_preview)BankFunds.preview(result.redemption_preview,host);if(result.fund_question)BankFunds.question(result.fund_question,host);if(result.fund_duplicates)BankFunds.duplicates(result.fund_duplicates,host);if(result.fund_delay_choices)BankFunds.delayChoices(result.fund_delay_choices,host);if(typeof followConversation==='function')followConversation();};
document.addEventListener('bank-state',()=>{const identity=JSON.stringify(state?.identity||{});if(moneyHidden||BankFunds.identity!==null&&identity!==BankFunds.identity){BankFunds.last=null;document.querySelectorAll('[class*="fund-"][class*="card"]').forEach(n=>n.remove());}BankFunds.identity=identity;});
document.addEventListener('bank-chat-reset',()=>{BankFunds.last=null;});
document.addEventListener('DOMContentLoaded',()=>{const menu=document.querySelector('.conversation-menu-items');if(!menu)return;for(const [label,run]of [['未来资金日历',()=>BankFunds.calendar()],['赎回到账跟踪',()=>BankFunds.tracking()]]){const b=BankFunds.node('button',label);b.type='button';b.onclick=()=>{if(busy)return;menu.closest('details').open=false;act(run);};menu.append(b);}});

'use strict';
function cashflowProfile(report,available){
  const monthly={};let total=0,count=0;
  for(const row of report.transactions||[]){if(row.kind!=='expense'||!Number.isSafeInteger(row.amount)||row.amount>=0)continue;const date=String(row.at||'').slice(0,10);if(date<report.start||date>report.end)continue;const month=date.slice(0,7);monthly[month]=(monthly[month]||0)-row.amount;total-=row.amount;count++;}
  return {available,months:Object.keys(monthly).length,count,total,monthlyAverage:Math.ceil(total/3),incomplete:Object.keys(monthly).length<3};
}
function cashflowBudget(available,monthly,reserveMonths,commitments,budget){
  if(![available,monthly,commitments,budget].every(Number.isSafeInteger)||available<0||monthly<=0||commitments<0||budget<=0||![3,6,12].includes(reserveMonths))throw Error('请填写有效的月支出、已知用款和计划金额。');
  const reserve=monthly*reserveMonths,remaining=Math.max(0,available-reserve-commitments);
  if(budget>remaining)throw Error('计划金额超过扣除备用金和已知用款后的余额，请调低计划金额或先保留资金。');
  return {reserve,remaining,budget};
}
function spendingCategories(report){
  const totals=new Map();
  for(const row of report.transactions||[]){if(row.kind!=='expense'||!Number.isSafeInteger(row.amount)||row.amount>=0)continue;
    const day=String(row.at||'').slice(0,10);if(day<report.start||day>report.end)continue;
    const category=row.category||'其他';totals.set(category,(totals.get(category)||0)-row.amount);}
  return [...totals].map(([category,total])=>({category,total})).sort((a,b)=>b.total-a.total);
}
function wealthMatch(product,account,needs,available){
  const reasons=[],matched=[];const assessment=account.assessment;
  if(!assessment?.valid||Date.parse(assessment.expires_at)<=Date.now())reasons.push('风险测评未完成或已过期');
  else if(assessment.lowest||!assessment.eligible)reasons.push('当前测评不满足本演示申购条件');
  else if(product.risk>account.risk)reasons.push('产品 R'+product.risk+' 高于你的 C'+account.risk);
  else matched.push('风险等级匹配：C'+account.risk+' / R'+product.risk);
  if(needs){
    if(needs.budget<product.min)reasons.push('预算低于起购金额');else matched.push('预算满足起购要求');
    if(needs.budget>available)reasons.push('预算超过当前可用余额');
    if(needs.cashflow&&needs.budget>Math.max(0,available-needs.cashflow.monthly*6))reasons.push('预算超过按月均消费暂留6个月备用金后的参考余量');
    if(product.holding_days+product.settlement_days>needs.days)reasons.push('持有期加到账等待超过可用期限');else matched.push('持有期及到账等待符合期限');
    if(needs.liquidity==='instant'||needs.purpose==='emergency')reasons.push('不能保证随时即时取用，不适合作为应急资金');
    else if(needs.liquidity==='flexible'&&product.holding_days>0)reasons.push('有最低持有期，不符合灵活赎回需求');
    if(needs.purpose==='principal')reasons.push('产品不保本，不符合本金不可损失的要求');
  }
  return {ok:reasons.length===0,reasons,matched};
}
const BankWealthGuide={
  needs:null,pendingGuide:false,compare:new Set(),
  wantsCashflow(text){if(typeof state!=='undefined'&&state?.planner?.provider&&state.planner.provider!=='rules')return false;return typeof text==='string'&&!/不要|取消|别|停止|自动买|直接买|申购|赎回|转账/.test(text)&&(/根据.{0,12}(存款|余额|收支|消费|支出).{0,16}(理财|产品|建议|分析)/.test(text)||/分析.{0,8}收支.{0,8}(理财|建议)|我的收支分析/.test(text));},
  wantsGuide(text){return !/不要|取消|赎回|申购|买入/.test(text)&&/适合我的(?:产品|理财)|怎么(?:理财|安排闲钱)|闲钱.*(?:理财|安排)|暂时不用的钱|(?:我想|我要)(?:买)?基金/.test(text);},
  available(){return state.available_balance??state.account.available??state.account.balance;},
  async analyzeCashflow(){
    await refresh();if(moneyHidden)return toast('请先显示金额，再进行收支分析。');
    const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
    const [year,month]=today.split('-').map(Number),start=new Date(Date.UTC(year,month-4,1)).toISOString().slice(0,10),end=new Date(Date.UTC(year,month-1,0)).toISOString().slice(0,10);
    const response=await api('report',{start,end}),profile=cashflowProfile(response.report,this.available());
    message(`最近三个完整月（${start} 至 ${end}）有 ${profile.count} 笔消费，合计 ${yuan(profile.total)}。\n${profile.incomplete?'消费月份不齐，暂不推断月均生活费或可投资金额。':`月均消费约 ${yuan(profile.monthlyAverage)}。暂按6个月估算备用金 ${yuan(profile.monthlyAverage*6)}，扣除后参考余量 ${yuan(Math.max(0,profile.available-profile.monthlyAverage*6))}。`}\n本地可用余额 ${yuan(profile.available)}。上述余量不是投资预算，尚未扣除未来用款、债务和其他账户支出；没有冻结资金。\n你希望接下来做什么？`);
    const host=$('#messages').lastElementChild;
    if(typeof renderResponseEvidence==='function')renderResponseEvidence(response,host);
    this.cashflowActions(host,{report:response.report,profile,at:Date.now()});
  },
  cashflowActions(host,context=null){
    if(!host||host.querySelector('.cashflow-next'))return;
    const panel=document.createElement('section');panel.className='cashflow-next advisory-results';
    const add=(label,action)=>{const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=label;b.onclick=()=>{if(!busy)act(async()=>{if(moneyHidden)return toast('请先显示金额。');if(!context||Date.now()-context.at>600000){await this.analyzeCashflow();return;}await action();});};panel.append(b);};
    if(!context){add('继续分析收支并安排资金',()=>{});host.append(panel);return;}
    add('安排剩余闲钱',()=>context.profile.incomplete?this.detailedCashflow():this.start({monthly:context.profile.monthlyAverage}));
    add('为一个目标存钱',()=>BankAssistantServices.goal());
    add('看看哪里能省钱',async()=>{
      const groups=spendingCategories(context.report),total=groups.reduce((s,g)=>s+g.total,0);
      message(groups.length?`这段时间支出最多的类别：\n${groups.slice(0,3).map(g=>`${g.category}：${yuan(g.total)}，占消费 ${Math.round(g.total/total*100)}%。`).join('\n')}\n金额较大不代表浪费。可先核对购物、餐饮和娱乐中哪些可调整，房租、医疗等必要支出不建议机械削减。订阅需另行查询确认，当前不会自动取消。`:'这段时间没有可分析的消费记录，暂不估算节省金额。');
      this.cashflowActions($('#messages').lastElementChild,context);
    });
    host.append(panel);
  },
  async detailedCashflow(){
    await refresh();if(moneyHidden)return toast('请先显示金额，再进行收支分析。');
    const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
    const [year,month]=today.split('-').map(Number);const start=new Date(Date.UTC(year,month-4,1)).toISOString().slice(0,10),end=new Date(Date.UTC(year,month-1,0)).toISOString().slice(0,10);
    const response=await api('report',{start,end});const profile=cashflowProfile(response.report,this.available());
    let d=$('#cashflow-wealth-dialog');if(!d){d=document.createElement('dialog');d.id='cashflow-wealth-dialog';d.setAttribute('aria-label','根据收支筛选理财');document.body.append(d);}if(d.open)return;
    d.replaceChildren();const h=document.createElement('h2');h.textContent='先留好生活费，再安排闲钱';d.append(h);
    const basis=document.createElement('p');basis.textContent=`本地可用余额 ${yuan(profile.available)}；${start} 至 ${end} 共 ${profile.count} 笔消费，合计 ${yuan(profile.total)}。仅使用本地模拟账本，不发送云模型。`;d.append(basis);
    const warning=document.createElement('p');warning.className='notice';warning.textContent=profile.incomplete?'近3个完整月份的消费记录不齐，不能据此判断实际消费水平。请填写真实需求对应的模拟月支出。':'按近3个完整月份折算月均消费 '+yuan(profile.monthlyAverage)+'。本行流水不代表全部收支，请核对后修正。';d.append(warning);
    const form=document.createElement('form');form.innerHTML='<label>确认每月必要支出（元）<input name="monthly" inputmode="decimal" required placeholder="含房租、还款及其他账户支出"></label><label>保留几个月备用金<select name="reserve"><option value="3">3个月</option><option value="6" selected>6个月</option><option value="12">12个月</option></select></label><label>另需保留的债务及计划支出（元）<input name="commitments" inputmode="decimal" value="0" required></label><label>本次计划安排（元）<input name="budget" inputmode="decimal" required placeholder="不超过剩余可支配资金"></label><label>多久后需要用钱<select name="days"><option value="7">7天</option><option value="30">30天</option><option value="90">90天</option><option value="180">180天</option><option value="365">一年</option></select></label><label>取用要求<select name="liquidity"><option value="instant">必须随时立即到账</option><option value="flexible">接受申请赎回和到账等待</option><option value="locked">接受最低持有期及到账等待</option></select></label><label>本金要求<select name="purpose"><option value="principal">本金不能损失</option><option value="idle">理解并接受产品可能亏损</option></select></label><p class="muted">备用月数为可调整的演示假设，不是专业建议。仅提供条件匹配，不代表最优产品或收益保证。</p><label><input name="verified" type="checkbox" required>已核对支出及债务，没有把近期要用的钱计入计划金额</label><p role="alert"></p><button class="primary">分析并展示匹配产品，不申购</button>';
    if(!profile.incomplete)form.elements.monthly.value=(profile.monthlyAverage/100).toFixed(2);
    form.onsubmit=async e=>{e.preventDefault();if(busy)return;const err=form.querySelector('[role=alert]');err.textContent='';
      try{if(!form.elements.verified.checked)throw Error('请先核对支出与债务信息。');const monthly=BankTransfer.amount(form.elements.monthly.value.trim());const raw=form.elements.commitments.value.trim();const commitments=/^0(?:\.0{1,2})?$/.test(raw)?0:BankTransfer.amount(raw);const budget=BankTransfer.amount(form.elements.budget.value.trim());const reserveMonths=Number(form.elements.reserve.value);
        const needs={budget,days:Number(form.elements.days.value),liquidity:form.elements.liquidity.value,purpose:form.elements.purpose.value};
        await act(async()=>{try{await refresh();const calculation=cashflowBudget(this.available(),monthly,reserveMonths,commitments,budget);this.needs=needs;d.close();await setView('overview');openAssistant();
          const matches=state.products.map(p=>({p,match:wealthMatch(p,state.account,needs,this.available())})).filter(x=>x.match.ok).sort((a,b)=>a.p.risk-b.p.risk||a.p.holding_days-b.p.holding_days).slice(0,3);
          message(`根据你确认的月支出 ${yuan(monthly)}，保留 ${reserveMonths} 个月备用金 ${yuan(calculation.reserve)}，另留计划用款 ${yuan(commitments)}。\n扣除上述预留后，参考剩余资金 ${yuan(calculation.remaining)}；本次筛选预算 ${yuan(budget)}。这只是测算，没有冻结或划转资金。\n${matches.length?'以下产品通过已检查的预算、期限和风险条件，按风险等级及持有期排序，不按收益推荐。':!state.account.assessment?.valid?'尚无有效风险测评，请先测评；不会仅凭存款较多推荐高风险产品。':'暂无同时满足条件的产品。优先保留资金，不必为了购买而降低实际需求或更改测评答案。'}\n${profile.incomplete?'账本消费月份不齐，本次月支出主要采用你的补充值。':'月支出采用你核对后的金额，而不是机械沿用账本平均值。'}本地消费统计不含转账及投资，不能代表其他银行资产、未来支出或完整财务状况。`);
          const panel=document.createElement('section');panel.className='cashflow-matches';
          for(const {p,match} of matches){const card=document.createElement('article');const title=document.createElement('strong');title.textContent=p.name+' · R'+p.risk;const reason=document.createElement('p');reason.textContent=match.matched.join('；')+`；最低持有${p.holding_days}天，赎回T+${p.settlement_days}自然日到账；不保本。`;const button=document.createElement('button');button.className='secondary';button.type='button';button.textContent='查看并填写申购';button.onclick=()=>{if(!busy)act(()=>BankWealth.openOrder('invest',p.id));};card.append(title,reason,button);panel.append(card);}
          const next=document.createElement('button');next.type='button';next.className='secondary';next.textContent=state.account.assessment?.valid?'调整需求':'完成风险测评';next.onclick=()=>{if(!busy)act(()=>state.account.assessment?.valid?this.analyzeCashflow():BankWealth.showAssessment());};panel.append(next);$('#messages').lastElementChild.append(panel);
        }catch(error){err.textContent=error.message;}});
      }catch(error){err.textContent=error.message;}
    };d.append(form);const close=document.createElement('button');close.type='button';close.className='text-button';close.textContent='暂不分析';close.onclick=()=>d.close();d.append(close);d.showModal();
  },
  async start(cashflow=null){
    await refresh();if(moneyHidden)return toast('请先显示金额，再筛选。');
    $('#wealth-guide-dialog')?.remove();openAssistant();message('我们一步一步选，只用于筛选，不会购买。');
    const d=document.createElement('section');d.id='wealth-guide-dialog';d.className='wealth-conversation';d.setAttribute('aria-label','理财需求引导');$('#messages').lastElementChild.append(d);
    const draft=cashflow?{cashflow}:{...(this.needs||{})};let step=0;
    const editing=!!(!cashflow&&draft.budget&&draft.days&&draft.purpose&&draft.liquidity);
    const pages=[['这笔钱主要用来做什么？','purpose',[['闲置资金安排','idle'],['旅行／计划支出','goal'],['长期资产积累','long'],['应急备用','emergency'],['本金不能损失','principal']]],['计划安排多少钱？','budget',null],['多久后可能需要用钱？','days',[['7天内',7],['1个月后',30],['3个月后',90],['半年后',180],['1年后',365],['2年及以后',730]]],['你希望怎样取用这笔钱？','liquidity',[['必须随时立即到账','instant'],['可申请赎回，接受次日到账','flexible'],['接受最低持有期及到账等待','locked']]]];
    const render=()=>{
      d.replaceChildren();const [title,key,choices]=pages[step];const heading=document.createElement('h2');heading.textContent=title;d.append(heading);
      const hint=document.createElement('p');hint.className='muted';hint.textContent=`${step+1} / 4 · 仅筛选模拟产品，不会扣款。已有有效测评将直接使用。`+(draft.cashflow?` 已沿用月均消费 ${yuan(draft.cashflow.monthly)}，暂留6个月备用金。其他用款尚未知，请自行从填写的预算中扣除；消费均值不等于必要支出。`:'');d.append(hint);
      if(choices){const grid=document.createElement('div');grid.className='wealth-guide-choices';for(const [label,value]of choices){const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=label;b.setAttribute('aria-pressed',String(draft[key]===value));b.onclick=()=>{draft[key]=value;next();};grid.append(b);}d.append(grid);}
      else{const form=document.createElement('form');form.innerHTML='<label>预算（元）<input name="budget" required inputmode="decimal" placeholder="例如 1000"></label><p role="alert"></p><button class="primary">下一步</button>';form.elements.budget.value=draft.budget?draft.budget/100:'';form.onsubmit=e=>{e.preventDefault();try{draft.budget=BankTransfer.amount(form.elements.budget.value.trim());next();}catch(err){form.querySelector('[role=alert]').textContent=err.message;}};d.append(form);}
      if(step){const back=document.createElement('button');back.type='button';back.className='text-button';back.textContent='上一步';back.onclick=()=>{step--;render();};d.append(back);}
      const close=document.createElement('button');close.type='button';close.className='text-button';close.textContent='先不选了';close.onclick=()=>{d.replaceChildren();const note=document.createElement('p');note.textContent='已退出筛选，没有提交购买。';d.append(note);};d.append(close);
    };
    const summary=()=>{
      d.replaceChildren();const h=document.createElement('h2');h.textContent='只修改你想调整的条件';d.append(h);
      pages.forEach(([title,key,choices],index)=>{const b=document.createElement('button');b.type='button';b.className='secondary';const value=choices?choices.find(c=>c[1]===draft[key])?.[0]:yuan(draft[key]);b.textContent=title+' '+(value||'未选择');b.onclick=()=>{step=index;render();};d.append(b);});
      const done=document.createElement('button');done.type='button';done.className='primary';done.textContent='按这些条件查看产品';done.onclick=()=>{if(!busy){this.needs=draft;d.remove();act(()=>this.showSelection());}};d.append(done);
      const close=document.createElement('button');close.type='button';close.className='text-button';close.textContent='取消修改';close.onclick=()=>d.remove();d.append(close);
    };
    const next=()=>{if(editing){summary();return;}if(step<3){step++;render();return;}this.needs=draft;d.remove();act(()=>this.showSelection());};if(editing)summary();else render();
  },
  async showSelection(){
    await refresh();if(moneyHidden)return toast('请先显示金额，再查看匹配结果。');
    const needs=this.needs;if(!needs)return this.start();
    const results=state.products.map(p=>({p,match:wealthMatch(p,state.account,needs,this.available())}));
    const matches=results.filter(r=>r.match.ok).sort((a,b)=>a.p.risk-b.p.risk||a.p.holding_days-b.p.holding_days).slice(0,3);
    message(`已沿用你的选择：预算 ${yuan(needs.budget)}，${needs.days}天后可能用款。\n${matches.length?'以下是符合当前条件的模拟产品，按风险和持有期排序，不代表最优收益。':'暂时没有同时满足条件的产品；不用为了买产品改变真实需求。'}`);
    const host=$('#messages').lastElementChild,panel=document.createElement('section');panel.className='advisory-results';
    for(const {p,match} of matches){const article=document.createElement('article');article.className='wealth-result';const title=document.createElement('strong');title.textContent=p.name+' · R'+p.risk;const info=document.createElement('p');info.textContent=`${yuan(p.min)}起购 · 最低持有${p.holding_days}天 · 赎回T+${p.settlement_days}自然日。${match.matched.join('；')}。不保本。`;const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent='查看并填写申购';b.onclick=()=>{if(!busy)act(()=>BankWealth.openOrder('invest',p.id));};article.append(title,info,b);panel.append(article);}
    if(!matches.length){const reason=document.createElement('p');reason.textContent=[...new Set(results.flatMap(r=>r.match.reasons))].slice(0,4).join('；');panel.append(reason);}
    const add=(text,action)=>{const b=document.createElement('button');b.type='button';b.className='text-button';b.textContent=text;b.onclick=()=>{if(!busy)act(action);};panel.append(b);};
    add('调整已选条件',()=>this.start());
    if(!state.account.assessment?.valid)add('去测评，保留筛选条件',()=>{this.pendingGuide=true;return BankWealth.showAssessment();});
    add('查看全部产品',()=>BankWealth.showProducts());host.append(panel);
  },
  depositInfo(){
    let d=$('#deposit-info-dialog');if(!d){d=document.createElement('dialog');d.id='deposit-info-dialog';document.body.append(d);}
    d.innerHTML='<h2>定期存款</h2><p>当前未接入银行存款产品、利率、计息及提前支取规则，暂不提供开户或存入操作。</p><p>“稳享30天”等是虚构理财产品，不是存款，也不承诺保本。请勿把两者混同。</p><button class="secondary" type="button">返回</button>';d.querySelector('button').onclick=()=>d.close();d.showModal();
  },
  render(){
    if(!state)return;let toolbar=$('#wealth-guide-toolbar');if(!toolbar){toolbar=document.createElement('div');toolbar.id='wealth-guide-toolbar';toolbar.className='panel padded';$('#products').before(toolbar);}
    toolbar.replaceChildren();const text=document.createElement('p');text.textContent=this.needs?`已按预算 ${yuan(this.needs.budget)}、${this.needs.days}天资金期限筛选 · 仅匹配条件，不按收益排名`:'先了解资金用途、期限和取用需求，再查看匹配原因。';toolbar.append(text);
    const add=(label,action)=>{const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=label;b.onclick=()=>{if(!busy)act(action);};toolbar.append(b);return b;};
    this.compare=new Set([...this.compare].filter(id=>state.products.some(p=>p.id===id)));
    add('按用款目标规划',()=>BankAssistantServices.goal());add('根据我的收支分析',()=>this.analyzeCashflow());add(this.needs?'调整需求':'按需求筛选',()=>this.start());const compareButton=add('对比已选产品',()=>this.showCompare());add('了解定期存款',async()=>this.depositInfo());
    const syncCompare=()=>{compareButton.textContent=`对比（${this.compare.size}/3）`;compareButton.disabled=this.compare.size<2;};syncCompare();
    if(this.needs)add('清除筛选',async()=>{this.needs=null;await refresh();});
    let compatible=0;
    document.querySelectorAll('#products .product').forEach((card,i)=>{
      const p=state.products[i],result=wealthMatch(p,state.account,this.needs,this.available());if(result.ok)compatible++;
      card.querySelector('.wealth-match')?.remove();const section=document.createElement('div');section.className='wealth-match';
      const badge=document.createElement('strong');badge.textContent=p.category+' · '+(result.ok?'符合已检查条件':result.reasons.every(x=>x.includes('风险测评'))?'待测评后匹配':'暂不匹配');section.append(badge);
      card.querySelector('.product-bottom>span')?.remove();
      const brief=document.createElement('p');brief.className='wealth-terms-brief';brief.textContent=`${yuan(p.min)}起购 · 最低持有${p.holding_days}天 · 赎回T+${p.settlement_days}自然日到账`;section.append(brief);
      const detail=document.createElement('details');const title=document.createElement('summary');title.textContent='匹配原因与费用';detail.append(title);
      const list=document.createElement('ul');for(const reason of [...result.matched,...result.reasons]){const li=document.createElement('li');li.textContent=reason;list.append(li);}detail.append(list);
      const terms=document.createElement('p');terms.className='muted';terms.textContent=p.fee_note+'。不保本，模拟仅记录本金，不计算收益。';detail.append(terms);section.append(detail);
      const label=document.createElement('label');const check=document.createElement('input');check.type='checkbox';check.checked=this.compare.has(p.id);check.onchange=()=>{if(check.checked&&this.compare.size>=3){check.checked=false;return toast('最多选择3款产品对比。');}if(check.checked)this.compare.add(p.id);else this.compare.delete(p.id);syncCompare();};label.append(check,document.createTextNode(' 加入对比'));section.append(label);card.append(section);
      const buy=card.querySelector('button');if(result.reasons.some(x=>!x.includes('风险测评'))){buy.disabled=true;buy.textContent='暂不匹配';}
      else if(!state.account.assessment?.valid){buy.textContent='测评后申购';}
      const reason=result.reasons.find(x=>!x.includes('风险测评'));
      if(reason){const warning=document.createElement('p');warning.className='wealth-match-warning';warning.textContent=reason;section.prepend(warning);}
    });
    if(this.needs&&!compatible){const empty=document.createElement('p');empty.className='notice';empty.textContent='暂无同时满足条件的产品。请查看原因，必要时调整实际需求；不要为购买产品而修改风险测评答案。';toolbar.append(empty);}
    this.renderHoldings();
  },
  renderHoldings(){
    const box=$('#holdings');box.replaceChildren();const holdings=state.holdings.filter(h=>h.amount>0);
    if(!holdings.length){const empty=document.createElement('p');empty.className='muted';empty.textContent='暂无持仓。可先了解产品，不必立即购买。';box.append(empty);return;}
    for(const holding of holdings){const product=state.products.find(p=>p.id===holding.product);if(!product)continue;
      const row=document.createElement('article');row.className='wealth-holding';const info=document.createElement('div');const name=document.createElement('strong');name.textContent=product.name;
      const amount=document.createElement('p');amount.textContent=moneyHidden?'金额已隐藏':yuan(holding.amount)+' · 模拟持仓本金';
      const note=document.createElement('small');note.textContent=`最低持有${product.holding_days}天；赎回T+${product.settlement_days}自然日到账，以服务端核验为准。`;info.append(name,amount,note);
      const redeem=document.createElement('button');redeem.type='button';redeem.className='secondary';redeem.textContent='赎回';redeem.onclick=()=>{if(!busy)act(()=>BankWealth.openOrder('redeem',product.id));};row.append(info,redeem);box.append(row);
    }
  },
  showCompare(){
    const products=state.products.filter(p=>this.compare.has(p.id));if(products.length<2)return toast('请先勾选2—3款产品。');
    let d=$('#wealth-compare-dialog');if(!d){d=document.createElement('dialog');d.id='wealth-compare-dialog';document.body.append(d);}d.replaceChildren();const h=document.createElement('h2');h.textContent='模拟产品对比';d.append(h);
    for(const p of products){const article=document.createElement('article');article.className='panel padded';const title=document.createElement('h3');title.textContent=p.name;const text=document.createElement('p');text.textContent=`${p.category} · R${p.risk} · ${yuan(p.min)}起购 · 持有${p.holding_days}天 · 赎回T+${p.settlement_days}自然日到账。${p.fee_note}。不接入净值、不计算收益，不保本。`;article.append(title,text);d.append(article);}
    const close=document.createElement('button');close.type='button';close.className='secondary';close.textContent='返回产品';close.onclick=()=>d.close();d.append(close);d.showModal();
  }
};
if(typeof document!=='undefined')document.addEventListener('bank-state',()=>BankWealthGuide.render());
if(typeof module!=='undefined')module.exports={wealthMatch,cashflowProfile,cashflowBudget,spendingCategories};

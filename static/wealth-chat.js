'use strict';
// Conversation presentation only. Suitability, authorization and settlement stay server-side.
function wealthOrderCheck(kind, product, account, holdings, amount, at=Date.now()){
  if(!['invest','redeem'].includes(kind)||!product)return '请选择有效的理财操作与产品。';
  if(!Number.isSafeInteger(amount)||amount<=0)return '请输入有效金额。';
  if(account.locked)return '账户安全锁定中，暂不能办理。';
  if(kind==='redeem')return amount>(holdings.find(h=>h.product===product.id)?.amount||0)?'金额超过当前持仓。':null;
  const assessment=account.assessment;
  if(!assessment?.valid||!Number.isFinite(Date.parse(assessment.expires_at))||Date.parse(assessment.expires_at)<=at)return 'assessment';
  if(assessment.lowest||!assessment.eligible)return '当前测评不满足自主申购条件，请如实核实测评；不要为购买产品提高等级。';
  if(product.risk>account.risk)return '产品风险高于你的测评等级，请选择匹配的产品。';
  if(amount<product.min)return '金额低于该产品起购金额。';
  if(amount>(account.available??account.balance))return '当前可用余额不足。';
  return null;
}

if(typeof module!=='undefined')module.exports={wealthOrderCheck};
if(typeof document!=='undefined'){
const WealthChat={
  pendingOrder:null, comparison:new Set(), assessmentDraft:null,
  node(tag,text,className){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(className)n.className=className;return n;},
  performance(card,id,provided){
    const data=provided===undefined?WealthCatalog.performance(id):provided;
    if(!data||!Number.isFinite(data.rate)){card.append(this.node('small','年化收益率：暂无数据'));return;}
    card.append(this.node('div',(data.rate>=0?'+':'')+data.rate.toFixed(2)+'%','catalog-rate'+(data.rate<0?' is-negative':'')),this.node('small','成立以来年化收益率 · 虚构演示，非收益承诺'));
    const detail=this.node('details');detail.append(this.node('summary','收益口径'),this.node('p',`虚构成立日 ${data.start}，截至 ${data.end}；起始净值1、期末复权净值${data.nav}，按实际天数年化。仅展示，不参与结算或推荐排序，不代表未来收益。`));card.append(detail);
  },
  button(label,action,primary=false){const b=this.node('button',label,primary?'primary':'secondary');b.type='button';b.onclick=()=>{if(busy)return toast('正在处理，请稍候。');act(action);};return b;},
  async enter(){await setView('overview');openAssistant();$('#bank-assistant').classList.remove('assistant-home');},
  card(title,text){
    message(text||title);const host=$('#messages').lastElementChild;
    const section=this.node('section',undefined,'wealth-chat-card');section.setAttribute('aria-label',title);
    section.dataset.assistanceStage='products';section.append(this.node('h3',title));host.append(section);return section;
  },
  follow(){requestAnimationFrame(()=>{if(typeof followConversation==='function')followConversation(true);});},
  retire(selector){document.querySelectorAll(selector).forEach(n=>{n.querySelectorAll('input,select,button').forEach(x=>x.disabled=true);n.classList.add('wealth-chat-retired');});},
  async start(text=''){
    await this.enter();if(moneyHidden)return toast('请先显示金额，再分析账户。');
    return handleResult(await api('wealth/entry',{text}));
  },
  async arrange(){return handleResult(await api('wealth/advice',{guided:true}));},
  renderWelcome(data){
    if(moneyHidden)return;
    this.retire('.wealth-chat-welcome');this.retire('.wealth-chat-advice');
    const panel=this.node('section',undefined,'wealth-chat-card wealth-chat-welcome');panel.setAttribute('aria-label','理财服务');
    panel.append(this.node('h3','想怎么安排这笔钱？'));
    const summary=this.node('div',undefined,'wealth-chat-preferences');summary.append(this.node('span','可用 '+yuan(data.available_fen)),this.node('span',data.holding_count?`持仓 ${data.holding_count} 项 · 本金 ${yuan(data.holding_principal_fen)}`:'暂无持仓'));
    panel.append(summary,this.node('p',data.assessment_valid?'测评有效：'+data.assessment_label+(data.assessment_demo?'（演示结果）':''):'可以先了解产品，购买前再完成有效风险测评。'));
    const actions=this.node('div',undefined,'wealth-chat-actions');
    actions.append(this.button(data.can_resume?'继续安排闲钱':'帮我安排闲钱',()=>this.arrange(),true),this.button('先看看产品',()=>this.products()),this.button('查看已有持仓',()=>this.products({holdings:true})));
    panel.append(actions,this.node('small',data.notice));$('#messages').lastElementChild.append(panel);this.follow();
  },
  renderAdvice(result){
    const advice=result.wealth_advice;if(!advice)return;
    this.retire('.wealth-chat-advice');
    this.retire('.wealth-chat-welcome');
    const panel=this.node('section',undefined,'wealth-chat-card wealth-chat-advice');panel.setAttribute('aria-label','闲钱安排与下一步');
    panel.dataset.assistanceStage='advice';$('#messages').lastElementChild.append(panel);
    const labels={budget_first:'先定金额和用款时间',days_first:'这笔钱什么时候用？',future:'近期大笔用款',future_amount:'补充用款金额',reserve:'先留多少备用金',loss:'本金亏损要求',liquidity:'取用要求',days:'多久可能用钱',budget:'选择筛选预算',assessment:'保留需求，完成测评'};
    panel.append(this.node('h3',labels[advice.question]|| (advice.matches.length?'符合条件的选择':'先保留资金也很好')));
    const summary=this.node('div',undefined,'wealth-chat-preferences'),prefs=advice.preferences;
    for(const text of [advice.reserve_fen!==null?`${advice.estimated_reserve?'暂估':'预留'}备用金 ${yuan(advice.reserve_fen)}`:null,
      advice.remaining_fen!==null?'参考余量 '+yuan(advice.remaining_fen):null,
      prefs.budget_fen!==undefined?'筛选预算 '+yuan(prefs.budget_fen):null,
      prefs.days?prefs.days+'天不用':null,
      prefs.liquidity?({instant:'须立即到账',flexible:'不锁定，可等赎回',locked:'接受持有期'})[prefs.liquidity]:null,
      prefs.accept_loss===false?'本金不可损失':null,
      prefs.risk_ceiling?'最高 R'+prefs.risk_ceiling:null,
      advice.assessment.valid?'测评 C'+advice.assessment.level+(advice.assessment.demo?'（评审演示）':''):null])if(text)summary.append(this.node('span',text));panel.append(summary);
    if(advice.explanation?.length){const details=this.node('details');details.append(this.node('summary','查看收支依据与测算假设'));for(const line of advice.explanation)details.append(this.node('p',line));panel.append(details);}
    if(advice.changes.length)panel.append(this.node('small','已更新本次需求，其他已说明条件继续沿用。'));
    const update=async patch=>handleResult(await api('wealth/advice',{patch}));
    const choices=this.node('div',undefined,'wealth-chat-actions');
    const add=(label,patch)=>choices.append(this.button(label,()=>update(patch)));
    if(advice.question==='future'){add('暂无其他大笔用款',{future:'none',future_fen:0});add('有大笔用款',{future:'yes',future_fen:null});add('不确定，先保留现金',{future:'unknown',future_fen:null});}
    if(advice.question==='uncertain')add('补充大笔用款金额',{future:'yes',future_fen:null});
    if(advice.question==='loss'){if(advice.guided&&!prefs.liquidity){add('能承担亏损，接受赎回等待、不锁定',{accept_loss:true,liquidity:'flexible'});add('能承担亏损，接受持有期',{accept_loss:true,liquidity:'locked'});}else add('能承担产品可能亏损',{accept_loss:true});add('本金不能损失',{accept_loss:false});}
    if(advice.question==='liquidity'){add('必须立即到账',{liquidity:'instant'});add('接受次日到账，不锁定',{liquidity:'flexible'});add('接受持有期和赎回等待',{liquidity:'locked'});}
    if(['days','days_first'].includes(advice.question))for(const days of [7,30,90,180,365])add(days+'天不用',{days});
    if(advice.question==='budget_first'){
      const form=this.node('form'),label=this.node('label','安排金额（元）'),amount=this.node('input');amount.inputMode='decimal';amount.required=true;amount.setAttribute('aria-label','安排金额（元）');amount.placeholder='例如 20000';label.append(amount);form.append(label);
      let horizon=null;if(!prefs.days){const l=this.node('label','预计多久不用'),select=this.node('select');select.required=true;select.setAttribute('aria-label','预计多久不用');for(const [v,t]of [['','请选择'],[7,'一周左右'],[30,'一个月左右'],[90,'三个月左右'],[180,'半年左右'],[365,'一年左右']]){const o=this.node('option',t);o.value=String(v);select.append(o);}l.append(select);form.append(l);horizon=select;}
      const submit=this.node('button','按这个条件继续','primary'),error=this.node('p');submit.type='submit';error.setAttribute('role','alert');form.append(submit,error);panel.append(form);
      form.onsubmit=e=>{e.preventDefault();if(busy)return;act(async()=>{try{const value=amount.value.trim(),patch={budget_fen:/^0(?:\.0{1,2})?$/.test(value)?0:BankTransfer.amount(value)};if(horizon)patch.days=Number(horizon.value);await update(patch);}catch(err){error.textContent=err.message;}});};
    }
    if(['budget','over_budget'].includes(advice.question)&&advice.remaining_fen>0)add('按参考余量 '+yuan(advice.remaining_fen)+' 筛选',{budget_fen:advice.remaining_fen});
    if(['reserve','future_amount','budget','over_budget'].includes(advice.question)){
      const form=document.createElement('form');form.innerHTML='<label>金额（元）<input name="amount" inputmode="decimal" maxlength="12" required placeholder="例如 5000"></label><p role="alert"></p><button class="primary">保存金额，继续分析</button>';
      form.onsubmit=e=>{e.preventDefault();if(busy)return;act(async()=>{try{const value=form.elements.amount.value.trim(),amount=/^0(?:\.0{1,2})?$/.test(value)?0:BankTransfer.amount(value);await update(advice.question==='reserve'?{reserve_fen:amount}:advice.question==='future_amount'?{future:'yes',future_fen:amount}:{budget_fen:amount});}catch(err){form.querySelector('[role=alert]').textContent=err.message;}});};panel.append(form);
    }
    if(advice.question==='assessment')choices.append(this.button('完成测评，保留当前需求',async()=>{this.resumeAdvice=true;this.pendingOrder=null;return this.assessment();},true));
    panel.append(choices);
    for(const p of advice.matches){
      const card=this.node('article',undefined,'wealth-chat-product');card.append(this.node('strong',p.name+' · R'+p.risk));
      this.performance(card,p.id,p.performance);
      card.append(this.node('p',`筛选预算 ${yuan(advice.preferences.budget_fen)} · 最低持有${p.holding_days}天 · 赎回T+${p.settlement_days}自然日到账。`),this.node('p',p.reasons.join('；')+'。不保本。'));
      card.append(this.button('选择这款，生成待核对方案',async()=>{
        if(moneyHidden)return toast('请先显示金额。');
        const response=await api('wealth/advice/propose',{revision:advice.revision,product:p.id});this.retire('.wealth-chat-advice');await handleResult(response);
      },true));
      card.append(this.button('为什么适合我',async()=>handleResult(await api('wealth/explain',{text:'为什么推荐'+p.name}))),this.button('多久能拿回来',async()=>handleResult(await api('wealth/explain',{text:p.name+'什么时候能拿回来'}))));panel.append(card);
    }
    if(advice.matches.length){const detail=this.node('details');detail.append(this.node('summary','为什么没有选择其他产品'));for(const p of advice.excluded)detail.append(this.node('p',p.name+'：'+p.reasons.join('；')));panel.append(detail);}
    const options=this.node('div',undefined,'wealth-chat-actions');options.append(this.button('先看看全部产品',()=>this.products()),this.button('查看持仓 / 赎回',()=>this.products({holdings:true})),this.button('暂不投资，退出建议',async()=>handleResult(await awaitAdviceClose())));panel.append(options);
    panel.append(this.node('small','可直接补充：“留五千”“房租9000元”“换灵活一点的”“风险低一点”。只更新需求，不会自动购买。'));this.follow();
  },
  async products({holdings=false,group='全部',expanded=false}={}){
    if(holdings&&typeof BankWealth.showHoldings==='function')return BankWealth.showHoldings();
    await this.enter();await refresh();if(moneyHidden)return toast('请先显示金额，再查看产品与持仓。');
    const panel=this.card(holdings?'我的模拟持仓':'选择模拟产品',holdings?'选择持仓可以申请赎回，实际可赎回金额及持有期以服务端核验为准。':'先看风险、期限与费用。不按历史收益高低推荐，也不会自动购买。');
    const tabs=this.node('div',undefined,'wealth-chat-actions');
    for(const category of ['全部','稳健理财','固收+','基金','高端理财','银行存款']){
      const b=this.button(category,()=>this.products({holdings,group:category}));b.setAttribute('aria-pressed',String(group===category));tabs.append(b);
    }panel.append(tabs);
    if(['高端理财','银行存款'].includes(group))panel.append(this.node('p',group==='银行存款'?'银行存款尚未接入计息、提前支取等服务，暂不提供购买；它与非保本理财不同。':'暂无已接入的高端产品与资格核验服务，暂不提供申购。'));
    const products=state.products.filter(p=>(group==='全部'||WealthCatalog.performance(p.id)?.group===group)&&(!holdings||state.holdings.some(h=>h.product===p.id&&h.amount>0)));
    for(const p of products.slice(0,expanded?products.length:3)){
      const card=this.node('article',undefined,'wealth-chat-product');card.append(this.node('strong',p.name+' · R'+p.risk));
      this.performance(card,p.id);
      const holding=state.holdings.find(h=>h.product===p.id)?.amount||0;
      card.append(this.node('p',`${yuan(p.min)}起购 · 最低持有${p.holding_days}天 · 赎回T+${p.settlement_days}自然日到账`));
      if(holdings)card.append(this.node('p','模拟持仓本金：'+yuan(holding)));
      const detail=this.node('details'),summary=this.node('summary','风险、费用与购买规则');detail.append(summary,this.node('p',p.description+'。'+p.fee_note+'。追加申购重算整笔持有期；模拟仅记本金，不计算收益。不保本。'));card.append(detail);
      const a=state.account,matched=a.assessment?.valid&&a.assessment.eligible&&!a.assessment.lowest&&p.risk<=a.risk;
      const reason=!a.assessment?.valid?'需先测评':!matched?'不符合当前风险测评条件':'风险等级可匹配，仍需核对金额与期限';card.append(this.node('p',reason,'muted'));
      const buy=this.button(holdings?'填写赎回金额':'选择并填写金额',()=>this.order(holdings?'redeem':'invest',p.id),true);if(!holdings&&a.assessment?.valid&&!matched)buy.disabled=true;card.append(buy);
      if(!holdings){const label=this.node('label',undefined,'wealth-chat-compare');const check=document.createElement('input');check.type='checkbox';check.checked=this.comparison.has(p.id);check.onchange=()=>{if(check.checked&&this.comparison.size>=3){check.checked=false;return toast('最多对比3款产品。');}if(check.checked)this.comparison.add(p.id);else this.comparison.delete(p.id);};label.append(check,document.createTextNode(' 加入对比'));card.append(label);}panel.append(card);
    }
    if(!products.length&&!['高端理财','银行存款'].includes(group))panel.append(this.node('p',holdings?'暂无该类持仓。':'暂无该类产品。'));
    const actions=this.node('div',undefined,'wealth-chat-actions');if(products.length>3&&!expanded)actions.append(this.button(`展开全部 ${products.length} 款`,()=>this.products({holdings,group,expanded:true})));if(!holdings)actions.append(this.button('对比已选产品',()=>this.compare()));actions.append(this.button('按需求筛选',()=>this.arrange()),this.button('返回理财操作',()=>this.start()));panel.append(actions);this.follow();
  },
  async compare(){
    await refresh();const products=state.products.filter(p=>this.comparison.has(p.id));if(products.length<2)return toast('请先选择2—3款产品。');
    const panel=this.card('产品对比','按相同口径比较风险、持有期、到账规则和费用，而非只比较收益。');
    for(const p of products){const row=this.node('article',undefined,'wealth-chat-product');row.append(this.node('strong',p.name),this.node('p',`R${p.risk} · ${yuan(p.min)}起购 · 最低持有${p.holding_days}天 · 赎回T+${p.settlement_days}自然日。${p.fee_note}。不保本。`),this.button('选择这款，填写金额',()=>this.order('invest',p.id)));panel.append(row);}this.follow();
  },
  async order(kind,productId='',amountText=''){
    await this.enter();await refresh();if(moneyHidden)return toast('请先显示金额，再填写理财需求。');
    this.retire('.wealth-chat-order');
    const identity=JSON.stringify(state.identity||{});let redemption=null;
    if(kind==='redeem'){
      const result=await api('chat',{text:'规则：查看我的持仓'});redemption=result.redemption_holdings;
      if(identity!==JSON.stringify(state.identity||{}))return toast('账户已变化，请重新查询持仓。');
      const eligible=redemption?.holdings.filter(h=>h.can_apply_redeem)||[];
      if(!eligible.length||productId&&!eligible.some(h=>h.product===productId)){await handleResult(result);return toast('当前持仓暂不支持该项赎回，请核对持有期与账户状态。');}
    }
    const panel=this.card(kind==='redeem'?'填写赎回金额':'填写申购金额','这里只生成待核对方案，不会直接执行。');panel.classList.add('wealth-chat-order');
    panel.dataset.assistanceStage='order';
    const products=state.products.filter(p=>kind!=='redeem'||redemption.holdings.some(h=>h.product===p.id&&h.can_apply_redeem));
    if(!products.length){panel.append(this.node('p','暂无可赎回的持仓。'));return;}
    const form=document.createElement('form');form.innerHTML='<label>产品<select name="product" required><option value="">请选择产品</option></select></label><p class="wealth-chat-terms"></p><label>金额（元）<input name="amount" inputmode="decimal" maxlength="12" autocomplete="off" placeholder="例如 1000" required></label><p role="alert"></p><button class="primary" type="submit">下一步，核对方案</button>';
    for(const p of products)form.elements.product.append(new Option(p.name+' · R'+p.risk,p.id));form.elements.product.value=productId;
    form.elements.amount.value=amountText||(kind==='invest'&&BankWealthGuide.needs?.budget?String(BankWealthGuide.needs.budget/100):'');
    const terms=()=>{const p=products.find(p=>p.id===form.elements.product.value),h=redemption?.holdings.find(h=>h.product===p?.id);form.querySelector('.wealth-chat-terms').textContent=p?(kind==='redeem'?`当前持仓 ${yuan(h.amount_fen)} · 当前可申请 ${yuan(h.available_fen)} · 赎回T+${p.settlement_days}自然日到账。${p.fee_note}。按模拟本金结算，不是实时市值。`:`${yuan(p.min)}起购 · 最低持有${p.holding_days}天 · 赎回T+${p.settlement_days}自然日到账。${p.fee_note}。不保本；追加申购重算整笔持有期。`):'';};form.elements.product.onchange=terms;terms();
    form.onsubmit=e=>{e.preventDefault();if(busy)return;act(async()=>{const error=form.querySelector('[role=alert]');error.textContent='';try{
      if(moneyHidden)throw Error('请先显示金额。');const id=form.elements.product.value,text=form.elements.amount.value.trim(),amount=BankTransfer.amount(text);await refresh();
      if(identity!==JSON.stringify(state.identity||{}))throw Error('账户已变化，请重新选择产品。');
      const p=state.products.find(p=>p.id===id),reason=wealthOrderCheck(kind,p,state.account,state.holdings,amount);
      if(reason==='assessment'){this.pendingOrder={kind,productId:id,amountText:text};return this.assessment();}
      if(reason)throw Error(reason);
      const response=await api('chat',{text:`规则：${kind==='redeem'?'赎回':'申购'}${p.name}${(amount/100).toFixed(2)}元`});
      form.querySelectorAll('button,input,select').forEach(n=>n.disabled=true);this.pendingOrder=null;
      await handleResult(response);await this.enter();
    }catch(err){error.textContent=err.message;}});};panel.append(form,this.button('暂不办理',async()=>{panel.querySelectorAll('input,select,button').forEach(x=>x.disabled=true);this.pendingOrder=null;message('已退出填写，没有提交购买或赎回。');}));this.follow();
  },
  async assessment(productId=''){
    await this.enter();await refresh();if(productId)this.pendingOrder={kind:'invest',productId,amountText:''};
    this.retire('.wealth-chat-assessment');
    const panel=this.card('对话内风险测评','答案仅提交本地服务，不发送给大模型。请按真实情况独立作答；公共演示账户请使用虚构资料。');panel.classList.add('wealth-chat-assessment');
    panel.dataset.assistanceStage='assessment';
    const schema=state.account.questionnaire,questions=schema.questions,draft={version:schema.version,choices:Array(questions.length).fill(null)};this.assessmentDraft=draft;
    let step=0,finished=false;const body=this.node('div');
    const demo=this.button('评审演示：一键测评 C5',async()=>complete('assessment/demo',{demo:true}));
    panel.append(this.node('small','一年有效；本地参考问卷非统一官方试卷。演示一键结果不代表真实风险能力。'),demo,body);
    const complete=async(path,data)=>{
      if(finished)return;
      const result=await api(path,data);await refresh();
      if(!result.assessment?.valid){body.prepend(this.node('p',result.message,'notice'));return;}
      finished=true;panel.dataset.assistanceStage='assessment-done';this.assessmentDraft=null;demo.disabled=true;body.replaceChildren(this.node('p',result.message,'notice'));
      const a=result.assessment;
      if(a.eligible&&!a.lowest)body.append(this.button(this.resumeAdvice?'继续刚才的闲钱安排':this.pendingOrder?'继续刚才的申购':'查看可选产品',async()=>{if(this.resumeAdvice){this.resumeAdvice=false;return this.arrange();}const intent=this.pendingOrder;this.pendingOrder=null;if(intent)return this.order(intent.kind,intent.productId,intent.amountText);if(BankWealthGuide.pendingGuide){BankWealthGuide.pendingGuide=false;return BankWealthGuide.showSelection();}return this.products();},true));
      else body.append(this.node('p','本项目暂停申购，可以继续查看产品和持仓。'));
      body.append(this.button('返回理财操作',()=>{this.pendingOrder=null;return this.start();}));this.follow();
    };
    const render=()=>{
      panel.dataset.assistanceStage=step<questions.length?'assessment':'assessment-confirm';
      panel.dataset.assistanceStep=String(step+1);panel.dataset.assistanceTotal=String(step<questions.length?questions.length:questions.length+1);
      body.replaceChildren();
      const progress=this.node('p',`第 ${Math.min(step+1,questions.length)} / ${questions.length} 题 · 可返回修改`,'muted');body.append(progress);
      if(step<questions.length){const q=questions[step];body.append(this.node('h4',q.title));const choices=this.node('div',undefined,'wealth-chat-choices');
        q.options.forEach((text,i)=>{const b=this.button(text,async()=>{draft.choices[step]=i;step++;render();});b.setAttribute('aria-pressed',String(draft.choices[step]===i));choices.append(b);});body.append(choices);
      }else{
        progress.textContent='20题已完成 · 最后确认';
        const form=document.createElement('form');form.innerHTML='<label>你是否具备完全民事行为能力？<select name="capacity" required><option value="">请选择</option><option value="yes">是</option><option value="no">否／不确定</option></select></label><label class="wealth-chat-attestation"><input name="truthful" type="checkbox" required>我已独立如实填写，理解本测评仅为演示，情况重大变化时应重新测评。</label><p role="alert"></p><button class="primary">提交并查看结果</button>';
        form.onsubmit=e=>{e.preventDefault();if(busy)return;act(async()=>{try{await complete('assessment',{answers:{...draft,capacity:form.elements.capacity.value==='yes',truthful:form.elements.truthful.checked}});}catch(err){form.querySelector('[role=alert]').textContent=err.message;}});};body.append(form);
      }
      if(step>0)body.append(this.button('上一步',async()=>{step--;render();}));
      body.append(this.button('暂不测评',async()=>{finished=true;panel.dataset.assistanceStage='cancelled';this.pendingOrder=null;this.assessmentDraft=null;panel.replaceChildren(this.node('p','已退出测评，没有更改测评等级或提交购买。'),this.button('返回理财操作',()=>this.start()));}));this.follow();
    };render();this.follow();
  },
  renderPlan(plan){
    this.retire('.wealth-chat-authorization');document.body.classList.remove('wealth-inline-plan');
    if(!plan||!['invest','redeem'].includes(plan.kind))return;
    document.body.classList.add('wealth-inline-plan');
    if(plan.status!=='pending'){
      const actions=this.node('div',undefined,'wealth-chat-actions');
      actions.append(this.button('完成，继续对话',async()=>{if(currentPlan?.id!==plan.id)return toast('当前业务已变化，请查看最新办理进度。');renderPlan(null);$('#chat-input').focus();}),this.button('查看持仓',()=>this.products({holdings:true})),this.button('继续看看产品',()=>this.products()));
      $('#messages').lastElementChild?.append(actions);return;
    }
    const panel=this.node('section',undefined,'wealth-chat-card wealth-chat-authorization');panel.setAttribute('aria-label','理财确认与强验证');
    panel.dataset.assistanceStage='authorization';
    const host=$('#messages').lastElementChild;if(!host)return;host.append(panel);
    panel.append(this.node('h3','核对'+(plan.kind==='redeem'?'赎回':'申购')),this.node('p',plan.name+' · '+yuan(plan.amount)),this.node('p',plan.details||''),this.node('p',plan.policy_reason||'确认后仍须通过模拟验证码验证。','notice'));
    const product=state.products.find(p=>p.id===plan.target);if(product)panel.append(this.node('p',`最低持有${product.holding_days}天；赎回T+${product.settlement_days}自然日到账。${product.fee_note}。不保本；追加申购重算整笔持有期，模拟仅记本金。`));
    panel.append(this.node('small','方案10分钟内有效，以服务端时间和最终核验为准。验证码仅为本地演示，不发送真实短信。'));
    const form=document.createElement('form');form.innerHTML='<label>模拟验证码<input name="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="off" placeholder="输入6位演示码" required></label><p role="status"></p><p role="alert"></p><button type="submit" class="primary">确认并执行模拟操作</button>';
    const hint=form.querySelector('[role=status]'),error=form.querySelector('[role=alert]');
    const current=()=>currentPlan?.id===plan.id&&currentPlan.status==='pending';
    const challenge=this.button('获取演示验证码',async()=>{if(!current())return toast('方案已变化，请核对最新业务。');if(moneyHidden)return toast('请先显示金额。');const result=await api('challenge',{plan_id:plan.id});hint.textContent=result.demo_code?'演示码：'+result.demo_code+'（2分钟有效，请手动输入）':result.message;});
    form.prepend(challenge);
    form.onsubmit=e=>{e.preventDefault();if(busy)return;if(!current())return toast('该方案已失效，请核实最新状态。');if(moneyHidden)return toast('请先显示金额。');const code=form.elements.code.value;form.elements.code.value='';act(async()=>{try{error.textContent='';await handleResult(await api('confirm',{plan_id:plan.id,confirmed:true,code}));await this.enter();}catch(err){error.textContent=err.message;}});};
    panel.append(form,this.button('取消本次操作',async()=>{if(!current())return toast('该方案已变化。');await handleResult(await api('cancel',{plan_id:plan.id}));await this.enter();}));
    document.querySelectorAll('.review-options').forEach(n=>n.remove());this.follow();
  }
};
async function awaitAdviceClose(){return api('chat',{text:'退出理财建议'});}
BankWealth.showPicker=(text='')=>WealthChat.start(text);
BankWealth.showProducts=()=>WealthChat.products();
BankWealth.showAssessment=(id='')=>WealthChat.assessment(id);
BankWealth.openOrder=(kind,id='')=>WealthChat.order(kind,id);
BankWealth.showGold=()=>WealthChat.order('invest','p4');
const originalWealthRenderPlan=renderPlan;
renderPlan=function(plan){originalWealthRenderPlan(plan);WealthChat.renderPlan(plan);};
const originalWealthReviewOptions=renderReviewOptions;
renderReviewOptions=function(plan){
  if(plan&&['invest','redeem'].includes(plan.kind)&&$('.wealth-chat-authorization:not(.wealth-chat-retired)'))return;
  return originalWealthReviewOptions(plan);
};
const originalWealthHandleResult=handleResult;
handleResult=async function(result){
  const inlineProducts=result.view==='wealth'&&!result.plan;
  await originalWealthHandleResult(inlineProducts?{...result,view:'overview'}:result);
  if(result.wealth_advice)WealthChat.renderAdvice(result);
  if(result.wealth_welcome)WealthChat.renderWelcome(result.wealth_welcome);
  if(result.advice_closed){WealthChat.retire('.wealth-chat-advice');WealthChat.resumeAdvice=false;}
  if(inlineProducts)await WealthChat.products({holdings:result.query_topic==='holdings_query'});
};
const originalWealthReview=openReviewDialog;
openReviewDialog=function(mode='review'){
  if(['invest','redeem'].includes(currentPlan?.kind)&&currentPlan.status==='pending'&&mode!=='edit'){
    const panel=$('.wealth-chat-authorization:not(.wealth-chat-retired)');if(panel){openAssistant();panel.closest('.message')?.classList.remove('compact-older');panel.scrollIntoView({block:'center',behavior:'smooth'});return;}
  }return originalWealthReview(mode);
};
document.addEventListener('bank-state',()=>{
  // A session/account switch must never retain an intent from a different identity.
  const identity=JSON.stringify(state.identity||{});
  if(WealthChat.identity!==undefined&&WealthChat.identity!==identity){WealthChat.pendingOrder=null;WealthChat.assessmentDraft=null;WealthChat.retire('.wealth-chat-card');}
  WealthChat.identity=identity;
});
document.addEventListener('bank-chat-reset',()=>{WealthChat.pendingOrder=null;WealthChat.assessmentDraft=null;WealthChat.resumeAdvice=false;WealthChat.comparison.clear();});
}

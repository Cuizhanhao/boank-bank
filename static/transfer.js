'use strict';
const BankTransfer={
  selectedContact:null,
  bankMark(c){
    const known=c.bank_code==='poan';
    return `<span class="recipient-bank-logo" aria-label="${known?'泊岸演示银行标志':'银行未填写'}"><svg viewBox="0 0 40 40" aria-hidden="true"><path d="M5 15L20 6l15 9M7 17h26M10 20v10m10-10v10m10-10v10M6 34h28" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg></span>`;
  },
  askAmount(id){
    const c=state.contacts.find(c=>c.id===id);if(!c||busy)return;
    this.selectedContact=id;
    document.querySelectorAll('.recipient-picker,.transfer-amount-card').forEach(p=>p.remove());
    message(`转给${c.name}${c.alias?'（'+c.alias+'）':''}，请问要转多少元？`);
    const form=document.createElement('form');form.className='transfer-amount-card';
    form.innerHTML='<label>转账金额（元）<input name="amount" inputmode="decimal" placeholder="0.00" required autocomplete="off"></label><label>转账备注（选填）<input name="memo" maxlength="60" autocomplete="off"></label><div class="memo-chips"></div><p role="alert"></p><button class="primary">下一步，核对转账</button><button type="button" class="text-button">更换收款人</button>';
    for(const value of [...new Set(['房租','生活费','餐费','还款',...(state.transfer_memos||[])])].slice(0,10)){
      const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=value;b.onclick=()=>form.elements.memo.value=value;form.querySelector('.memo-chips').append(b);
    }
    form.querySelector('.text-button').onclick=()=>this.showPicker();
    form.onsubmit=e=>{e.preventDefault();if(busy)return;try{this.amount(form.elements.amount.value.trim());const memo=form.elements.memo.value.trim();chat(this.resolveAmount(form.elements.amount.value.trim()+'元'),{memo});}catch(error){form.querySelector('[role=alert]').textContent=error.message;}};
    $('#messages').lastElementChild.append(form);form.elements.amount.focus();
  },
  resolveAmount(text){
    if(!this.selectedContact)return text;
    const match=text.trim().match(/^(?:转|转账)?\s*(\d+(?:\.\d{1,2})?)\s*(?:元|块)?[。！!]?$/);
    const id=this.selectedContact;
    this.selectedContact=null;
    document.querySelectorAll('.transfer-amount-card').forEach(p=>p.remove());
    if(!match)return text;
    this.awaitReview=true;
    const c=state.contacts.find(c=>c.id===id);
    return this.phrase(c,match[1],'instant','');
  },
  contactLabel(c){return [c.name,c.alias&&c.alias!==c.name?c.alias:'',c.phone,'尾号 '+c.tail].filter(Boolean).join(' · ');},
  memoSuggestions(){const box=$('#transfer-memo-options');box.replaceChildren();for(const [label,values] of [['常用备注',['房租','生活费','餐费','还款','工资','红包']],['最近用过',state.transfer_memos||[]]]){if(!values.length)continue;const row=document.createElement('div');row.className='memo-chips';const title=document.createElement('small');title.textContent=label;row.append(title);for(const value of [...new Set(values)]){const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=value;button.onclick=()=>{$('#transfer-memo').value=value;$('#transfer-memo').focus();};row.append(button);}box.append(row);}},
  wantsPicker(text){return /^(?:请)?(?:我想|我要|我想要|帮我|给我)?(?:转账|转帐|转钱)(?:吧|。|！|!)?$/.test(text.trim());},
  showPicker(){
    this.selectedContact=null;openAssistant();
    document.querySelectorAll('.transfer-amount-card').forEach(p=>p.remove());
    document.querySelectorAll('.recipient-picker').forEach(p=>p.remove());
    message('请选择收款人，或新增本地模拟收款人。选好后再填写金额，资金操作仍需确认。');
    const card=document.createElement('section');card.className='recipient-picker';card.setAttribute('aria-label','选择或新增收款人');
    const list=document.createElement('div');list.className='recipient-list';
    if(typeof TransferImage!=='undefined'&&TransferImage.open){
      const imageButton=document.createElement('button');imageButton.type='button';imageButton.className='secondary';
      imageButton.textContent='图片转账 · 上传截图或回执';imageButton.onclick=()=>TransferImage.open();list.append(imageButton);
    }
    for(const c of state.contacts){
      const button=document.createElement('button');button.type='button';button.className='secondary';
      button.classList.add('recipient-bank-row');
      button.innerHTML=this.bankMark(c)+`<span class="recipient-bank-info"><b>${esc(c.name)}${c.alias?' · '+esc(c.alias):''}</b><small>${c.bank_code==='poan'?'泊岸演示银行':'银行未填写'} · 尾号 ${esc(c.tail)}</small></span><span aria-hidden="true">›</span>`;
      button.onclick=()=>BankTransfer.askAmount(c.id);list.append(button);
    }
    const details=document.createElement('details');const summary=document.createElement('summary');summary.textContent='＋ 新增收款人';details.append(summary);
    const form=document.createElement('form');
    form.innerHTML='<p class="muted">仅保存本地模拟联系人，不验证真实银行账户。请填写虚构信息。</p><label>收款人姓名<input name="name" required minlength="2" maxlength="20" autocomplete="off"></label><label>模拟手机号<input name="phone" required inputmode="numeric" pattern="1[3-9][0-9]{9}" maxlength="11" autocomplete="off"></label><label>模拟账户尾号（4位）<input name="tail" required inputmode="numeric" pattern="[0-9]{4}" maxlength="4" autocomplete="off"></label><p role="alert" class="recipient-error"></p><button class="primary" type="submit">确认保存并选用，不转账</button>';
    const aliasLabel=document.createElement('label');aliasLabel.textContent='收款人备注（选填）';const aliasInput=document.createElement('input');aliasInput.name='alias';aliasInput.maxLength=20;aliasInput.placeholder='例如：房东、同事';aliasLabel.append(aliasInput);form.querySelector('.recipient-error').before(aliasLabel);
    form.onsubmit=e=>{e.preventDefault();if(busy)return;const values=new FormData(form);const save=form.querySelector('button');save.disabled=true;
      act(async()=>{try{const result=await api('contacts/add',{name:values.get('name').trim(),phone:values.get('phone').trim(),tail:values.get('tail').trim(),alias:values.get('alias').trim(),bank_code:values.get('bank_code'),confirmed:true});await refresh();card.remove();message(result.message);setTimeout(()=>BankTransfer.askAmount(result.contact_id),0);}catch(error){form.querySelector('.recipient-error').textContent=error.message;}finally{save.disabled=false;}});
    };
    const bankLabel=document.createElement('label');bankLabel.innerHTML='收款银行<select name="bank_code"><option value="unknown">未填写</option><option value="poan">泊岸演示银行（虚构）</option></select>';form.querySelector('.recipient-error').before(bankLabel);
    details.append(form);card.append(list,details);$('#messages').lastElementChild.append(card);$('#messages').scrollTop=$('#messages').scrollHeight;
  },
  amount(value){
    if(!/^\d+(?:\.\d{1,2})?$/.test(value))throw Error('金额请填阿拉伯数字，最多两位小数，不使用逗号或科学计数法。');
    const [whole,fraction='']=value.split('.');const amount=Number(whole)*100+Number(fraction.padEnd(2,'0'));
    if(!Number.isSafeInteger(amount)||amount<=0||amount>100000000)throw Error('金额须在0.01元至100万元之间。');
    return amount;
  },
  phrase(contact,amount,mode,due){
    if(!contact)throw Error('请选择一位已登记收款人。');
    const fen=this.amount(amount);
    if(mode==='scheduled'&&!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(due))throw Error('请选择预约日期和时间（北京时间）。');
    return `规则：${mode==='scheduled'?'预约'+due.replace('T',' ')+' ':''}给${contact.name}转账${(fen/100).toFixed(2)}元`;
  },
  review(plan,money){
    const r=plan.transfer_review;if(!r)return '';
    const e=BankAnswers.escape;
    const intent=r.intent;
    let html=`<section class="transfer-review" aria-label="转账核对清单"><div class="transfer-review-head"><b>转账核对清单</b><span>仅模拟 · 未连接银行</span></div><dl><dt>付款账户</dt><dd>${e(r.payer)}</dd>${r.payee?.alias&&r.payee.alias!==r.payee.name?`<dt>收款人备注</dt><dd>${e(r.payee.alias)}</dd>`:''}${plan.memo?`<dt>转账备注</dt><dd>${e(plan.memo)}</dd>`:''}<dt>模拟手续费</dt><dd>${money(r.fee)}</dd>`;
    if(plan.status==='pending')html+=`<dt>当前可用</dt><dd>${money(r.available)}</dd>${r.scheduled?'':`<dt>转出后预计可用</dt><dd>${money(r.after_transfer)}</dd><dt>本次后当日累计</dt><dd>${money(r.daily_after)}</dd>`}`;
    html+='</dl>';
    if(intent)html+='<div class="transfer-warning"><b>'+e(intent.label)+(intent.large?' · '+e(intent.large_label):'')+'</b><p>'+e(intent.basis)+'</p><p>'+e(intent.warning)+'</p></div>';
    if(plan.status==='pending'){
      html+=`<p class="transfer-gate">${plan.level==='red'?'需确认 + 模拟验证码（无需支付密码）':'需确认 + 六位支付密码'}</p><p class="muted">${e(r.note)}</p>`;
      if(r.duplicate_matches.length)html+=`<div class="transfer-warning" role="status"><b>可能重复转账，请先核对</b><p>近10分钟内已有${r.duplicate_matches.length}笔同收款人、同金额的已记账转账。本次是新指令，不会自动去重。</p><p>最近回执：${e(r.duplicate_matches[0].id)}</p></div>`;
    }
    return html+'</section>';
  }
};
if(typeof module!=='undefined')module.exports=BankTransfer;

function installTransfer(){
  const entry=document.querySelector('#overview-view .actions button');
  entry.removeAttribute('data-prompt');entry.id='transfer-open';entry.querySelector('small').textContent='即时 / 预约 · 先核对后转账';
  const dialog=document.createElement('dialog');dialog.id='transfer-dialog';dialog.setAttribute('aria-labelledby','transfer-title');
  dialog.innerHTML=`<div class="transfer-dialog-head"><div><span>SMART TRANSFER / 本地模拟</span><h2 id="transfer-title">把钱转给对的人</h2></div><button type="button" class="secondary" id="transfer-close">关闭</button></div><div class="transfer-dialog-body"><p>可直接对助手说「给房东转账500元」，也可填写下面的信息。此处仅生成待核对方案，不扣款。</p><ol class="transfer-progress"><li>填写需求</li><li>核对与验证</li><li>查看模拟回执</li></ol><form id="transfer-form"><label>收款人<select id="transfer-contact" name="contact" required><option value="">请选择已登记收款人</option></select></label><p class="muted" id="transfer-contact-detail">支持在对话中按姓名、已登记手机号或联系人备注识别；不自动新增陌生收款人。</p><label>金额（元）<input id="transfer-amount" name="amount" type="text" inputmode="decimal" placeholder="0.00" autocomplete="off" required maxlength="12"></label><label>转账方式<select name="mode" id="transfer-mode"><option value="instant">即时转账</option><option value="scheduled">预约转账</option></select></label><label id="transfer-time-label" class="hidden">预约时间（北京时间，未来30天）<input type="datetime-local" name="due" id="transfer-due"></label><p class="transfer-estimate" id="transfer-estimate" role="status">请选择收款人并填写金额。</p><p class="muted">熟人即时转账日累计≤1,000元需确认；大额、陌生人及预约转账需模拟验证码。预约到期模拟执行，不冻结资金。</p><p class="muted">结构化填单使用本地规则，最终以服务端核对卡为准。验证码是演示流程，不是真实短信认证。</p><p class="transfer-error" id="transfer-error" role="alert"></p><button type="submit" class="primary">生成转账方案，不扣款</button><button type="button" class="text-button" id="transfer-natural">改用自然语言描述</button></form></div>`;
  document.body.append(dialog);
  const form=$('#transfer-form');
  const memoFields=document.createElement('section');memoFields.innerHTML='<label>转账备注（选填）<input id="transfer-memo" name="memo" maxlength="60" autocomplete="off" placeholder="这笔转账用于什么？"></label><div id="transfer-memo-options"></div>';$('#transfer-time-label').after(memoFields);
  function estimate(){
    const scheduled=$('#transfer-mode').value==='scheduled';$('#transfer-time-label').classList.toggle('hidden',!scheduled);$('#transfer-due').required=scheduled;
    const contact=state?.contacts.find(c=>c.id===$('#transfer-contact').value);
    $('#transfer-contact-detail').textContent=contact?BankTransfer.contactLabel(contact):'请明确选择收款人，不会默认选中或沿用上次对象。';
    try{
      const amount=BankTransfer.amount($('#transfer-amount').value);const stranger=contact&&!['c1','c2','c3'].includes(contact.id);const available=state?.account.available??state?.account.balance;
      $('#transfer-estimate').textContent=amount>available?'当前可用余额不足，请调整金额。':scheduled?'预约仅创建计划，到期由本地服务执行；请核对北京时间。':`预计转出后可用 ${yuan(available-amount)}；${stranger?'新增收款人关系未经核验，需模拟验证码。':(state?.daily||0)+amount>100000?'累计超出1,000元，需模拟验证码。':'累计不超过1,000元，仅需确认。'}`;
    }catch{$('#transfer-estimate').textContent='请输入0.01元至100万元的金额，最多两位小数。';}
  }
  BankTransfer.open=(contactId='')=>{
    if(!state)return toast('正在读取账户，请稍后再试。');
    if(moneyHidden)return toast('当前为隐私模式，请先显示金额再填写转账。');
    if(!contactId)return BankTransfer.showPicker();
    form.reset();$('#transfer-error').textContent='';
    $('#transfer-contact').innerHTML='<option value="">请选择已登记收款人</option>'+state.contacts.map(c=>`<option value="${esc(c.id)}">${esc(BankTransfer.contactLabel(c))}</option>`).join('');
    $('#transfer-contact').value=contactId;
    BankTransfer.memoSuggestions();estimate();dialog.showModal();
  };
  entry.onclick=()=>BankTransfer.open();
  form.addEventListener('input',estimate);form.addEventListener('change',estimate);
  $('#transfer-close').onclick=()=>dialog.close();
  $('#transfer-natural').onclick=()=>{dialog.close();openAssistant();toast('请描述收款人、金额；如需预约，请同时说明日期和时间。');};
  form.onsubmit=e=>{
    e.preventDefault();if(busy){$('#transfer-error').textContent='助手正在处理上一条请求，请稍后再试。';return;}
    try{const text=BankTransfer.phrase(state.contacts.find(c=>c.id===$('#transfer-contact').value),$('#transfer-amount').value,$('#transfer-mode').value,$('#transfer-due').value);const memo=$('#transfer-memo').value.trim();dialog.close();chat(text,{preserveDraft:true,memo});}
    catch(error){$('#transfer-error').textContent=error.message;}
  };
  $('#privacy-toggle').addEventListener('click',()=>{if(moneyHidden&&dialog.open)dialog.close();});
  function expiry(){const node=$('#transfer-expiry');if(!node||!currentPlan)return;const remaining=Math.ceil((Date.parse(currentPlan.expires)-Date.now())/1000);node.textContent=remaining>0?`方案剩余 ${Math.floor(remaining/60)}分${remaining%60}秒；按服务端时间重新校验。`:'方案已过期，请重新发起，尚未扣款。';if(remaining<=0){if($('#confirm-plan'))$('#confirm-plan').disabled=true;if($('#challenge'))$('#challenge').disabled=true;}}
  setInterval(expiry,1000);
}
if(typeof document!=='undefined')document.addEventListener('DOMContentLoaded',installTransfer);
if(typeof document!=='undefined'){
  document.addEventListener('submit',e=>{
    if(e.target.id==='chat-form'&&BankTransfer.selectedContact){
      const input=$('#chat-input');input.value=BankTransfer.resolveAmount(input.value);
    }
  },true);
  document.addEventListener('bank-state',()=>{
    if(BankTransfer.awaitReview&&currentPlan?.status==='pending'&&currentPlan?.kind==='transfer'){
      BankTransfer.awaitReview=false;
      // Keep the proposal in the conversation; the user opens authorization explicitly.
      if(typeof followConversation==='function')followConversation(true);
    }
  });
}

const BankWealth={
  wantsPicker(text){
    if((typeof state==='undefined'||!state?.planner?.provider||state.planner.provider==='rules')&&typeof BankWealthGuide!=='undefined'&&BankWealthGuide.wantsGuide(text))return true;
    const value=text.trim().replace(/[，,。！？!?\s]/g,'');
    return /^(?:请)?(?:我想要|我想|我要|想|帮我|给我)?(?:办理|做|买点|买一些|买|了解一下|了解|看看|看一下)?(?:理财|理财产品|投资理财)(?:吧|业务)?$/.test(value);
  },
  showPicker(){
    message('可以，我陪你从了解风险开始，再选择适合自己用款计划的产品。');
    const host=$('#messages').lastElementChild;host.classList.add('wealth-answer');
    const guide=document.createElement('section');guide.className='answer-guide-card';guide.setAttribute('aria-label','理财办理指引');
    const title=document.createElement('h3');title.textContent='购买前，先了解这两件事';guide.append(title);
    const steps=document.createElement('ol');steps.className='answer-steps';
    const addStep=(heading,description,label,action)=>{const li=document.createElement('li'),strong=document.createElement('strong'),p=document.createElement('p'),button=document.createElement('button');strong.textContent=heading;p.textContent=description;button.type='button';button.className='answer-action-link';button.textContent=label;button.onclick=()=>{if(!busy)act(action);};li.append(strong,p,button);steps.append(li);};
    const assessed=state.account.assessment?.valid;
    addStep('了解自己的风险承受能力',assessed?`当前测评为 C${state.account.risk}，仍需核对产品风险与用款期限。`:'购买前需要完成有效风险测评。请按实际情况作答，不必为了购买而提高等级。',assessed?'查看测评情况':'去做风险测评',assessed?async()=>handleResult(await api('chat',{text:'查看风险测评结果'})):()=>BankWealth.showAssessment());
    addStep('看清产品，再决定是否购买','重点查看风险等级、最低持有期、赎回到账时间和费用。你也可以先分析收支，不必马上购买。','查看产品与规则',()=>BankWealth.showProducts());guide.append(steps);
    const note=document.createElement('aside');note.className='answer-guide-note';const nt=document.createElement('strong');nt.textContent='温馨提示';const np=document.createElement('p');np.textContent='当前为模拟业务，产品不保本。筛选或查看不等于购买；申购仍需核对、确认与验证。';note.append(nt,np);guide.append(note);host.append(guide);
    const card=document.createElement('section');card.className='wealth-picker';card.setAttribute('aria-label','理财操作选项');
    for(const [label,action]of [['帮我安排闲钱',()=>BankWealthGuide.analyzeCashflow()],['为一个目标存钱',()=>BankAssistantServices.goal()],['先看看产品',()=>BankWealth.showProducts()]]){
      const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=label;
      button.onclick=()=>{if(busy)return toast('正在处理，请稍候。');act(action);};card.append(button);
    }
    const more=document.createElement('details'),summary=document.createElement('summary');summary.textContent='持仓、黄金与自主筛选';more.append(summary);
    for(const [label,action]of [['我的持仓 / 赎回',async()=>{await BankWealth.showProducts();$('#holdings').scrollIntoView({block:'center'});}],['黄金专区',()=>BankWealth.showGold()],['直接按需求筛选',()=>BankWealthGuide.start()]]){const b=document.createElement('button');b.type='button';b.className='text-button';b.textContent=label;b.onclick=()=>{if(!busy)act(action);};more.append(b);}card.append(more);
    host.append(card);
    const related=document.createElement('section');related.className='answer-related';const rh=document.createElement('h3');rh.textContent='您可能还想了解';related.append(rh);
    for(const [label,action]of [['查询我的风险测评情况',()=>chat('查看风险测评结果',{preserveDraft:true})],['购买理财的流程',()=>{message('先完成有效测评，再了解产品风险、期限和费用。选择产品并填写金额后，核对操作详情，完成确认与验证。只有服务端返回的结果才代表业务状态。');}],['不知道怎么选？分析我的收支',()=>act(()=>BankWealthGuide.analyzeCashflow())]]){const b=document.createElement('button');b.type='button';b.className='answer-action-link';b.textContent=label;b.onclick=()=>{if(!busy)action();};related.append(b);}host.append(related);
    $('#messages').scrollTop=$('#messages').scrollHeight;
  },
  async showAssessment(productId=''){
    BankWealth.assessmentProduct=productId;
    await refresh();await setView('assessment');
    $('#assistant-focus-dialog')?.close();document.body.classList.remove('assistant-open');
    renderRiskQuestionnaire();$('#assessment').reset();$('#assessment-result').textContent='';
    $('#assessment-continue').classList.add('hidden');
    $('#assessment-view').scrollIntoView({block:'start'});
  },
  async showProducts(){
    await refresh();await setView('wealth');
    $('#assistant-focus-dialog')?.close();document.body.classList.remove('assistant-open');
    ($('#wealth-guide-toolbar')||$('#products')).scrollIntoView({block:'start',behavior:'smooth'});
  },
  async showGold(){
    await refresh();if(moneyHidden)return toast('请先显示金额，再查看黄金专区。');
    let dialog=$('#gold-dialog');if(dialog?.open)return;
    if(!dialog){dialog=document.createElement('dialog');dialog.id='gold-dialog';dialog.setAttribute('aria-label','黄金专区');document.body.append(dialog);}
    const product=state.products.find(p=>p.id==='p4');if(!product)return toast('黄金产品尚未加载，请刷新后重试。');
    const holding=state.holdings.find(h=>h.product==='p4')?.amount||0;
    dialog.innerHTML='<div class="gold-eyebrow">GOLD / 本地模拟</div><h2>黄金专区</h2><p>为你的模拟资产增加一种选择</p><div class="gold-summary"><span>黄金配置 · 演示风险 R3</span><h3>'+yuan(holding)+'</h3><small>模拟持仓本金 · 非实时市值</small></div><p>100元起购，按金额申购；赎回为模拟T+1自然日结算。</p><p class="muted">无实时金价、克数持仓或收益计算。不支持实物提金，不承诺保本。当前演示按本金结算，不代表真实黄金交易盈亏。</p><div class="plan-buttons"><button type="button" class="primary" id="gold-buy">模拟申购</button><button type="button" class="secondary" id="gold-redeem">模拟赎回</button></div><p class="muted">申购需匹配风险测评；申购、赎回均须确认及模拟验证码。</p><button type="button" class="text-button" id="gold-products">查看全部理财产品 / 风险测评</button><button type="button" class="text-button" id="gold-close">返回对话</button>';
    $('#gold-buy').onclick=()=>{if(busy)return;dialog.close();act(()=>BankWealth.openOrder('invest','p4'));};
    $('#gold-redeem').disabled=holding<=0;$('#gold-redeem').onclick=()=>{if(busy)return;dialog.close();act(()=>BankWealth.openOrder('redeem','p4'));};
    $('#gold-products').onclick=()=>{dialog.close();act(()=>BankWealth.showProducts());};$('#gold-close').onclick=()=>dialog.close();dialog.showModal();
  },
  async openOrder(kind,productId=''){
    await refresh();
    if(kind==='invest'&&(!state.account.assessment?.valid||Date.parse(state.account.assessment.expires_at)<=Date.now())){toast('请先完成一年内有效的风险测评。');return BankWealth.showAssessment(productId);}
    if(kind==='invest'&&(state.account.assessment.lowest||!state.account.assessment.eligible))return toast('当前风险测评不满足申购条件，可继续查看产品与持仓。');
    if(moneyHidden)return toast('请先显示金额，再填写理财需求。');
    let dialog=$('#wealth-order-dialog');if(dialog?.open)return;
    if(!dialog){dialog=document.createElement('dialog');dialog.id='wealth-order-dialog';document.body.append(dialog);}
    dialog.replaceChildren();dialog.setAttribute('aria-label',kind==='redeem'?'模拟理财赎回':'模拟理财申购');
    const heading=document.createElement('h2');heading.textContent=kind==='redeem'?'模拟赎回':'模拟申购';dialog.append(heading);
    const note=document.createElement('p');note.className='muted';note.textContent='请选择产品与金额，提交后还需核对及模拟验证码。申购需风险测评，赎回受持仓及持有期限制。';dialog.append(note);
    const products=state.products.filter(p=>kind!=='redeem'||state.holdings.some(h=>h.product===p.id&&h.amount>0));
    if(!products.length){const empty=document.createElement('p');empty.textContent='暂无可选择的模拟持仓，请先查询产品。';dialog.append(empty);}
    else{
      const form=document.createElement('form');
      form.innerHTML='<label>理财产品<select name="product" required><option value="">请选择产品</option></select></label><p class="muted wealth-product-note"></p><label>金额（元）<input name="amount" inputmode="decimal" autocomplete="off" maxlength="12" required placeholder="请输入金额"></label><p class="wealth-order-error" role="alert"></p><button type="submit" class="primary">生成待核对方案，不执行</button>';
      const select=form.elements.product;
      for(const p of products)select.append(new Option(p.name+' · R'+p.risk,p.id));
      select.value=products.some(p=>p.id===productId)?productId:'';
      if(kind==='invest'&&typeof BankWealthGuide!=='undefined'&&BankWealthGuide.needs)form.elements.amount.value=BankWealthGuide.needs.budget/100;
      const update=()=>{const p=products.find(p=>p.id===select.value);let amount=0;try{amount=BankTransfer.amount(form.elements.amount.value.trim());}catch(_){}
        const available=state.account.available??state.account.balance;
        form.querySelector('.wealth-product-note').textContent=p?`${p.description}。最低持有 ${p.holding_days} 天，期满需主动申请赎回，模拟 T+${p.settlement_days} 自然日到账。${p.fee_note}。${kind==='redeem'?'当前持仓 '+yuan(state.holdings.find(h=>h.product===p.id).amount):'起购 '+yuan(p.min)+'；当前可用 '+yuan(available)+(amount?'；申购后预计可用 '+yuan(available-amount):'')}。追加申购将重算整笔持仓持有期，模拟仅记录本金，不计算收益。`:'';};
      form.elements.amount.oninput=update;
      select.onchange=update;update();
      form.onsubmit=e=>{e.preventDefault();if(busy)return toast('正在处理，请稍候。');
        try{const p=products.find(p=>p.id===select.value);if(!p)throw Error('请选择产品。');
          const amount=BankTransfer.amount(form.elements.amount.value.trim());
          if(kind==='invest'&&amount<p.min)throw Error('金额低于该产品起购金额。');
          if(kind==='invest'&&p.risk>state.account.risk)throw Error('产品风险等级高于你的测评等级，请选择匹配的产品。');
          if(kind==='invest'&&amount>(state.account.available??state.account.balance))throw Error('当前可用余额不足。');
          if(kind==='redeem'&&amount>state.holdings.find(h=>h.product===p.id).amount)throw Error('金额超过当前持仓。');
          dialog.close();chat(`规则：${kind==='redeem'?'赎回':'申购'}${p.name}${(amount/100).toFixed(2)}元`,{preserveDraft:true});
        }catch(error){form.querySelector('.wealth-order-error').textContent=error.message;}
      };dialog.append(form);
    }
    const close=document.createElement('button');close.type='button';close.className='text-button';close.textContent='返回';close.onclick=()=>dialog.close();dialog.append(close);dialog.showModal();
  },
  bindProducts(){
    document.querySelectorAll('#products .product').forEach((card,index)=>{
      const product=state?.products[index],button=card.querySelector('button');if(!product||!button)return;
      button.removeAttribute('data-prompt');button.textContent='申购';button.onclick=()=>{if(busy)return toast('正在处理，请稍候。');act(()=>BankWealth.openOrder('invest',product.id));};
    });
  }
};
if(typeof module!=='undefined')module.exports.BankWealth=BankWealth;
if(typeof document!=='undefined'){
  document.addEventListener('bank-state',()=>BankWealth.bindProducts());
  document.addEventListener('DOMContentLoaded',()=>BankWealth.bindProducts());
}

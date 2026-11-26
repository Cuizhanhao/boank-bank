'use strict';
const BankFollowup={
  identity:null,entryShown:false,
  node(...args){return BankInsights.node(...args);},
  button(label,run){return BankInsights.button(label,JSON.stringify(state?.identity||{}),run);},
  async open(path){await handleResult(await api(path,{}));},
  card(host,title,cls){document.querySelectorAll('.'+cls).forEach(n=>{const entry=n.closest?.('.service-entry-message');if(entry&&entry!==host)entry.remove();else n.remove();});const c=BankInsights.card(host,title);c.classList.add(cls,'service-followup-card');return c;},
  async action(item){
    if(item.action==='calendar')return BankFunds.calendar({days:7});
    if(item.action==='tracking')return BankFunds.tracking();
    if(item.action==='bills')return BillChat.open(item.args.start,item.args.end,true);
    if(item.action==='subscriptions')return handleResult(await api('chat',{text:'规则：查询订阅'}));
    if(item.action==='support')return this.open('support/query');
    if(item.action==='wealth')return this.open('wealth/review');
  },
  reminders(data,host,brief=false){
    if(!host||moneyHidden)return;
    const c=this.card(host,brief?'有几件事值得留意':'提醒中心','service-reminders-card');
    const renderItem=(item,target)=>{const row=this.node('article',undefined,'service-followup-row'),heading=this.node('strong',item.title);row.append(heading);if(item.priority===0&&item.status==='active')heading.classList.add('service-warning');BankInsights.note(row,item.detail);
      if(item.status==='active'){
        row.append(this.button('去核对',()=>this.action(item)));
        const more=BankInsights.detail(row,'稍后处理');
        for(const [action,label]of [['snooze','24小时后提醒'],['dismiss','关闭这条提醒']])more.append(this.button(label,async()=>{const result=await api('reminders/action',{id:item.id,action});this.reminders(result.service_reminders,host,brief);toast(result.message);await refresh();}));
      }else{
        BankInsights.note(row,({snoozed:'稍后提醒',dismissed:'已关闭',resolved:'当前不再触发'}[item.status]||item.status)+(item.until?' · '+item.until.slice(0,16).replace('T',' '):''));
        if(item.status!=='resolved')row.append(this.button('恢复提醒',async()=>{const r=await api('reminders/action',{id:item.id,action:'restore'});this.reminders(r.service_reminders,host);await refresh();}));
      }target.append(row);
    };
    data.active.slice(0,3).forEach(x=>renderItem(x,c));
    if(!data.active.length)BankInsights.note(c,'暂时没有待关注的提醒。');
    if(brief){if(data.active.length>3||data.history.length)c.append(this.button('全部提醒与处理记录',()=>this.open('reminders/query')));}
    else {if(data.active.length>3){const d=BankInsights.detail(c,'其余'+(data.active.length-3)+'条提醒');data.active.slice(3).forEach(x=>renderItem(x,d));}if(data.history.length){const d=BankInsights.detail(c,'已处理与稍后提醒');data.history.forEach(x=>renderItem(x,d));}BankInsights.note(c,data.notice);}
    BankInsights.finish(c);
  },
  support(items,host){
    if(!host||moneyHidden)return;const c=this.card(host,'人工处理记录','service-support-card');
    c.append(this.button('刷新回复',async()=>{const r=await api('support/query',{});this.support(r.support_tickets,host);}));
    if(!items.length)BankInsights.note(c,'暂无工单。需要协助时可说“转人工”。');
    for(const t of items){const row=this.node('article',undefined,'service-followup-row');row.append(this.node('strong',({open:'等待操作员',reviewed:'已回复',closed:'已结束'}[t.status]||t.status)));BankInsights.note(row,t.note);const d=BankInsights.detail(row,'工单信息');BankInsights.note(d,t.id+' · '+t.updated.slice(0,16).replace('T',' '));if(t.status==='reviewed')row.append(this.button(t.workflow?'确认意见，继续办理':'确认已阅',async()=>{const r=await api('support/resume',{id:t.id});await handleResult(r);c.remove();}));c.append(row);}
    BankInsights.finish(c);
  },
  wealth(data,host){
    if(!host||moneyHidden)return;const c=this.card(host,'理财持续跟进','service-wealth-card');
    BankInsights.line(c,'持仓本金',yuan(data.principal_fen));BankInsights.line(c,'当前可用现金',yuan(data.available_fen));
    if(data.principal_change_fen!==null)BankInsights.line(c,'较首次跟进的本金变化',yuan(data.principal_change_fen));
    BankInsights.note(c,'基线 '+data.baseline_at.slice(0,16).replace('T',' ')+' · 本金变化不是盈亏');
    for(const warning of data.warnings){const n=this.node('p',warning,'service-warning');c.append(n);}
    if(data.changes.length){const d=BankInsights.detail(c,'查看哪些持仓发生变化');for(const row of data.changes)BankInsights.line(d,row.name,yuan(row.change_fen));}
    if(data.goal){const g=data.goal,d=BankInsights.detail(c,g.name+' · '+g.due);d.open=true;BankInsights.line(d,'目标金额',yuan(g.required_fen));BankInsights.line(d,'现金参考缺口',yuan(g.shortfall_fen));const progress=this.node('progress');progress.max=100;progress.value=g.percent;progress.setAttribute('aria-label','现金对目标金额的参考覆盖率 '+g.percent+'%');d.append(progress);BankInsights.note(d,'现金参考覆盖率 '+g.percent+'%，不代表已经为目标存下这些钱。');
      if(g.can_check_date)d.append(this.button('检查用款日资金',()=>BankFunds.calendar({need_fen:g.required_fen,by_date:g.due})));
    }
    if(data.can_follow_goal&&!data.goal_followed)c.append(this.button('确认持续跟进当前目标',async()=>handleResult(await api('wealth/follow-goal',{action:'follow',confirmed:true}))));
    if(data.goal_followed){const d=BankInsights.detail(c,'管理目标跟进');d.append(this.button('停止跟进，不取消业务',async()=>handleResult(await api('wealth/follow-goal',{action:'stop',confirmed:true}))));}
    c.append(this.button('刷新近况',()=>this.open('wealth/review')),this.button('查看持仓与赎回',async()=>handleResult(await api('chat',{text:'规则：申请赎回'}))));
    const details=BankInsights.detail(c,'数据口径');BankInsights.note(details,data.notice);BankInsights.finish(c);
  },
  sync(){
    if(typeof state==='undefined'||!state?.service_reminders)return;
    const identity=JSON.stringify(state.identity||{});
    if(this.identity!==null&&this.identity!==identity){this.entryShown=false;document.querySelectorAll('.service-followup-card').forEach(n=>n.remove());}
    this.identity=identity;
    if(moneyHidden){document.querySelectorAll('.service-followup-card').forEach(n=>n.remove());return;}
    if(this.entryShown||currentView!=='overview'||document.querySelector('#messages .message.user'))return;
    this.entryShown=true;if(!state.service_reminders.active.length)return;
    // A single compact entry card, never a modal or financial action.
    const host=this.node('div',undefined,'message assistant service-entry-message');$('#messages').append(host);this.reminders(state.service_reminders,host,true);
  }
};
const beforeFollowupResult=handleResult;
handleResult=async function(result){await beforeFollowupResult(result);const host=$('#messages').lastElementChild;if(result.service_reminders)BankFollowup.reminders(result.service_reminders,host);if(result.support_tickets)BankFollowup.support(result.support_tickets,host);if(result.wealth_review)BankFollowup.wealth(result.wealth_review,host);if(result.goal_plan)host.append(BankFollowup.button('持续跟进这个目标',async()=>handleResult(await api('wealth/follow-goal',{action:'follow',confirmed:true}))));if(typeof followConversation==='function')followConversation();};
document.addEventListener('bank-state',()=>BankFollowup.sync());
document.addEventListener('DOMContentLoaded',()=>{const menu=document.querySelector('.conversation-menu-items');if(menu)for(const [label,path]of [['提醒中心','reminders/query'],['人工处理记录','support/query'],['理财持续跟进','wealth/review']]){const b=BankFollowup.node('button',label);b.type='button';b.onclick=()=>{if(busy)return;menu.closest('details').open=false;act(()=>BankFollowup.open(path));};menu.append(b);}BankFollowup.sync();});

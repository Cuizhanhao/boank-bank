'use strict';
toolNames.birthday_plan='生日预算与礼物预约';
function renderBirthdays(){
  if(!state)return;
  $('.version').textContent='COMPETITION LOCAL / 0.4';
  const needs=(state.workflows || []).filter(w=>['waiting','failed','paused'].includes(w.status)).length+(state.tickets || []).filter(t=>t.status==='reviewed').length+(state.birthdays || []).filter(b=>['blocked','expired'].includes(b.status)).length;
  $('#attention-count').textContent=needs?`${needs} 项需要处理`:'暂无待处理事项';
  $('#balance').textContent=yuan(state.account.available ?? state.account.balance);
  $('#reserve-note').textContent=`账面余额 ${yuan(state.account.balance)} · 生日预留 ${yuan(state.account.reserved || 0)}（不计利息）`;
  const labels={waiting:'已授权，等待预留',reserved:'已预留，等待模拟购买',completed:'模拟消费已记账，未真实下单',cancelled:'已取消',blocked:'受阻，预留已释放',expired:'已过期，预留已释放'};
  $('#birthday-list').innerHTML=(state.birthdays || []).map(b=>`<article class="task-card birthday-card"><div class="product-top"><b>${esc(b.name)} · ${esc(b.birthday)}</b><span class="badge">${labels[b.status] || esc(b.status)}</span></div><p>预算上限 ${yuan(b.budget)} · 固定模拟商品共 ${yuan(60000)}</p><ol class="birthday-steps"><li>已完成强验证演示与预约授权</li><li>${b.status==='waiting'?'待预留':'预留阶段已处理'} · ${esc(b.reserve_at.slice(0,16).replace('T',' '))}</li><li>${b.status==='completed'?'模拟消费已记账':'下单计划'} · ${esc(b.due.slice(0,16).replace('T',' '))}</li><li>${b.status==='completed'?'剩余预算已释放':'停止或完成后释放预留'}</li></ol>${b.reason?`<p class="notice">${esc(b.reason)}</p>`:''}${b.result?`<p>模拟消费 ${yuan(b.result.spent)}，释放余额 ${yuan(b.result.released)}。</p>${b.result.orders.map(o=>`<p class="muted">${esc(o.name)} · ${yuan(o.amount)} · ${esc(o.receipt)}</p>`).join('')}`:''}<p class="muted">北京时间 · 无真实商户订单或配送</p>${['waiting','reserved','blocked','expired'].includes(b.status)?`<button class="secondary" data-birthday-cancel="${esc(b.id)}">取消生日预约</button>`:''}</article>`).join('') || '<p class="muted">暂无生日预约。请明确联系人、日期和预算；不会根据关系备注擅自推测生日。</p>';
}
function installP2(){
  const note=document.createElement('p');note.id='reserve-note';note.className='muted';$('.balance-card').after(note);
  const section=document.createElement('section');section.id='birthday-section';section.className='panel padded';section.innerHTML='<div class="section-heading"><h2>生日心意</h2><span class="badge red">强验证演示</span></div><p>当月预留预算，生日前两天09:00模拟购买鲜花350元、蛋糕250元，余款释放。月初生日会提前到下单日预留；不接商户、不配送、不计利息。</p><form id="birthday-form" class="birthday-form"><label>生日对象<select name="contact"><option value="王芳">王芳 · 爱人</option><option value="张三">张三 · 房东</option><option value="李明">李明 · 同事</option></select></label><label>生日日期<input name="birthday" type="date" required></label><label>预算上限（元）<input name="budget" type="number" min="600" max="1000000" step="0.01" value="1000" required></label><button class="primary">预览生日计划</button></form><p class="muted">预览不扣款；确认前核对固定商品和执行时间。停止服务器时不执行，重启后超过下单时间24小时的任务失效。</p><div id="birthday-list"></div>';
  $('#services-view').append(section);
  const refreshTasks=document.createElement('button');refreshTasks.className='text-button';refreshTasks.textContent='刷新生日任务状态';refreshTasks.onclick=()=>act(refresh);$('#birthday-list').before(refreshTasks);
  $('#birthday-form').addEventListener('submit',e=>{e.preventDefault();const f=new FormData(e.target);chat(`规则：预约${f.get('contact')}生日${f.get('birthday')}，预算${f.get('budget')}元，订购鲜花和蛋糕`);});
  const cancel=document.createElement('dialog');cancel.innerHTML='<h2>取消生日预约？</h2><p>仅停止未完成的模拟购买并释放预留。已记账的模拟消费不能自动撤销。</p><button class="primary" id="birthday-confirm-cancel">确认取消预约</button> <button class="secondary" id="birthday-keep">保留预约</button>';document.body.append(cancel);let cancelID=null;
  section.addEventListener('click',e=>{const button=e.target.closest('[data-birthday-cancel]');if(button){cancelID=button.dataset.birthdayCancel;cancel.showModal();}});
  $('#birthday-keep').onclick=()=>cancel.close();$('#birthday-confirm-cancel').onclick=()=>{const id=cancelID;cancel.close();act(async()=>handleResult(await api('birthday/cancel',{id,confirmed:true})));};
  document.addEventListener('bank-state',renderBirthdays);renderBirthdays();
}
installP2();

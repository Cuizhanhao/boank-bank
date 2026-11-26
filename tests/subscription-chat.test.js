const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Element{
 constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.textContent='';this.className='';this.classList={add:(x)=>{this.className+=' '+x}};}
 append(...nodes){this.children.push(...nodes)}
 replaceChildren(...nodes){this.children=nodes}
 setAttribute(k,v){this[k]=v}
 scrollIntoView(){this.scrolled=true}
 querySelectorAll(selector){return this.children.flatMap(n=>[n,...n.querySelectorAll('*')]).filter(n=>selector==='*'||selector[0]==='.'?selector==='*'||n.className.split(' ').includes(selector.slice(1)):n.tag===selector)}
 querySelector(s){return this.querySelectorAll(s)[0]||null}
 get lastElementChild(){return this.children.at(-1)}
}
function setup(){
 const root=new Element('main'),host=new Element('article'),messages=new Element('div'),box=new Element('div'),calls=[];messages.append(host);root.append(messages,box);
 const c={document:{createElement:t=>new Element(t),querySelectorAll:s=>root.querySelectorAll(s),addEventListener(){}},$:s=>s==='#messages'?messages:s==='#plan-container'?box:{focus(){}},state:{identity:{name:'demo'}},currentPlan:null,busy:false,moneyHidden:false,yuan:n=>'¥'+n/100,toast:t=>calls.push(['toast',t]),message:(...x)=>calls.push(['message',...x]),act:async fn=>fn(),openReviewDialog:()=>calls.push(['dialog']),renderReviewOptions:()=>calls.push(['review']),renderPlan:p=>{c.currentPlan=p},handleResult:async r=>{if(r.plan)c.renderPlan(r.plan)},api:async(path,body)=>{calls.push(['api',path,body]);return {message:'结果'};}};
 vm.createContext(c);vm.runInContext(fs.readFileSync('static/subscription-chat.js','utf8')+'\nthis.ui=SubscriptionChat;',c);return {c,host,calls,box,root};
}
const plan={id:'p1',kind:'subscription_cancel',level:'yellow',status:'pending',target:'sub-b',name:'同名会员',expires:'2099-01-01T00:00:00+08:00',subscription_snapshot:{amount:4500,next_due:'2026-11-02'}};
test('query list selection uses the exact subscription and query IDs, without confirming',async()=>{
 const s=setup();s.c.ui.list({plan_id:'query-1',subscriptions:[{id:'sub-b',name:'<img>',amount:4500,next_due:'2026-11-02',status:'active'}]},s.host);
 assert.equal(s.calls.length,0);const list=s.host.querySelector('.subscription-chat-list');assert.ok(list);assert.equal(list.querySelector('strong').textContent,'我的订阅');
 await list.querySelector('button').onclick();
 const req=s.calls.find(x=>x[0]==='api');assert.equal(req[1],'subscriptions/propose-cancel');assert.deepEqual(JSON.parse(JSON.stringify(req[2])),{query_plan_id:'query-1',subscription_id:'sub-b'});
 assert.ok(!s.calls.some(x=>x[1]==='confirm'));
});
test('inline confirmation calls the protected confirm endpoint only after explicit click',async()=>{
 const s=setup();s.c.renderPlan(plan);assert.equal(s.box.children.length,0);s.calls.length=0;s.c.renderReviewOptions(plan);assert.equal(s.calls.length,0);
 const panel=s.host.querySelector('.subscription-chat-authorization'),confirm=panel.querySelector('button');assert.equal(confirm.textContent,'确认取消订阅');
 await confirm.onclick();const req=s.calls.find(x=>x[0]==='api');assert.equal(req[1],'confirm');assert.equal(req[2].plan_id,'p1');assert.equal(req[2].confirmed,true);
});
test('keep subscription cancels only the proposal, and stale, private or switched-account cards are blocked',async()=>{
 const s=setup();s.c.renderPlan(plan);const buttons=s.host.querySelector('.subscription-chat-authorization').querySelectorAll('button');
 await buttons[1].onclick();assert.equal(s.calls.find(x=>x[0]==='api')[1],'cancel');
 s.calls.length=0;s.c.moneyHidden=true;await buttons[0].onclick();s.c.moneyHidden=false;s.c.state.identity={name:'other'};await buttons[0].onclick();
 s.c.state.identity={name:'demo'};s.c.currentPlan={...plan,id:'new-plan'};await buttons[0].onclick();
 assert.ok(s.calls.every(x=>x[0]!=='api'));
});
test('successful cancellation updates all displayed copies without offering another cancel',()=>{
 const s=setup();s.c.ui.list({plan_id:'q1',subscriptions:[{id:'sub-b',name:'会员',amount:4500,next_due:'2026-11-02',status:'active'}]},s.host);
 s.c.ui.update({id:'sub-b',status:'cancelled'});const row=s.host.querySelector('.subscription-chat-row');assert.equal(row.querySelector('button').disabled,true);assert.equal(row.querySelector('small').textContent,'已取消');
});
test('view current business returns to the inline subscription card without opening a dialog',()=>{
 const s=setup();s.c.renderPlan(plan);s.calls.length=0;s.c.openReviewDialog();
 assert.ok(s.host.querySelector('.subscription-chat-authorization').scrolled);
 assert.ok(!s.calls.some(x=>x[0]==='dialog'));
});
test('completed cancellation does not still advertise a future charge',()=>{
 const s=setup();s.c.renderPlan({...plan,status:'executed'});
 const text=s.host.querySelector('.subscription-chat-meta').textContent;
 assert.match(text,/已停用/);assert.ok(!text.includes('下次扣费'));
});

const enhanced={id:'sub1',name:'会员 <img>',amount:1800,next_due:'2026-11-02',status:'active',charge_insights:{merchant:{id:'m1',blocked:false},history:[{at:'2026-10-29',amount_fen:1800},{at:'2026-09-12',amount_fen:1500}],warnings:['增加 ¥3.00（20%），请核对'],notice:'仅已绑定流水',frequency:{current_month:'2026-10',current_count:1,previous_month:'2026-09',previous_count:1}}};
test('charge evidence stays folded, keeps cancel separate and proposes red merchant action without confirming',async()=>{
 const s=setup();s.c.ui.list({plan_id:'owned-query',subscriptions:[enhanced]},s.host);
 const row=s.host.querySelector('.subscription-chat-row');assert.equal(row.querySelector('button').textContent,'取消订阅');
 const details=row.querySelector('details');assert.ok(details);assert.ok(!details.open);
 assert.match(row.querySelector('.subscription-charge-warning').textContent,/20%/);
 const button=row.querySelector('.merchant-proposal');await button.onclick();
 const req=s.calls.find(x=>x[0]==='api');assert.equal(req[1],'merchants/propose');assert.equal(req[2].action,'block');assert.equal(req[2].subscription_id,'sub1');assert.equal(req[2].query_plan_id,'owned-query');
 assert.ok(!s.calls.some(x=>x[1]==='confirm'));
});
test('blocked cancelled subscriptions expose unblock without enabling a charge or subscription restoration',()=>{
 const s=setup(),sub={...enhanced,status:'cancelled',charge_insights:{...enhanced.charge_insights,merchant:{id:'m1',blocked:true}}};
 s.c.ui.list({plan_id:'q',subscriptions:[sub]},s.host);
 const row=s.host.querySelector('.subscription-chat-row');assert.ok(row.querySelector('button').disabled);
 const actions=row.querySelectorAll('.merchant-proposal');assert.equal(actions[0].textContent,'解除扣款阻止');assert.ok(actions[1].disabled);
});
test('identity or privacy changes block merchant actions, and completed controls retire old proposals',async()=>{
 const s=setup();s.c.ui.list({plan_id:'q',subscriptions:[enhanced]},s.host);const b=s.host.querySelector('.merchant-proposal');
 s.c.moneyHidden=true;await b.onclick();s.c.moneyHidden=false;s.c.state.identity={name:'other'};await b.onclick();assert.ok(!s.calls.some(x=>x[0]==='api'));
 s.c.state.identity={name:'demo'};s.c.ui.controlUpdate({merchant_id:'m1',blocked:true},s.host);assert.ok(b.disabled);
 assert.match(s.host.querySelector('summary').textContent,/已阻止/);
});
test('merchant control uses normal red verification instead of yellow subscription auto-confirmation',()=>{
 const s=setup();s.c.renderPlan({...plan,kind:'merchant_block',level:'red'});
 assert.ok(!s.host.querySelector('.subscription-chat-authorization'));
 assert.equal(s.c.currentPlan.kind,'merchant_block');
});

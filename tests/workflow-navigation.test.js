const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class E{
 constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.className='';this.textContent='';this.parentNode=null;this.disabled=false;}
 append(...nodes){for(const n of nodes){if(n.parentNode)n.remove();n.parentNode=this;this.children.push(n);}}
 remove(){if(this.parentNode){const a=this.parentNode.children;a.splice(a.indexOf(this),1);this.parentNode=null;}}
 setAttribute(k,v){this[k]=v;}
 scrollIntoView(options){this.scrolled=options.block;}
 querySelectorAll(s){return this.children.flatMap(n=>[n,...n.querySelectorAll('*')]).filter(n=>s==='*'||(s.startsWith('.')?n.className.split(' ').includes(s.slice(1)):n.tag===s));}
 querySelector(s){return this.querySelectorAll(s)[0]||null;}
 get lastElementChild(){return this.children.at(-1);}
}
function route(overrides={}){return {id:'WF-test',kind:'workflow',status:'running',completed:1,notice:'下一步不代表授权',steps:[{id:'n1',name:'查询余额',status:'done'},{id:'n2',name:'查询银行卡限额',status:'pending'},{id:'n3',name:'查询余额',status:'pending'}],next:{id:'n2',name:'查询银行卡限额',token:'bound-token',action:'continue'},...overrides};}
function setup(){
 const messages=new E('div'),host=new E('article');messages.append(host);const calls=[],events={},forwarded=[],follows=[];
 const c={document:{createElement:t=>new E(t),addEventListener:(name,fn)=>events[name]=fn},requestAnimationFrame:fn=>fn(),state:{identity:{account:'a'},workflow_navigation:[]},moneyHidden:false,busy:false,currentPlan:null,
  $:sel=>sel==='#messages'?messages:{focus(){calls.push(['focus']);}},toast:t=>calls.push(['toast',t]),followConversation(force){follows.push(force);},
  BankTransfer:{showPicker(){calls.push(['picker']);}},openReviewDialog(){calls.push(['review']);},
  message(text){const h=new E('article');h.textContent=text;messages.append(h);},handleResult:async result=>forwarded.push(result),
  api:async(path,body)=>{calls.push([path,JSON.parse(JSON.stringify(body))]);return{};},act:fn=>fn()};
 vm.createContext(c);vm.runInContext(fs.readFileSync('static/workflow-navigation.js','utf8')+'\nthis.flow=BankFlow;',c);
 return {c,host,messages,calls,events,forwarded,follows};
}
test('compact path shows completed and named next step with full path folded',()=>{
 const s=setup();s.c.flow.render(route(),s.host);const card=s.host.querySelector('section');
 assert.equal(card['aria-label'],'办理路径');assert.equal(card.querySelector('button').textContent,'下一步：查询银行卡限额');
 assert.ok(!card.querySelector('details').open);assert.equal(card.querySelectorAll('li').length,3);assert.equal(s.calls.length,0);
});
test('next sends only bound workflow navigation and prevents double clicks',async()=>{
 const s=setup();s.c.flow.render(route(),s.host);const b=s.host.querySelector('button');await b.onclick();await b.onclick();
 assert.deepEqual(s.calls,[['workflow/next',{id:'WF-test',node_id:'n2',token:'bound-token'}]]);
});
test('busy, hidden data, and changed account block old buttons',async()=>{
 for(const change of [c=>c.busy=true,c=>c.moneyHidden=true,c=>c.state.identity={account:'b'}]){
  const s=setup();s.c.flow.render(route(),s.host);change(s.c);await s.host.querySelector('button').onclick();
  assert.ok(!s.calls.some(x=>x[0]==='workflow/next'));
 }
});
test('incomplete transfer next opens recipient picker once without creating a proposal',async()=>{
 const s=setup();s.c.flow.render(route({id:'entry-1',kind:'transfer_entry',next:{id:'transfer',name:'智能转账',action:'transfer_entry'}}),s.host);
 const b=s.host.querySelector('button');await b.onclick();await b.onclick();assert.deepEqual(s.calls,[['picker']]);assert.ok(b.disabled);
});
test('waiting operation opens only owned pending review and never confirms',()=>{
 const s=setup();s.c.currentPlan={id:'p1',status:'pending'};s.c.flow.render(route({status:'waiting',next:null,waiting_plan_id:'p1'}),s.host);
 const b=s.host.querySelector('button');assert.equal(b.textContent,'核对当前操作');b.onclick();assert.deepEqual(s.calls,[['review']]);
 s.c.currentPlan={id:'other',status:'pending'};b.onclick();assert.equal(s.calls.at(-1)[0],'toast');
});
test('next failure displays error and permits safe retry',async()=>{
 const s=setup();s.c.api=async()=>{throw Error('步骤已暂停');};s.c.flow.render(route(),s.host);const b=s.host.querySelector('button');await b.onclick();
 s.c.state.workflow_navigation=[route()];s.events['bank-idle']();
 assert.equal(s.host.querySelector('.workflow-route-note').textContent,'步骤已暂停');assert.equal(b.disabled,false);
});
test('refresh restores active route and sync replaces its stale token',async()=>{
 const s=setup();s.c.state.workflow_navigation=[route()];s.c.flow.sync();assert.equal(s.messages.children.length,2);
 const updated=route({completed:2,next:{id:'n3',name:'查询余额',token:'fresh'}});s.c.state.workflow_navigation=[updated];s.c.flow.sync();
 assert.equal(s.messages.querySelectorAll('section').length,1);await s.messages.querySelector('button').onclick();assert.equal(s.calls[0][1].token,'fresh');
});
test('ended route disables old navigation and privacy switch removes all cards',()=>{
 const s=setup();s.c.flow.render(route(),s.host);s.c.flow.sync();assert.ok(s.host.querySelector('button').disabled);
 s.c.moneyHidden=true;s.c.flow.sync();assert.equal(s.host.querySelectorAll('section').length,0);assert.equal(s.c.flow.cards.size,0);
});
test('completed route has return-to-conversation action and no next API call',()=>{
 const s=setup();s.c.flow.render(route({status:'completed',completed:3,next:null}),s.host);
 const b=s.host.querySelector('button');assert.equal(b.textContent,'完成，继续对话');b.onclick();assert.deepEqual(s.calls,[['focus']]);
});
test('multi-step result stays in conversation rather than navigating to legacy tool pages',async()=>{
 const s=setup(),received=s.forwarded;
 await s.c.handleResult({view:'services',workflow_navigation:route(),message:'查询成功'});
 assert.equal(received[0].view,undefined);assert.equal(received[0].message,'查询成功');
 assert.equal(s.follows.at(-1),true);
 assert.equal(s.c.flow.cards.get('WF-test').scrolled,'nearest');
 await s.c.handleResult({view:'wealth',message:'单项业务'});assert.equal(received[1].view,'wealth');
});
test('initial refresh while busy restores route on idle and returns remain usable after completion',()=>{
 const s=setup();s.c.busy=true;s.c.state.workflow_navigation=[route()];s.events['bank-state']();assert.equal(s.host.querySelectorAll('section').length,0);
 s.c.busy=false;s.events['bank-idle']();assert.equal(s.messages.querySelectorAll('section').length,1);
 const host=s.messages.lastElementChild;s.c.flow.render(route({status:'completed',completed:3,next:null}),host);
 s.c.state.workflow_navigation=[];s.events['bank-idle']();assert.equal(host.querySelector('button').disabled,false);
});
test('new conversation can recover active route even after old message DOM was removed',()=>{
 const s=setup();s.c.state.workflow_navigation=[route()];s.c.flow.render(route(),s.host);s.host.querySelector('section').remove();s.c.flow.sync();
 assert.equal(s.messages.querySelectorAll('section').length,1);
});

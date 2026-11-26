const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Element{
 constructor(tag){this.tag=tag;this.children=[];this.value='';this.textContent='';this.classList={add(){},remove(){}};}
 append(...nodes){this.children.push(...nodes);}
 replaceChildren(...nodes){this.children=nodes;}
 setAttribute(){} querySelector(){return null;} querySelectorAll(){return [];} focus(){}
}
function setup(){
 const calls=[],pending=[],host=new Element('div');
 const c={document:{createElement:t=>new Element(t),addEventListener(){},querySelectorAll:()=>[]},handleResult:async r=>calls.push(['result',r]),state:{identity:{name:'demo'}},moneyHidden:false,busy:false,Date,Set,JSON,
  toast:t=>calls.push(['toast',t]),yuan:n=>'¥'+n/100,act:fn=>{const p=Promise.resolve().then(fn);pending.push(p);return p;},$:()=>({lastElementChild:host}),
  refresh:async()=>calls.push(['refresh']),BankTransfer:{amount:t=>Number(t)*100},
  api:async(path,body)=>{calls.push([path,body]);if(path==='savings/transactions')return {savings_transactions:{start:'2026-10-01',end:'2026-10-27',rows:[{name:'<img>',amount:-1000,at:'2026-10-03',category:'餐饮'}],note:'核对用途'}};if(path==='savings/reminder')return {spending_reminder:{id:'r',start:'2026-10-01',end:'2026-10-27',categories:['餐饮'],total_fen:1000,limit_fen:body.limit_fen,triggered:false}};return {message:'待确认订阅查询',plan:{kind:'subscription_list',status:'pending'}};},module:{exports:{}}};
 vm.createContext(c);vm.runInContext(fs.readFileSync('static/savings-actions.js','utf8'),c);
 const actions=c.module.exports,context={id:'ctx',start:'2026-10-01',end:'2026-10-27',count:3,categories:['餐饮'],available_categories:['餐饮'],expires:'2099-01-01T00:00:00Z'};actions.render(context,host);const panel=host.children[0],buttons=panel.children[2].children,detail=panel.children[3];return {c,calls,pending,host,actions,buttons,detail};
}
test('three follow-through entries are passive and reuse the sealed analysis context',async()=>{
 const s=setup();assert.equal(s.buttons.length,3);assert.equal(s.calls.length,0);
 s.buttons[0].onclick();await Promise.all(s.pending);
 assert.equal(s.calls[0][0],'savings/transactions');assert.equal(s.calls[0][1].context_id,'ctx');
 assert.equal(s.detail.children[1].children[0].children[0].textContent,'<img>');
 s.buttons[1].onclick();await Promise.all(s.pending);
 assert.equal(s.calls[1][0],'savings/subscriptions');assert.equal(s.calls[1][1].context_id,'ctx');
 assert.equal(s.calls[2][1].plan.status,'pending');assert.ok(!s.calls.some(c=>c[0]==='confirm'));
});
test('privacy, a busy request and identity change prevent old entries issuing requests',()=>{
 const s=setup();s.c.moneyHidden=true;s.buttons[0].onclick();s.c.moneyHidden=false;s.c.busy=true;s.buttons[1].onclick();s.c.busy=false;s.c.state.identity={name:'other'};s.buttons[0].onclick();assert.ok(!s.calls.some(c=>c[0].startsWith('savings/')));
});
test('reminder editing makes no request until explicit form submission',async()=>{
 const s=setup();s.buttons[2].onclick();assert.equal(s.calls.length,0);
 const form=s.detail.children[0],select=form.children[1].children[0],input=form.children.find(n=>n.children.some(c=>c.name==='amount')).children[0];select.value='餐饮';input.value='600';form.onsubmit({preventDefault(){}});await Promise.all(s.pending);
 assert.equal(s.calls[0][0],'savings/reminder');assert.equal(s.calls[0][1].limit_fen,60000);assert.equal(s.calls[0][1].category,'餐饮');assert.equal(s.calls[0][1].confirmed,true);assert.equal(s.calls[0][1].context_id,'ctx');
});

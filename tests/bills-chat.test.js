const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
function setup(){
 const calls=[],host={append(){}};
 const env={document:{addEventListener(){}},state:{identity:{name:'demo'}},moneyHidden:false,busy:false,Intl,Date,
  toast:s=>calls.push(['toast',s]),api:async(path,args)=>{calls.push(['api',path,args]);return {message:'source',view:'bills',report:{start:args.start,end:args.end}};},
  setView:async v=>calls.push(['view',v]),handleResult:async r=>calls.push(['result',r]),openAssistant:()=>{},followConversation:()=>{},$:()=>({lastElementChild:host})};
 vm.createContext(env);vm.runInContext(fs.readFileSync('static/bills-chat.js','utf8'),env);
 env.capture=(...args)=>calls.push(['render',...args]);vm.runInContext('BillChat.render=capture',env);
 return {env,calls};
}
test('bill route queries once and keeps the report in conversation without recursive navigation',async()=>{
 const {env,calls}=setup();await env.setView('bills');
 assert.equal(calls.filter(c=>c[0]==='api').length,1);
 assert.equal(calls.filter(c=>c[0]==='render').length,1);
 assert.deepEqual(calls.filter(c=>c[0]==='view').map(c=>c[1]),['overview']);
 assert.equal(calls.find(c=>c[0]==='result')[1].view,'overview');
});
test('proactive review keeps its exact date range and opens only review records',async()=>{
 const {env,calls}=setup();await vm.runInContext("BillChat.open('2026-09-27','2026-10-26',true)",env);
 assert.equal(calls.find(c=>c[0]==='api')[2].start,'2026-09-27');
 assert.equal(calls.find(c=>c[0]==='render')[3],true);
});
test('privacy blocks a bill query and other business results are unchanged',async()=>{
 const {env,calls}=setup();env.moneyHidden=true;await env.setView('bills');assert.equal(calls.filter(c=>c[0]==='api').length,0);
 const result={message:'transfer',plan:{status:'pending'}};await env.handleResult(result);
 assert.equal(calls.find(c=>c[0]==='result')[1],result);assert.equal(calls.filter(c=>c[0]==='render').length,0);
});

test('default browsing uses three calendar months and retains explicit dates',async()=>{
 const {env,calls}=setup();
 assert.equal(vm.runInContext("BillChat.recentStart('2026-05-31')",env),'2026-02-28');
 await vm.runInContext("BillChat.open('2026-09-02','2026-09-12')",env);
 const r=calls.find(c=>c[0]==='result')[1];assert.equal(r.bill_display,'records');
 assert.equal(calls.find(c=>c[0]==='api')[2].start,'2026-09-02');
});

test('record card shows details, filters signed cash movements, and analyzes exact period only on click',()=>{
 class E{
  constructor(tag,text){this.tag=tag;this.children=[];this.dataset={};this.textContent=text||'';this.elements={start:{},end:{}};}
  append(...nodes){this.children.push(...nodes)}replaceChildren(...nodes){this.children=nodes}setAttribute(k,v){this[k]=v}querySelectorAll(){return[]}
 }
 const host=new E('article'),calls=[],env={document:{createElement:t=>new E(t),addEventListener(){}},state:{identity:{mode:'demo'}},busy:false,moneyHidden:false,yuan:n=>'¥'+(n/100).toFixed(2),setView:async()=>{},handleResult:async()=>{},chat:(...args)=>calls.push(args),toast(){},act:fn=>fn()};
 vm.createContext(env);vm.runInContext(fs.readFileSync('static/bills-chat.js','utf8')+'\nthis.ui=BillChat;',env);
 const report={start:'2026-09-02',end:'2026-09-12',transactions:[{id:'a',at:'2026-09-03',kind:'income',name:'工资',amount:10000},{id:'b',at:'2026-09-04',kind:'expense',name:'<午餐>',amount:-2000},{id:'c',at:'2026-09-05',kind:'transfer',name:'房东',amount:-3000}]};
 env.ui.render(report,host,false,false,'records');
 const all=n=>[n,...n.children.flatMap(all)],nodes=()=>all(host);
 assert.equal(nodes().filter(n=>n.className==='bills-row').length,3);
 assert.equal(calls.length,0);assert.ok(nodes().some(n=>n.textContent==='<午餐>'));
 nodes().find(n=>n.tag==='button'&&n.textContent==='收入').onclick();
 assert.equal(nodes().filter(n=>n.className==='bills-row').length,1);
 nodes().find(n=>n.tag==='button'&&n.textContent==='支出').onclick();
 assert.equal(nodes().filter(n=>n.className==='bills-row').length,2);
 nodes().find(n=>n.tag==='button'&&n.textContent==='分析本期账单').onclick();
 assert.equal(calls.length,1);assert.match(calls[0][0],/分析2026-09-02到2026-09-12/);
});

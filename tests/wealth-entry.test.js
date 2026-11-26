const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node{
 constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.textContent='';this.classList={add(){},remove(){}};}
 append(...n){this.children.push(...n)}setAttribute(k,v){this[k]=v}querySelectorAll(){return []}
}
function all(n){return [n,...n.children.flatMap(all)]}
function setup(){const host=new Node('article'),calls=[],tasks=[];const c={moneyHidden:false,busy:false,state:{identity:{mode:'single-demo'}},
 document:{createElement:t=>new Node(t),querySelectorAll:()=>[],addEventListener(){}},
 $:()=>({lastElementChild:host}),yuan:n=>String(n),requestAnimationFrame:f=>f(),followConversation(){},
 BankWealth:{},BankTransfer:{amount:v=>Number(v)*100},renderPlan(){},renderReviewOptions(){},openReviewDialog(){},handleResult:async()=>{},
 api:async(p,b)=>{calls.push([p,b]);return {};},act:f=>{const p=f();tasks.push(p);return p;},toast(){}};
 vm.createContext(c);vm.runInContext(fs.readFileSync('static/wealth-chat.js','utf8'),c);return {host,c,calls,tasks};}
test('entry has three deliberate paths and does not start assessment or transaction',async()=>{
 const s=setup();await s.c.handleResult({wealth_welcome:{available_fen:10000,holding_count:0,assessment_valid:false,notice:'模拟'}});
 const buttons=all(s.host).filter(n=>n.tag==='button');assert.deepEqual(buttons.map(n=>n.textContent),['帮我安排闲钱','先看看产品','查看已有持仓']);
 assert.equal(all(s.host).filter(n=>n.tag==='form').length,0);assert.equal(s.calls.length,0);
 buttons[0].onclick();await Promise.all(s.tasks);assert.equal(s.calls[0][0],'wealth/advice');assert.equal(s.calls[0][1].guided,true);
});
test('guided opening collects only missing amount and horizon in one submission',async()=>{
 const s=setup();await s.c.handleResult({wealth_advice:{guided:true,question:'budget_first',preferences:{},reserve_fen:null,remaining_fen:null,assessment:{valid:false},matches:[],changes:[],explanation:[],excluded:[]}});
 const form=all(s.host).find(n=>n.tag==='form'),fields=all(form);fields.find(n=>n.tag==='input').value='20000';fields.find(n=>n.tag==='select').value='90';
 form.onsubmit({preventDefault(){}});await Promise.all(s.tasks);assert.equal(s.calls.length,1);assert.equal(s.calls[0][0],'wealth/advice');assert.equal(s.calls[0][1].patch.budget_fen,2000000);assert.equal(s.calls[0][1].patch.days,90);
 assert.ok(!s.calls.some(c=>/confirm|challenge|propose/.test(c[0])));
});
test('known horizon is not requested again and hidden amounts suppress entry',async()=>{
 const s=setup();s.c.moneyHidden=true;await s.c.handleResult({wealth_welcome:{available_fen:99999}});assert.equal(s.host.children.length,0);
 s.c.moneyHidden=false;await s.c.handleResult({wealth_advice:{guided:true,question:'budget_first',preferences:{days:90},reserve_fen:null,remaining_fen:null,assessment:{valid:false},matches:[],changes:[],explanation:[],excluded:[]}});
 assert.equal(all(s.host).filter(n=>n.tag==='select').length,0);
});
test('recommendation shows backend rate and explanation buttons never propose an order',async()=>{
 const s=setup();await s.c.handleResult({wealth_advice:{guided:true,question:null,preferences:{budget_fen:2000000,days:90},reserve_fen:500000,remaining_fen:9000000,assessment:{valid:true,level:3},changes:[],explanation:[],excluded:[],
 matches:[{id:'p1',name:'演示产品',risk:1,holding_days:0,settlement_days:1,reasons:['期限符合'],performance:{rate:-1.23,start:'2023-01-01',end:'2026-09-30',nav:0.95}}]}});
 const text=all(s.host).map(n=>n.textContent).join(' ');assert.ok(text.includes('-1.23%'));assert.ok(text.includes('虚构演示'));
 const rate=all(s.host).find(n=>n.textContent==='-1.23%');assert.ok(rate.className.includes('is-negative'));assert.equal(s.calls.length,0);
 all(s.host).find(n=>n.tag==='button'&&n.textContent==='为什么适合我').onclick();await Promise.all(s.tasks);
 assert.equal(s.calls[0][0],'wealth/explain');assert.ok(!s.calls.some(c=>/propose|confirm|challenge/.test(c[0])));
});

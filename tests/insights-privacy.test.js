const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class E{
 constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.className='';this.textContent='';this.value='';}
 append(...n){this.children.push(...n)}setAttribute(k,v){this[k]=v}
 querySelectorAll(s){return this.children.flatMap(n=>[n,...n.querySelectorAll('*')]).filter(n=>s==='*'||(s.startsWith('.')?n.className.split(' ').includes(s.slice(1)):n.tag===s))}
 querySelector(s){return this.querySelectorAll(s)[0]||null}
}
function setup(){const host=new E('article'),calls=[],tasks=[],c={document:{createElement:t=>new E(t),querySelectorAll:()=>[],addEventListener(){}},state:{identity:{mode:'demo'}},moneyHidden:false,busy:false,yuan:v=>'¥'+(v/100).toFixed(2),BankTransfer:{amount:v=>{if(!/^\d+(\.\d{1,2})?$/.test(v))throw Error('amount');return Math.round(Number(v)*100)}},toast:t=>calls.push(['toast',t]),$:()=>({lastElementChild:host,focus(){}}),handleResult:async()=>{},api:async(path,body)=>{calls.push([path,body]);return{}},act:fn=>{const p=Promise.resolve().then(fn);tasks.push(p);return p}};vm.createContext(c);vm.runInContext(fs.readFileSync('static/insights-privacy.js','utf8')+'\nthis.ui=BankInsights',c);return{c,host,calls,tasks};}
test('portfolio shows principal and folded risk evidence without creating a redemption',()=>{
 const s=setup();s.c.ui.portfolio({principal_fen:7000000,redeemable_now_fen:2000000,largest_position:{name:'<img>',share_bps:7143},risk_distribution:[{label:'R1',amount_fen:2000000}],positions:[],pending:[],notice:'非实时市值'},s.host);
 const card=s.host.querySelector('.insight-chat-card');assert.ok(card);assert.ok(!card.querySelector('details').open);assert.equal(s.calls.length,0);
 assert.equal(card.querySelector('progress').value,2000000);assert.equal(card.querySelector('progress').max,7000000);
});
test('travel missing condition only displays one input and submits only that condition',async()=>{
 const s=setup();s.c.ui.travel({preferences:{budget_fen:800000},question:'reserve_fen',notice:'不是报价'},s.host);
 const form=s.host.querySelector('form');assert.equal(form.querySelectorAll('input').length,1);form.querySelector('input').value='0';form.onsubmit({preventDefault(){}});await Promise.all(s.tasks);
 assert.equal(s.calls[0][0],'travel/budget');assert.deepEqual(JSON.parse(JSON.stringify(s.calls[0][1])),{patch:{reserve_fen:0}});
});
test('privacy settings require a separate explicit checkbox and use the settings endpoint',async()=>{
 const s=setup();s.c.ui.privacy({mode:'details',label:'必要明细',notice:'后续生效',usage:[]},s.host);const form=s.host.querySelector('form');form.querySelector('select').value='local';
 form.onsubmit({preventDefault(){}});assert.equal(s.calls.length,0);form.querySelector('input').checked=true;form.onsubmit({preventDefault(){}});await Promise.all(s.tasks);
 assert.equal(s.calls[0][0],'privacy/settings');assert.equal(s.calls[0][1].mode,'local');assert.equal(s.calls[0][1].confirmed,true);
});
test('changed identity blocks old forms and no model request produces no extra usage panel',async()=>{
 const s=setup();s.c.ui.travel({preferences:{},question:'budget_fen',notice:'本地'},s.host);const form=s.host.querySelector('form');form.querySelector('input').value='8000';s.c.state.identity={mode:'other'};form.onsubmit({preventDefault(){}});await Promise.all(s.tasks);assert.ok(!s.calls.some(x=>x[0]==='travel/budget'));
 s.c.ui.usage({requests:[],note:'未调用'},s.host);assert.equal(s.host.querySelectorAll('.insight-usage').length,0);
});

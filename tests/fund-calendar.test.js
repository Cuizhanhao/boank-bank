const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class E{
 constructor(tag){this.tag=tag;this.children=[];this.className='';this.textContent='';this.value='';this.classList={add:c=>this.className+=' '+c};}
 append(...n){this.children.push(...n)}setAttribute(k,v){this[k]=v}replaceChildren(...n){this.children=n}
 querySelectorAll(s){return this.children.flatMap(n=>[n,...n.querySelectorAll('*')]).filter(n=>s==='*'||(s.startsWith('.')?n.className.split(' ').includes(s.slice(1)):n.tag===s))}
 querySelector(s){return this.querySelectorAll(s)[0]||null}
}
function setup(){const host=new E('article'),calls=[],tasks=[],c={document:{createElement:t=>new E(t),createElementNS:(ns,t)=>{let n=new E(t);n.namespaceURI=ns;return n},querySelectorAll:()=>[],addEventListener(){}},state:{identity:{mode:'demo'}},moneyHidden:false,busy:false,yuan:v=>'¥'+(v/100).toFixed(2),BankTransfer:{amount:v=>Math.round(Number(v)*100)},BankWealth:{openOrder:(...args)=>calls.push(['order',...args]),showHoldings(){}},toast:t=>calls.push(['toast',t]),$:()=>({lastElementChild:host,focus(){}}),handleResult:async()=>{},api:async(path,body)=>{calls.push([path,body]);return{}},act:fn=>{const p=Promise.resolve().then(fn);tasks.push(p);return p}};vm.createContext(c);vm.runInContext(fs.readFileSync('static/insights-privacy.js','utf8')+'\n'+fs.readFileSync('static/fund-calendar.js','utf8')+'\nthis.ui=BankFunds',c);return{c,host,calls,tasks};}
function data(){return{days:7,context_id:'ctx',query:{},start:'2026-10-31',end:'2026-11-06',starting_fen:10000,minimum_fen:-2000,first_gap_date:'2026-11-01',points:[{date:'2026-10-31',conservative_fen:10000,reference_fen:10000},{date:'2026-11-01',conservative_fen:-2000,reference_fen:1000}],events:[],notice:'模拟',subscription_authorized:false};}
test('calendar draws distinct cash/reference lines with finite coordinates and folds details',()=>{
 const s=setup();s.c.ui.calendarCard(data(),s.host);const svg=s.host.querySelector('svg');assert.ok(svg);const paths=svg.querySelectorAll('path');assert.equal(paths.length,2);
 for(const p of svg.children)assert.ok(!/NaN|Infinity/.test(JSON.stringify(p)));assert.ok(paths[0]['stroke-dasharray']);assert.ok(!s.host.querySelector('details').open);assert.equal(s.calls.length,0);
});
test('calendar preview uses the exact context without authorizing redemption',async()=>{
 const s=setup();s.c.ui.calendarCard(data(),s.host);s.host.querySelectorAll('button').find(b=>b.textContent==='检查赎回安排').onclick();await Promise.all(s.tasks);
 assert.equal(s.calls.length,1);assert.equal(s.calls[0][0],'redemption/preview');assert.equal(s.calls[0][1].context_id,'ctx');
});
test('timeline folds excess items and date filtering never issues business requests',async()=>{
 const s=setup(),d=data();d.events=Array.from({length:5},(_,i)=>({id:'e'+i,date:i<4?'2026-11-01':'2026-11-02',name:'事项'+i,amount_fen:100+i,direction:i%2?'income':'expense',state:'planned',counted:true,source:'user_plan',owned:false}));
 s.c.ui.calendarCard(d,s.host);assert.equal(s.host.querySelectorAll('article').length,3);
 s.host.querySelectorAll('button').find(b=>b.textContent==='展开其余2项').onclick();await Promise.all(s.tasks);assert.equal(s.host.querySelectorAll('article').length,5);
 const filter=s.host.querySelectorAll('select').find(n=>n['aria-label']==='查看哪天');filter.value='2026-11-02';filter.onchange();assert.equal(s.host.querySelectorAll('article').length,1);assert.equal(s.calls.length,0);
});
test('chart remains finite for a flat or single day and preserves small amount distinctions',()=>{
 const s=setup(),d=data();d.points=[{date:'2026-11-01',conservative_fen:99999900,reference_fen:99999900}];const chart=s.c.ui.chart(d);
 assert.ok(!/NaN|Infinity/.test(JSON.stringify(chart)));assert.notEqual(s.c.ui.axisMoney(99999900,100),s.c.ui.axisMoney(99999901,100));
});
test('plan requires user submission and only writes a calendar plan',async()=>{
 const s=setup();s.c.ui.calendarCard(data(),s.host);const form=s.host.querySelectorAll('form')[0],inputs=form.querySelectorAll('input');inputs[0].value='房租';inputs[1].value='1200';inputs[2].value='2026-11-02';form.querySelectorAll('select')[1].value='expense';
 assert.equal(s.calls.length,0);form.onsubmit({preventDefault(){}});await Promise.all(s.tasks);
 assert.equal(s.calls[0][0],'calendar/plan');assert.equal(s.calls[0][1].amount_fen,120000);assert.equal(s.calls[0][1].confirmed,true);assert.ok(!s.calls.some(c=>/confirm|challenge/.test(c[0])));
});
test('identity changes and privacy mode block stale forms and cards',async()=>{
 const s=setup();s.c.ui.calendarCard(data(),s.host);const form=s.host.querySelector('form');s.c.state.identity={mode:'other'};form.onsubmit({preventDefault(){}});await Promise.all(s.tasks);assert.ok(!s.calls.some(c=>c[0]==='calendar/plan'));
 const t=setup();t.c.moneyHidden=true;t.c.ui.calendarCard(data(),t.host);t.c.ui.trackingCard({},t.host);assert.equal(t.host.children.length,0);
});
test('selecting a redeemable candidate opens amount form and does not submit',async()=>{
 const s=setup();s.c.ui.preview({by_date:'2026-11-10',items:[{name:'<img>',amount_fen:10000,product:'p1',can_apply_now:true,estimated_at:'2026-11-02T12:00:00+08:00',before_deadline:true}],notice:'模拟'},s.host);
 assert.equal(s.calls.length,0);s.host.querySelectorAll('button').find(b=>b.textContent==='填写赎回金额').onclick();await Promise.all(s.tasks);assert.deepEqual(s.calls,[['order','redeem','p1']]);assert.equal(s.host.querySelectorAll('img').length,0);
});
test('tracking retains actual receipt and hides cancellation after arrival',()=>{
 const s=setup();s.c.ui.trackingCard({as_of:'2026-10-31T12:00:00+08:00',items:[{id:'j',name:'现金理财',amount_fen:10000,state:'arrived',status_label:'已到账（模拟账本）',due:'2026-10-31T10:00:00+08:00',arrived_at:'2026-10-31T11:00:00+08:00',receipt:'SIM-proof',history:[],can_cancel:false}],notice:'模拟'},s.host);
 assert.ok(s.host.querySelectorAll('p').some(n=>n.textContent.includes('SIM-proof')));assert.ok(!s.host.querySelectorAll('button').some(n=>n.textContent.includes('确认撤销')));assert.equal(s.calls.length,0);
});
function arrangement(){return {revision:'quote1',goal:{need_fen:800000,reserve_fen:500000,by_date:'2026-11-15'},available_fen:500000,gap_fen:800000,reference_gap_fen:800000,missing:[],candidates:[],options:[{id:'F1',product:'p1',name:'安心现金',amount_fen:800000,estimated_at:'2026-11-01T12:00:00+08:00',label:'备选',fee_note:'模拟'}],notice:'未授权赎回'};}
test('funding choice carries exact quote identity and only requests a pending proposal',async()=>{
 const s=setup();s.c.ui.arrangement(arrangement(),s.host);assert.equal(s.calls.length,0);
 s.host.querySelectorAll('button').find(b=>b.textContent==='选择方案1，核对赎回').onclick();await Promise.all(s.tasks);
 assert.deepEqual(JSON.parse(JSON.stringify(s.calls)),[['calendar/propose',{revision:'quote1',option_id:'F1',confirmed:true}]]);
});
test('missing reserve asks one explicit input and sends the followup through conversation',async()=>{
 const s=setup(),d=arrangement();d.missing=['reserve_fen'];d.options=[];delete d.goal.reserve_fen;s.c.ui.arrangement(d,s.host);
 const form=s.host.querySelector('form');assert.equal(form.querySelectorAll('input').length,1);form.querySelector('input').value='0';form.onsubmit({preventDefault(){}});await Promise.all(s.tasks);
 assert.equal(s.calls[0][0],'chat');assert.equal(s.calls[0][1].text,'另外保留0元备用金');
});
test('accepted arrangement offers tracking and never another redemption choice',()=>{
 const s=setup(),d=arrangement();d.proposal_status='executed';d.options=[];s.c.ui.arrangement(d,s.host);
 assert.ok(s.host.querySelectorAll('button').some(b=>b.textContent==='核对原赎回到账'));assert.ok(!s.host.querySelectorAll('button').some(b=>b.textContent.includes('选择方案')));assert.equal(s.calls.length,0);
});

const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
class Element{constructor(tag){this.tag=tag;this.children=[];this.textContent='';}append(...nodes){this.children.push(...nodes);}insertBefore(n){this.children.push(n);}querySelector(){return null;}setAttribute(){}}
function setup(){
 const calls=[],host=new Element('article'),c={document:{createElement:t=>new Element(t),addEventListener(){}},handleResult:async()=>{},state:{identity:{name:'demo'}},moneyHidden:false,busy:false,yuan:n=>'¥'+n/100,toast:t=>calls.push(['toast',t]),chat:(...a)=>calls.push(['chat',...a])};vm.createContext(c);vm.runInContext(fs.readFileSync('static/spending-insights.js','utf8')+'\nthis.insights=SpendingInsights;',c);return {c,calls,host};
}
const info={merchant_count:1,count:1,coverage:{current:{days_with_records:1,calendar_days:27},previous:{days_with_records:0}},comparison:{start:'2026-09-01',end:'2026-09-27',previous_days:27,current_days:27,has_records:false},merchants:[{merchant:'<script>',count:1,active_days:1,amount_fen:330000}],largest_purchases:[{ref:'E-012345abcdef',date:'2026-10-01',merchant:'<script>',amount_fen:330000,share_percent:100}]};
function walk(n){return [n,...n.children.flatMap(walk)];}
test('evidence is text and exclusion only starts read-only analysis after a click',()=>{
 const s=setup();s.c.insights.render({spending_insights:info},s.host);assert.equal(s.calls.length,0);
 assert.ok(walk(s.host).some(n=>n.textContent==='<script>'));
 const button=walk(s.host).find(n=>n.tag==='button'&&n.textContent==='临时剔除');button.onclick();
 assert.equal(s.calls[0][1],'分析时排除 E-012345abcdef');assert.match(s.calls[0][2].displayText,/只在分析中剔除/);
});
test('old replies, privacy and identity changes cannot initiate exclusions',()=>{
 const s=setup();s.c.insights.render({spending_insights:info},s.host);const old=walk(s.host).find(n=>n.tag==='button');
 s.c.moneyHidden=true;old.onclick();s.c.moneyHidden=false;s.c.state.identity={name:'other'};old.onclick();s.c.state.identity={name:'demo'};
 s.c.insights.render({spending_insights:info},new Element('article'));old.onclick();assert.ok(s.calls.every(c=>c[0]!=='chat'));
});
test('an ordinary analysis with an empty view never displays a false restored card or NaN',()=>{
 const s=setup();s.c.insights.render({spending_insights:info,analysis_view:{}},s.host);
 assert.ok(!walk(s.host).some(n=>n.className==='spending-whatif'||n.textContent.includes('NaN')));
 const adjusted=setup();adjusted.c.insights.render({spending_insights:info,analysis_view:{kind:'exclusion',baseline_expense_fen:350000,adjusted_expense_fen:20000,excluded:[]}},adjusted.host);
 assert.ok(walk(adjusted.host).some(n=>n.className==='spending-whatif'));
});

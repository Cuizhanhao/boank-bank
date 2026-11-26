const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const app=fs.readFileSync('static/app.js','utf8');
function apiContext(fetch){const c={fetch,crypto:{randomUUID:()=> 'request-test-1'},AbortSignal:{timeout:()=>null},Error,JSON};vm.createContext(c);vm.runInContext(app.slice(app.indexOf('let lastUncertainRequest='),app.indexOf('function toast(')),c);return c;}
test('only allowlisted reads retry, using the same request identifier',async()=>{
 let calls=[];const c=apiContext(async(url,options)=>{calls.push(options);if(calls.length===1)throw Error('network');return {ok:true,status:200,json:async()=>({message:'ok'})};});
 await c.api('report',{start:'2026-01-01',end:'2026-01-31'});assert.equal(calls.length,2);assert.equal(calls[0].headers['X-Request-ID'],calls[1].headers['X-Request-ID']);
 assert.equal(vm.runInContext('lastUncertainRequest',c),null);
});
test('uncertain payment is never retried and recovery stores no credential',async()=>{
 let count=0;const c=apiContext(async()=>{count++;throw Error('network');});
 await assert.rejects(c.api('confirm',{plan_id:'p1',code:'123456',password:'secret',confirmed:true}),/结果尚不确定/);
 assert.equal(count,1);const saved=JSON.stringify(vm.runInContext('lastUncertainRequest',c));assert.match(saved,/p1/);assert.doesNotMatch(saved,/123456|secret|confirmed/);
});
test('chat requests are not retried because they may create proposals',async()=>{
 let count=0;const c=apiContext(async()=>{count++;return {ok:false,status:500,json:async()=>({error:'service'})};});
 await assert.rejects(c.api('chat',{text:'给房东转账'}));assert.equal(count,1);
});
test('read retries are bounded and validation failures are not retried',async()=>{
 let count=0;const c=apiContext(async()=>{count++;return {ok:false,status:500,json:async()=>({error:'failed'})};});
 await assert.rejects(c.api('recovery',{}));assert.equal(count,2);
 count=0;const d=apiContext(async()=>{count++;return {ok:false,status:400,json:async()=>({error:'invalid'})};});
 await assert.rejects(d.api('report',{}));assert.equal(count,1);
});
test('evidence is rendered as text and actions only issue queries',()=>{
 const source=fs.readFileSync('static/assistant-services.js','utf8');
 const element=()=>({children:[],querySelector(selector){return this.children.find(n=>selector==='summary'?n.tag==='summary':n.className==='response-evidence')||null;},append(...nodes){for(const n of nodes){this.children=this.children.filter(c=>c!==n);this.children.push(n);}}});const calls=[];
 const c={document:{createElement:tag=>Object.assign(element(),{tag})},Date,busy:false,chat:(...args)=>calls.push(args)};vm.createContext(c);vm.runInContext(source.slice(source.indexOf('function renderResponseEvidence'),source.indexOf('const BankAssistantServices')),c);
 const host=element();c.renderResponseEvidence({evidence:{source:'<script>bad</script>',checked_at:'2026-10-24T09:00:00+08:00',scope:'本地模拟',topic:'transaction_status',plan_id:'plan-123'}},host);
 assert.equal(host.children[0].children[1].textContent,'来源：<script>bad</script>');assert.equal(calls.length,0);
 host.children[0].children.at(-1).onclick();assert.equal(calls[0][0],'查看转账记录 plan-123');
});
test('new UI uses explicit opt-in and never auto authorizes financial operations',()=>{
 const source=fs.readFileSync('static/assistant-services.js','utf8');
 assert.match(source,/开启本次检查/);assert.match(source,/budget.*value="0"/);assert.doesNotMatch(source,/api\(['"](?:confirm|challenge|cancel)/);
 assert.match(fs.readFileSync('static/index.html','utf8'),/assistant-services.js/);
});
test('explicit goal details prefill without guessing ambiguous amounts',()=>{
 const src=fs.readFileSync('static/assistant-services.js','utf8'),c={Date};vm.createContext(c);vm.runInContext(src.slice(src.indexOf('function goalSeed'),src.indexOf('function renderResponseEvidence')),c);
 const seed=c.goalSeed('三个月后要交房租9000元，怎么安排','2026-10-24');assert.equal(seed.name,'房租');assert.equal(seed.due,'2027-01-24');assert.equal(seed.required,'9000');
 assert.equal(c.goalSeed('一个月后交学费','2027-01-31').due,'2027-02-28');assert.equal(c.goalSeed('房租3000元，月支出2000元','2026-10-24').required,undefined);
 assert.equal(c.goalSeed('十二个月后需要2万元','2026-10-24').due,'2027-10-24');assert.equal(c.goalSeed('十二个月后需要2万元','2026-10-24').required,'20000');
 assert.equal(c.goalSeed('二十三个月后','2026-10-24').due,undefined);
});
test('goal entry gives a provisional conversation result, not a mandatory form',()=>{
 const source=fs.readFileSync('static/assistant-services.js','utf8');
 const entry=source.slice(source.indexOf('async goal('),source.indexOf('renderPreview('));
 assert.match(entry,/mode:'preview'/);assert.doesNotMatch(entry,/showModal|confirmed:true/);
 assert.match(source,/进一步细化（可选）/);
});
test('goal refinement preserves structured data including zero budgets and custom names',()=>{
 const src=fs.readFileSync('static/assistant-services.js','utf8'),c={Date};vm.createContext(c);vm.runInContext(src.slice(src.indexOf('function goalSeed'),src.indexOf('function renderResponseEvidence')),c);
 const seed=c.goalFormSeed({name:'考研准备金',due:'2027-02-01',required_fen:123456,monthly_fen:300000,budget_fen:0,other_fen:0,reserve_months:3,accept_loss:false,liquidity:'flexible'},'2026-10-24');
 assert.equal(seed.name,'考研准备金');assert.equal(seed.required,'1234.56');assert.equal(seed.budget,'0');assert.equal(seed.months,'3');assert.equal(seed.loss,'no');assert.equal(seed.liquidity,'flexible');
 assert.match(src,/this\.detailedGoal\(draft\)/);assert.match(src,/this\.detailedGoal\(goal\)/);
});

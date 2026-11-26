const test=require('node:test'),assert=require('node:assert/strict');
const {wealthMatch}=require('../static/wealth-guide.js');
const p={risk:2,min:10000,holding_days:7,settlement_days:1};
const account={risk:3,assessment:{valid:true,eligible:true,lowest:false,expires_at:'2099-01-01'}};
const needs={budget:100000,days:30,liquidity:'locked',purpose:'idle'};

test('cashflow follow-through retains tentative reserve and rechecks current balance',()=>{
 const n={...needs,cashflow:{monthly:10000}};
 assert.equal(wealthMatch(p,account,n,200000).ok,true);
 assert.equal(wealthMatch(p,account,n,150000).ok,false);
});
test('saving analysis excludes non-expenses and dates outside selected period',()=>{
 const {spendingCategories}=require('../static/wealth-guide.js');
 const report={start:'2026-07-01',end:'2026-09-30',transactions:[
 {at:'2026-07-01',kind:'expense',amount:-1000,category:'餐饮'},
 {at:'2026-08-01',kind:'expense',amount:-2000,category:'餐饮'},
 {at:'2026-08-01',kind:'transfer',amount:-900000,category:'转账'},
 {at:'2026-10-01',kind:'expense',amount:-5000,category:'购物'}]};
 assert.deepEqual(spendingCategories(report),[{category:'餐饮',total:3000}]);
});
test('wealth guide matches risk budget and liquidity without ranking returns',()=>{
 assert.equal(wealthMatch(p,account,needs,200000).ok,true);
 assert.equal(wealthMatch(p,account,{...needs,days:7},200000).ok,false);
 assert.equal(wealthMatch(p,account,{...needs,days:8},200000).ok,true);
});
test('wealth guide rejects unavailable assessment, lowest class and high risk',()=>{
 for(const assessment of [{valid:false},{valid:true,eligible:true,lowest:true},{valid:true,eligible:false},{...account.assessment,expires_at:'2020-01-01'}])assert.equal(wealthMatch(p,{...account,assessment},needs,200000).ok,false);
 assert.equal(wealthMatch({...p,risk:4},account,needs,200000).ok,false);
});
test('wealth guide provides concrete reasons for emergency, principal and insufficient funds',()=>{
 for(const n of [{...needs,purpose:'emergency'},{...needs,purpose:'principal'},{...needs,liquidity:'instant'},{...needs,liquidity:'flexible'},{...needs,budget:1},{...needs,budget:300000}]){const result=wealthMatch(p,account,n,200000);assert.equal(result.ok,false);assert.ok(result.reasons.length);}
});

test('risk mismatch blocks even without a needs questionnaire',()=>{
 assert.equal(wealthMatch({...p,risk:4},account,null,200000).ok,false);
 assert.equal(wealthMatch(p,{...account,assessment:{...account.assessment,eligible:false}},null,200000).ok,false);
 assert.equal(wealthMatch(p,account,null,200000).ok,true);
});

test('missing assessment is not falsely described as product risk incompatibility',()=>{
 const result=wealthMatch(p,{risk:0,assessment:null},null,200000);
 assert.equal(result.ok,false);
 assert.deepEqual(result.reasons,['风险测评未完成或已过期']);
});

const test=require('node:test'),assert=require('node:assert/strict');
const {cashflowProfile,cashflowBudget,wealthMatch}=require('../static/wealth-guide.js');
test('profile uses full report expenses only, not transfers or subscriptions inferred from text',()=>{
 const transactions=[{at:'2026-07-01',kind:'expense',amount:-30000},{at:'2026-08-02',kind:'expense',amount:-60000},{at:'2026-09-03',kind:'expense',amount:-90000},{at:'2026-10-01',kind:'expense',amount:-999999},{at:'2026-09-01',kind:'transfer',amount:-500000},{at:'2026-09-01',kind:'income',amount:500000}];
 const p=cashflowProfile({start:'2026-07-01',end:'2026-09-30',transactions},1000000);
 assert.equal(p.total,180000);assert.equal(p.monthlyAverage,60000);assert.equal(p.incomplete,false);assert.equal(p.count,3);
});
test('sparse or empty ledger is explicitly insufficient',()=>{
 for(const transactions of [[],[{at:'2026-08-01',kind:'expense',amount:-10000}]])assert.equal(cashflowProfile({start:'2026-07-01',end:'2026-09-30',transactions},100000).incomplete,true);
});
test('budget preserves emergency reserve and planned commitments',()=>{
 assert.deepEqual(cashflowBudget(1000000,100000,6,100000,200000),{reserve:600000,remaining:300000,budget:200000});
 assert.throws(()=>cashflowBudget(1000000,100000,6,100000,300001));
 assert.throws(()=>cashflowBudget(100000,100000,6,0,1));
 for(const monthly of [0,-1,NaN,1.5])assert.throws(()=>cashflowBudget(1000000,monthly,6,0,10000));
 assert.throws(()=>cashflowBudget(1000000,100000,0,0,10000));
});
test('high balance cannot bypass risk or liquidity constraints',()=>{
 const p={risk:3,min:10000,holding_days:30,settlement_days:1};
 const a={risk:2,assessment:{valid:true,eligible:true,lowest:false,expires_at:'2099-01-01'}};
 const n={budget:100000,days:90,purpose:'idle',liquidity:'locked'};
 assert.equal(wealthMatch(p,a,n,100000000).ok,false);
 assert.equal(wealthMatch(p,{...a,risk:3},{...n,purpose:'principal'},100000000).ok,false);
 assert.equal(wealthMatch(p,{...a,risk:3},{...n,liquidity:'instant'},100000000).ok,false);
});

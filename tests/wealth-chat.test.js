const test=require('node:test'),assert=require('node:assert/strict');
const {wealthOrderCheck}=require('../static/wealth-chat.js');
const product={id:'p2',min:10000,risk:2};
const account={balance:100000,available:80000,risk:3,assessment:{valid:true,eligible:true,lowest:false,expires_at:'2099-01-01'}};
test('conversation order requires a fresh valid assessment for investment',()=>{
 assert.equal(wealthOrderCheck('invest',product,account,[],20000),null);
 for(const assessment of [null,{...account.assessment,valid:false},{...account.assessment,expires_at:'2020-01-01'},{...account.assessment,expires_at:'bad'}])assert.equal(wealthOrderCheck('invest',product,{...account,assessment},[],20000),'assessment');
});
test('conversation cannot bypass risk eligibility, lock, minimum or available balance',()=>{
 for(const patch of [{locked:true},{risk:1},{assessment:{...account.assessment,lowest:true}},{assessment:{...account.assessment,eligible:false}}])assert.ok(wealthOrderCheck('invest',product,{...account,...patch},[],20000));
 assert.match(wealthOrderCheck('invest',product,account,[],9000),/起购/);
 assert.match(wealthOrderCheck('invest',product,account,[],90000),/余额不足/);
 for(const amount of [0,-1,NaN,1.5,Number.MAX_SAFE_INTEGER+1])assert.ok(wealthOrderCheck('invest',product,account,[],amount));
});
test('redemption does not demand reassessment but must not exceed holding',()=>{
 const a={...account,assessment:null};
 assert.equal(wealthOrderCheck('redeem',product,a,[{product:'p2',amount:20000}],10000),null);
 assert.match(wealthOrderCheck('redeem',product,a,[],10000),/持仓/);
 assert.ok(wealthOrderCheck('other',product,account,[],10000));
});

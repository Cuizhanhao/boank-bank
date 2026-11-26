const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/p1.js','utf8');const context={};vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('function shouldShowRecovery'),source.indexOf('handleResult=async function(result){await originalHandleResult')),context);
test('completed merchant blocking and read-only checks are expected states, not recovery failures',()=>{
 assert.equal(context.shouldShowRecovery({message:'已阻止后续扣款',plan:{status:'executed',result:{merchant_control:{blocked:true}}},execution_trace:{status:'completed'}}),false);
 assert.equal(context.shouldShowRecovery({message:'商户扣款已阻止',merchant_check:{would_allow:false}}),false);
});
test('failed operations and invalid authorization still require recovery',()=>{
 assert.equal(context.shouldShowRecovery({message:'可用余额不足，当前步骤未执行。'}),true);
 assert.equal(context.shouldShowRecovery({message:'后续步骤失败',plan:{status:'executed',result:{merchant_control:{}}},execution_trace:{status:'failed'}}),true);
});

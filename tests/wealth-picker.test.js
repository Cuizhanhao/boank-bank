const {test}=require('node:test');const assert=require('node:assert/strict');
const {BankWealth}=require('../static/transfer.js');
test('generic wealth intent opens options without swallowing explicit orders or negations',()=>{
  for(const text of ['我要理财','我想理财','想买点理财','帮我看看理财产品','我要办理理财业务','投资理财'])assert.equal(BankWealth.wantsPicker(text),true,text);
  for(const text of ['我不要理财','取消理财','申购安心现金100元','赎回安心现金100元','理财安全吗','我要转账','先查余额然后理财'])assert.equal(BankWealth.wantsPicker(text),false,text);
});

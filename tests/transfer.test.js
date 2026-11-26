const test=require('node:test');
const assert=require('node:assert/strict');
const transfer=require('../static/transfer.js');
test('recipient label omits missing or legacy duplicate alias',()=>{
  const c={name:'赵六',phone:'139****5678',tail:'7777'};
  assert.equal(transfer.contactLabel(c),'赵六 · 139****5678 · 尾号 7777');
  assert.equal(transfer.contactLabel({...c,alias:'赵六'}),transfer.contactLabel(c));
  assert.match(transfer.contactLabel({...c,alias:'室友'}),/赵六 · 室友/);
});
test('review escapes memo and hides absent recipient alias',()=>{
  global.BankAnswers=require('../static/answers.js');
  const plan={status:'completed',memo:'<房租>',transfer_review:{payer:'储蓄卡',payee:{name:'张三',alias:''},fee:0}};
  const html=transfer.review(plan,String);
  assert.ok(!html.includes('收款人备注'));
  assert.ok(html.includes('&lt;房租&gt;'));
});
test('generic transfer intent opens picker without interpreting negations or specific payments',()=>{
  for(const text of ['我要转账','我想转账','转账','帮我转账'])assert.equal(transfer.wantsPicker(text),true);
  for(const text of ['不要转账','给张三转账500元','我要转账100元','怎么转账'])assert.equal(transfer.wantsPicker(text),false);
});
test('decimal input uses exact integer fen, including threshold and maximum',()=>{
  for(const [text,fen] of [['0.01',1],['1000',100000],['1000.01',100001],['1000000.00',100000000],['0.29',29]])assert.equal(transfer.amount(text),fen);
});
test('ambiguous and out of range amounts cannot produce a proposal',()=>{
  for(const text of ['','0','-1','1e3','1,000','1,2','0.001','1000000.01','五百','Infinity'])assert.throws(()=>transfer.amount(text));
});
test('no default recipient and no invented appointment time',()=>{
  assert.throws(()=>transfer.phrase(null,'500','instant',''));
  assert.throws(()=>transfer.phrase({name:'张三'},'500','scheduled',''));
  assert.equal(transfer.phrase({name:'张三'},'500','instant',''),'规则：给张三转账500.00元');
  assert.equal(transfer.phrase({name:'王芳'},'500','scheduled','2026-10-12T09:00'),'规则：预约2026-10-12 09:00 给王芳转账500.00元');
});

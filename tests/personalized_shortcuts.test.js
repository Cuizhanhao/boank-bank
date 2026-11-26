const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
function setup(){const writes=[];const c={document:{addEventListener(){}},localStorage:{setItem:(k,v)=>writes.push([k,v])}};vm.createContext(c);vm.runInContext(fs.readFileSync('static/compact-assistant.js','utf8'),c);return {c,writes};}
test('default shortcuts are six safe entry points; usage promotes an additional known feature',()=>{
  const {c}=setup();assert.equal(c.rankedShortcuts({}).length,6);assert.equal(c.rankedShortcuts({})[0].id,'transfer');
  assert.equal(c.rankedShortcuts({gold:3})[0].id,'gold');assert.equal(c.rankedShortcuts({gold:3}).length,6);
});
test('usage stores only whitelisted counters, never raw requests or recipient details',()=>{
  const {c,writes}=setup();c.recordShortcutUsage('给测试房东转账500元');
  assert.equal(writes.length,1);assert.equal(writes[0][1],'{"transfer":1}');
  for(const text of ['密码000000','验证码123456','不要转账','查询余额然后转账','转账到安全账户'])c.recordShortcutUsage(text);
  assert.equal(writes.length,1);
});
test('corrupted storage cannot inject labels, prompts or invalid counts',()=>{
  const {c}=setup();const clean=c.cleanShortcutUsage({gold:2,transfer:-1,card:1e20,balance:'99',evil:'转账100元'});
  assert.equal(JSON.stringify(clean),'{"gold":2}');assert.equal(JSON.stringify(c.cleanShortcutUsage(null)),'{}');
});

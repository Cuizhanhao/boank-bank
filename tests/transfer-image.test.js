const {test}=require('node:test');
const assert=require('node:assert/strict');
const image=require('../static/transfer-image.js');
const fs=require('node:fs');
const contact={name:'张三',tail:'1001'};
test('review is required; masked account never expanded; mismatch rejected',()=>{
  assert.equal(image.validate('6222 **** **** 1001','张三',contact,true),true);
  for(const args of [['1001','张三',contact,false],['1001','张三',null,true],['9999','张三',contact,true],['1001','李明',contact,true],['6222 ****','张三',contact,true]])assert.throws(()=>image.validate(...args));
});
test('image use only fills form; it does not send text, authorize or create transactions',()=>{
  const code=fs.readFileSync(require.resolve('../static/transfer-image.js'),'utf8');
  assert.ok(code.includes("fetch('/api/transfer/ocr'"));
  assert.ok(!/\b(chat|api)\(/.test(code));
  assert.ok(code.includes("get('image-reviewed').checked=false"));
  assert.ok(code.includes("addEventListener('close',reset)"));
});

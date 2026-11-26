const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
function setup({reduced=false}={}){
  let time=0,tick;const listeners=new Map(),nodes=[{data:'预计金额 ¥1,200.00，请核对账户。'},{data:'尚未转账 [K1] 😊'}];
  const classes=()=>({values:new Set(),add(s){this.values.add(s)},remove(s){this.values.delete(s)}});
  const block={classList:classes(),get textContent(){return nodes.map(n=>n.data).join('')}};
  const host={isConnected:true,classList:classes(),attrs:{},append(n){this.skip=n},setAttribute(k,v){this.attrs[k]=v},removeAttribute(k){delete this.attrs[k]},dispatchEvent(){}};
  const document={hidden:false,createTreeWalker(){let i=0;return {nextNode:()=>nodes[i++]||null}},createElement(){return {remove(){host.skip=null}}},addEventListener(k,v){listeners.set(k,v)},removeEventListener(k){listeners.delete(k)}};
  const context={module:{exports:{}},document,NodeFilter:{SHOW_TEXT:4},matchMedia:()=>({matches:reduced}),performance:{now:()=>time},setTimeout:f=>{tick=f;return 1},clearTimeout:()=>{tick=null},CustomEvent:function(){}};
  vm.runInNewContext(fs.readFileSync('static/reply-reveal.js','utf8'),context);
  return {reply:context.module.exports,host,nodes,listeners,document,content:{querySelectorAll:()=>[block]},advance(ms){time=ms;tick?.()}};
}
test('quick reveal preserves formatted text, whole amounts and emoji; finishes before actions unlock',async()=>{
  const h=setup(),original=h.nodes.map(n=>n.data);const completion=h.reply.show(h.host,h.content);
  assert.equal(h.host.attrs['aria-busy'],'true');assert.notDeepEqual(h.nodes.map(n=>n.data),original);
  assert.ok(h.reply.units(original[0]).includes('¥1,200.00'));
  h.advance(150);assert.ok(!h.nodes[0].data.includes('¥')||h.nodes[0].data.includes('¥1,200.00'));
  h.advance(2300);await completion;await h.reply.wait();
  assert.deepEqual(h.nodes.map(n=>n.data),original);assert.equal(h.host.attrs['aria-busy'],undefined);assert.equal(h.host.skip,undefined);assert.equal(h.listeners.size,0);
});
test('hidden tab and removed messages settle pending animation',async()=>{
  for(const hidden of [true,false]){const h=setup(),original=h.nodes.map(n=>n.data);const p=h.reply.show(h.host,h.content);
    if(hidden){h.document.hidden=true;h.listeners.get('visibilitychange')();}else{h.host.isConnected=false;h.advance(80)}
    await p;assert.equal(h.reply.pending.size,0);assert.deepEqual(h.nodes.map(n=>n.data),original);
  }
});
test('reduced motion uses the complete reply with no delay',async()=>{
  const h=setup({reduced:true}),original=h.nodes.map(n=>n.data);await h.reply.show(h.host,h.content);
  assert.equal(h.host.skip,undefined);assert.deepEqual(h.nodes.map(n=>n.data),original);assert.equal(h.reply.duration(10000),2200);
});

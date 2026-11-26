const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../static/app.js'),'utf8');

test('assistant opens directly into conversation with shortcuts and no service home',()=>{
  const design=source.slice(source.indexOf('function installAssistantDesign'));
  assert.ok(design.includes('starters.append(shortcuts)'));
  assert.ok(design.includes("'快捷指令栏'"));
  for(const removed of ['assistant-welcome','assistant-greeting','assistant-home-toggle','返回服务首页',"classList.add('assistant-home')"]){
    assert.ok(!design.includes(removed),removed);
  }
});
test('assistant shortcuts include common services and omit consultation',()=>{
  const start=source.indexOf('for(const [label,icon,action] of',source.indexOf('function installAssistantDesign'));
  const loop=source.slice(start,source.indexOf('starters.append(shortcuts)',start));
  const calls=[],buttons=[];
  const context={document:{createElement:()=>({}),body:{classList:{remove:()=>{}}}},shortcuts:{append:b=>buttons.push(b)},busy:false,toast:()=>{},
    BankTransfer:{open:()=>calls.push('transfer')},BankWealth:{showProducts:()=>calls.push('wealth')},
    openAccountDetails:()=>calls.push('details'),openStatement:()=>calls.push('statement'),
    chat:t=>calls.push(t),act:fn=>fn(),setView:v=>calls.push(v),$:()=>({close:()=>{}})};
  vm.runInNewContext(loop,context);
  assert.equal(buttons.length,7);
  assert.ok(!loop.includes('咨询与帮助'));
  buttons.forEach(b=>b.onclick());
  assert.deepEqual(calls,['transfer','bills','我要理财','details','details','修改支付密码','statement']);
  context.busy=true;buttons.forEach(b=>b.onclick());assert.equal(calls.length,7);
});

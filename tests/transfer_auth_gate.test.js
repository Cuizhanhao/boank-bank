const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const source=fs.readFileSync('static/app.js','utf8');
function setup(level,code){
  const calls=[],passwords=[],notes=[];let listener;
  const c={document:{addEventListener:(name,fn)=>listener=fn},currentPlan:{id:'p1',kind:'transfer',level},busy:false,$:()=>({value:code}),toast:x=>notes.push(x),openTransferPassword:x=>passwords.push(x),api:async(path,data)=>{calls.push({path,data});return {};},handleResult:async()=>{},act:fn=>{c.pending=fn();}};
  vm.createContext(c);vm.runInContext(source.slice(source.indexOf('function installTransferPasswordGate('),source.indexOf('function addPlanCompletionButton(')),c);c.installTransferPasswordGate();
  return {c,calls,passwords,notes,click:()=>listener({target:{id:'confirm-plan'},stopImmediatePropagation(){},preventDefault(){}})};
}
test('red transfer submits code without opening password dialog',async()=>{const s=setup('red','123456');s.click();await s.c.pending;assert.equal(s.passwords.length,0);assert.equal(s.calls.length,1);assert.equal(s.calls[0].data.code,'123456');assert.equal('password' in s.calls[0].data,false);});
test('red transfer with missing code does not submit',()=>{const s=setup('red','');s.click();assert.equal(s.calls.length,0);assert.equal(s.passwords.length,0);assert.equal(s.notes.length,1);});
test('yellow transfer still opens password dialog even with a supplied code',()=>{const s=setup('yellow','123456');s.click();assert.equal(s.passwords.length,1);assert.equal(s.calls.length,0);});

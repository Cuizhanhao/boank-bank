const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const source=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
function setup(){
  class Element{constructor(){this.children=[];}append(x){this.children.push(x);}setAttribute(){}remove(){}}
  const host=new Element(),calls=[],toasts=[],plan={id:'original',status:'pending',name:'张三',amount:10000,level:'red',editable_fields:['amount']};
  const context={document:{querySelectorAll:()=>[],createElement:()=>new Element()},$:()=>({lastElementChild:host}),currentPlan:plan,busy:false,yuan:n=>String(n),toast:t=>toasts.push(t),api:async(p,b)=>{calls.push([p,b]);return {};},handleResult:async()=>{},act:fn=>{context.promise=fn();}};
  vm.createContext(context);vm.runInContext(source.slice(0,source.indexOf('const $ =')),context);
  context.openReviewDialog=mode=>calls.push(['dialog',mode]);
  context.renderReviewOptions(plan);
  return {context,calls,toasts,buttons:host.children[0].children.slice(2)};
}
test('review and edit open visible dialog without executing a transaction',()=>{
  const s=setup();s.buttons[0].onclick();s.buttons[1].onclick();
  assert.deepEqual(s.calls,[['dialog','review'],['dialog','edit']]);
});
test('cancel submits captured plan id directly without proxy clicking',async()=>{
  const s=setup();s.buttons[2].onclick();await s.context.promise;
  assert.equal(s.calls[0][0],'cancel');assert.equal(s.calls[0][1].plan_id,'original');
});
test('busy and stale controls report status without issuing commands',()=>{
  const s=setup();s.context.busy=true;s.buttons[0].onclick();assert.match(s.toasts[0],/稍候/);
  s.context.busy=false;s.context.currentPlan={id:'new',status:'pending'};s.buttons[2].onclick();
  assert.match(s.toasts[1],/失效/);assert.equal(s.calls.length,0);
});

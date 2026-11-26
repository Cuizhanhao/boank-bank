const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const source=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
function setup(){
  class Element{
    constructor(tag){this.tag=tag;this.children=[];this.events={};}
    append(...nodes){this.children.push(...nodes);}
    setAttribute(k,v){this[k]=v;}
    addEventListener(k,fn){this.events[k]=fn;}
    remove(){this.removed=true;}
  }
  const messages=new Element('messages'),calls=[],notes=[];
  const context={document:{createElement:tag=>new Element(tag),querySelectorAll:()=>[]},$:()=>messages,message:text=>{notes.push(text);messages.lastElementChild=new Element('message');},statusNames:{waiting:'待确认',failed:'失败'},busy:false,api:async(path,body)=>{calls.push({path,body});return {message:'ok'};},handleResult:async()=>{},act:fn=>{context.pending=fn();}};
  vm.createContext(context);vm.runInContext(source.slice(0,source.indexOf('const $ =')),context);
  return {context,calls,notes,messages};
}
const tasks=[{id:'w1',status:'waiting',nodes:[{tool:'transfer',status:'waiting'}]},{id:'w2',status:'failed',nodes:[{tool:'bills',status:'failed'}]},{id:'w3',status:'completed',nodes:[]}];
test('cancel intent accepts direct phrases but not negation or unrelated cancellation',()=>{
  const {context:c}=setup();
  for(const s of ['取消任务链','请帮我取消任务链','停止当前任务链','取消办理','取消当前办理事项'])assert.equal(c.wantsWorkflowCancellation(s),true);
  for(const s of ['不要取消任务链','取消订阅','取消任务链后转账','怎么取消任务链'])assert.equal(c.wantsWorkflowCancellation(s),false);
});
test('selection never cancels automatically and submission targets selected chain only',async()=>{
  const s=setup();s.context.showWorkflowCancellation(tasks);
  const form=s.messages.lastElementChild.children[0],list=form.children[0],confirm=form.children[1];
  assert.equal(list.children.length,3);assert.equal(confirm.disabled,true);assert.equal(s.calls.length,0);
  list.children[2].children[0].events.change();
  assert.equal(confirm.disabled,false);assert.equal(s.calls.length,0);
  form.events.submit({preventDefault(){}});
  await s.context.pending;
  assert.equal(s.calls.length,1);assert.equal(s.calls[0].body.id,'w2');assert.equal(s.calls[0].body.action,'cancel');assert.equal(form.removed,true);
});
test('empty list and dismiss do not issue cancellation',()=>{
  const s=setup();s.context.showWorkflowCancellation([tasks[2]]);
  assert.match(s.notes[0],/暂无可取消/);assert.equal(s.calls.length,0);
  s.context.showWorkflowCancellation(tasks);
  const form=s.messages.lastElementChild.children[0];form.children[2].events.click();assert.equal(form.removed,true);assert.equal(s.calls.length,0);
});

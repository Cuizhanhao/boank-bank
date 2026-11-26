const {test}=require('node:test');const assert=require('node:assert/strict');const fs=require('node:fs');const vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../static/p1.js'),'utf8');
const functionSource=source.slice(source.indexOf('function assistantActiveWorkflows('),source.indexOf('function installAssistantTasks('));
const context={};vm.createContext(context);vm.runInContext(functionSource,context);
test('only ongoing workflows shown, pending authorization prioritized, no mutations',()=>{
  const workflows=['completed','cancelled','paused','failed','waiting','running'].map((status,i)=>({id:String(i),status,nodes:[{plan_id:String(i)}]}));
  const original=JSON.stringify(workflows);
  const result=context.assistantActiveWorkflows(workflows,{id:'4'});
  assert.equal(result.length,4);assert.equal(result[0].id,'4');assert.equal(JSON.stringify(workflows),original);
  assert.equal(context.assistantActiveWorkflows(null,null).length,0);
});
test('panel updates step progress, empty state and review action without automatic execution',async()=>{
  class Element{
    constructor(tag){this.tag=tag;this.children=[];this.textContent='';this.attrs={};this.dataset={};}
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;}
    setAttribute(k,v){this.attrs[k]=v;}
    after(node){panel=node;}
  }
  let panel;const events={};let opened=null,rendered=null,executions=0;
  const plan={id:'p1',status:'pending'};
  const workflow={id:'w1',status:'waiting',nodes:[{tool:'balance',status:'done'},{tool:'transfer',status:'waiting',plan_id:'p1'}]};
  const notified=[];
  const env={Event,document:{dispatchEvent:e=>notified.push(e.type),createElement:tag=>new Element(tag),querySelector:()=>new Element('div'),addEventListener:(name,fn)=>events[name]=fn},
    state:{workflows:[workflow],pending_plan:plan},busy:false,statusNames:{waiting:'待确认',done:'完成'},
    taskName:n=>n.tool,toolNames:{},toast:()=>{},refresh:async()=>{},act:async fn=>fn(),
    renderPlan:p=>rendered=p,openExistingWorkflow:(w,p)=>opened=[w,p],api:()=>{executions++;},handleResult:()=>{}};
  vm.createContext(env);vm.runInContext(source.slice(source.indexOf('function assistantActiveWorkflows(')),env);
  assert.equal(panel.children[1].textContent,'待确认 · 1/2 步完成');
  assert.equal(panel.dataset.workflowId,'w1');assert.ok(notified.includes('bank-assistance-state'));
  assert.equal(panel.children[2].children[1].attrs['aria-current'],'step');
  await panel.children[3].children[0].onclick();
  assert.equal(rendered,plan);assert.equal(opened[0],workflow);assert.equal(executions,0);
  env.state={workflows:[{...workflow,status:'completed'}],pending_plan:null};events['bank-state']();
  assert.equal(panel.children[1].textContent,'暂无进行中的任务');
  assert.equal(panel.dataset.workflowId,undefined);
});

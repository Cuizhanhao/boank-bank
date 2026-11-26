const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const source=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
function setup(status='executed',kind='transfer'){
  class Element{constructor(){this.children=[];}append(node){this.children.push(node);}}
  const box=new Element(),calls=[],messages={scrollTop:0,scrollHeight:500};
  const dialog={open:true,close(){calls.push('close');this.open=false;}};
  const input={value:'保留的草稿',focus(){calls.push('focus');},scrollIntoView(){calls.push('scroll');}};
  const plan={id:'p1',status,kind};
  const context={document:{createElement:()=>new Element()},currentPlan:plan,busy:false,
    $:id=>({'#review-dialog':dialog,'#chat-input':input,'#messages':messages}[id]),
    toast:t=>calls.push(t),renderPlan:p=>{calls.push(['render',p]);context.currentPlan=p;},
    openAssistant:()=>calls.push('open'),requestAnimationFrame:fn=>fn()};
  vm.createContext(context);vm.runInContext(source.slice(0,source.indexOf('function openReviewDialog')),context);
  context.addPlanCompletionButton(plan,box);
  return {box,calls,context,plan,input,messages,button:box.children[0]?.children[0]};
}
test('all executed business cards get a completion button; pending and failed cards do not',()=>{
  for(const kind of ['transfer','schedule_transfer','invest','redeem','card_apply','card_loss','subscription_list','subscription_cancel']){
    assert.equal(setup('executed',kind).button.textContent,'完成，返回对话');
  }
  for(const status of ['pending','failed','expired'])assert.equal(setup(status).button,undefined);
});

test('cancelled card offers return without executing anything or losing draft',()=>{
  const s=setup('cancelled');assert.equal(s.button.textContent,'返回对话');s.button.onclick();
  assert.deepEqual(s.calls,['close',['render',null],'open','scroll','focus']);
  assert.equal(s.input.value,'保留的草稿');
});

test('stale cancelled card cannot dismiss a newer task',()=>{
  const s=setup('cancelled');s.context.currentPlan={id:'p2',status:'pending'};s.button.onclick();
  assert.equal(s.context.currentPlan.id,'p2');assert.ok(!s.calls.includes('close'));
});
test('completion only dismisses the card and focuses conversation, preserving draft',()=>{
  const s=setup();s.button.onclick();
  assert.deepEqual(s.calls,['close',['render',null],'open','scroll','focus']);
  assert.equal(s.input.value,'保留的草稿');assert.equal(s.messages.scrollTop,500);
});
test('busy or stale completion button never dismisses a newer pending task',()=>{
  const s=setup();s.context.busy=true;s.button.onclick();assert.equal(s.context.currentPlan,s.plan);
  s.context.busy=false;s.context.currentPlan={id:'p2',status:'pending'};s.button.onclick();
  assert.equal(s.context.currentPlan.id,'p2');assert.ok(!s.calls.includes('close'));
});

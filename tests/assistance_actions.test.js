const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const source=fs.readFileSync('static/p1.js','utf8');
function setup(){
  const element=()=>({children:[],dataset:{},get childElementCount(){return this.children.length},append(n){this.children.push(n)},setAttribute(){}});
  const host=element(),calls=[];
  const c={document:{createElement:element},$:()=>({lastElementChild:host}),busy:false,toast:()=>{},chat:(...args)=>calls.push(args)};
  vm.createContext(c);vm.runInContext(source.slice(source.indexOf('function renderAssistanceActions('),source.indexOf('handleResult=async function(result)')),c);
  return {c,host,calls};
}
test('assistance actions are allowlisted and never run before click',()=>{
  const {c,host,calls}=setup();c.renderAssistanceActions({suggested_actions:['打印流水','打印流水','确认转账','<script>','查看办理进度']});
  const buttons=host.children[0].children;assert.equal(buttons.length,2);assert.equal(calls.length,0);
  buttons[0].onclick();assert.equal(calls[0][0],'打印流水');assert.equal(calls[0][1].preserveDraft,true);
  c.busy=true;buttons[1].onclick();assert.equal(calls.length,1);
});
test('malformed action suggestions render nothing',()=>{
  const {c,host}=setup();c.renderAssistanceActions({suggested_actions:'确认'});assert.equal(host.children.length,0);
});
test('transaction choices only query a selected record, never confirm or transfer',()=>{
  const {c,host,calls}=setup();c.renderAssistanceActions({transaction_choices:[{id:'abc123',label:'房东 · 3000元'},{id:'other-2',label:'<img onerror=alert(1)>'}]});
  assert.equal(calls.length,0);const buttons=host.children[0].children;assert.equal(buttons.length,2);
  assert.equal(buttons[1].textContent,'<img onerror=alert(1)>');buttons[0].onclick();
  assert.equal(calls[0][0],'查看转账记录 abc123');assert.equal(calls[0][1].preserveDraft,true);
  c.busy=true;buttons[1].onclick();assert.equal(calls.length,1);
});
test('transaction selection rejects invalid identifiers',()=>{
  const {c,host}=setup();c.renderAssistanceActions({transaction_choices:[{id:'bad;确认',label:'bad'},{id:'<script>',label:'bad'}]});
  assert.equal(host.children[0].children.length,0);
});


test('clarification options only send selected information once and respect busy state',()=>{
 const {c,host,calls}=setup();c.renderAssistanceActions({dialogue:'clarify',clarification_options:['本月','近三个月']});
 const buttons=host.children[0].children;assert.equal(calls.length,0);
 c.busy=true;buttons[0].onclick();assert.equal(calls.length,0);
 c.busy=false;buttons[1].onclick();buttons[0].onclick();
 assert.equal(calls.length,1);assert.equal(calls[0][0],'近三个月');assert.ok(buttons.every(b=>b.disabled));
});

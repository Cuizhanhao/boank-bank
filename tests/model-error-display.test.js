const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/app.js','utf8');
const chatSource=source.slice(source.indexOf('async function chat('),source.indexOf("document.addEventListener('click',e=>{const prompt="));

for(const reason of ['无法连接模型服务或请求超时，未创建任务。','模型密钥无效或已撤销。 未创建任务。','模型调用失败或输出未通过校验，未创建任务。']){
 test('chat preserves actionable backend model error: '+reason,async()=>{
  const messages=[],calls=[],host={children:[],append(n){this.children.push(n)}};
  const c={busy:false,document:{createElement:()=>({children:[],append(n){this.children.push(n)}})},$:s=>s==='#messages'?{lastElementChild:host}:{value:'',classList:{remove(){}},focus(){}},
   openAssistant(){},act:f=>f(),message:(...a)=>messages.push(a),wantsWorkflowCancellation:()=>false,
   api:async(path,body)=>{calls.push([path,body]);const e=Error(reason);e.safeModelRetry=true;throw e;},handleResult:async()=>{}};
  vm.createContext(c);vm.runInContext(chatSource,c);await c.chat('分析本月消费');
  assert.equal(messages[1][0],reason);assert.equal(calls.length,1);
  assert.equal(host.children[0].children.length,2); // Only explicit retry/edit, no automatic retry.
 });
}

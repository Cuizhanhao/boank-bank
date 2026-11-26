const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node{
 constructor(tag,text='',cls=''){this.tag=tag;this.textContent=text;this.className=cls;this.children=[];this.classList={add(){}};}
 append(...items){this.children.push(...items)}setAttribute(k,v){this[k]=v}remove(){this.removed=true}
}
function setup(){
 const host=new Node('article'),rendered=[],calls=[],tasks=[];
 const node=(...a)=>new Node(...a),card=(parent,title)=>{const n=node('section',title);parent.append(n);return n;};
 const c={state:{identity:{mode:'single-demo'}},moneyHidden:false,busy:false,document:{querySelectorAll:()=>[],addEventListener(){}},
 BankInsights:{node,card,detail:card,note:(p,t)=>p.append(node('p',t)),finish(){},valid:()=>true},
 $:()=>({lastElementChild:host}),yuan:v=>String(v),toast(){},act:fn=>{const task=fn();tasks.push(task);return task;},
 api:async(path,body)=>{calls.push([path,body]);return {user_profile:{allowed:true,enabled:1,revision:2,items:[{private:'SECRET_PROFILE'}]}};},handleResult:async r=>rendered.push(r)};
 vm.createContext(c);vm.runInContext(fs.readFileSync('static/user-profile.js','utf8'),c);return {c,host,rendered,calls,tasks};
}
function texts(n){return [n.textContent,...n.children.flatMap(texts)].join(' ')}
function descendants(n){return [n,...n.children.flatMap(descendants)]}
const profile={allowed:true,enabled:1,financial:0,shared:true,revision:1,items:[{private:'SECRET_PROFILE'}],statistics:{private:'SECRET_STATS'},graph:{private:'SECRET_GRAPH'}};
test('ordinary profile responses do not render or forward profile details',async()=>{
 const s=setup();await s.c.handleResult({message:'画像内部信息',user_profile:profile});
 assert.equal(s.host.children.length,0);assert.equal(s.rendered[0].user_profile,undefined);
 assert.ok(!JSON.stringify(s.rendered).includes('SECRET_'));assert.ok(!s.rendered[0].message.includes('画像'));
});
test('explicit settings expose controls but never the portrait or graph',async()=>{
 const s=setup();await s.c.handleResult({user_profile:profile,show_personalization_settings:true});
 const text=texts(s.host);assert.ok(text.includes('个性化设置'));assert.ok(text.includes('清除已保存偏好与目标'));
 assert.ok(!/SECRET_|关联依据|已保存偏好与目标（|画像/.test(text));assert.equal(s.calls.length,0);
 const form=descendants(s.host).find(n=>n.tag==='form');form.onsubmit({preventDefault(){}});await Promise.all(s.tasks);assert.equal(s.calls.length,0);
});
test('saving preference remains a deliberate action and shows no portrait afterwards',async()=>{
 const s=setup();await s.c.handleResult({message:'是否保存',profile_candidate:{id:'c',revision:1,values:{liquidity:'flexible'},shared:true}});
 assert.equal(s.calls.length,0);const button=descendants(s.host).find(n=>n.tag==='button'&&n.textContent==='确认长期保存');assert.ok(button);
 await button.onclick();assert.equal(s.calls[0][0],'profile/accept');assert.equal(s.calls[0][1].confirmed,true);
 assert.ok(s.rendered.every(r=>!r.user_profile));assert.ok(!JSON.stringify(s.rendered).includes('SECRET_'));
});
test('model candidate quotes use plain text and require a session-bound one-time action',async()=>{
 const s=setup();await s.c.handleResult({profile_candidate:{id:'proposal',revision:3,values:{liquidity:'flexible'},source:'model_candidate',evidence:{liquidity:'钱别困住 <img onerror=x>'}}});
 assert.ok(texts(s.host).includes('尚未用于筛选'));assert.ok(texts(s.host).includes('<img onerror=x>'));
 assert.equal(s.calls.length,0);
 await descendants(s.host).find(n=>n.tag==='button'&&n.textContent==='仅本次使用').onclick();
 assert.equal(s.calls[0][0],'profile/use');assert.equal(s.calls[0][1].candidate,'proposal');
 assert.equal(s.calls[0][1].confirmed,true);assert.equal(s.calls.length,1);
});
test('ignoring candidate does not submit a wealth change',async()=>{
 const s=setup();await s.c.handleResult({profile_candidate:{id:'proposal',revision:3,values:{liquidity:'flexible'}}});
 await descendants(s.host).find(n=>n.tag==='button'&&n.textContent==='忽略').onclick();
 assert.equal(s.calls[0][0],'profile/dismiss');assert.equal(s.calls.length,1);
});

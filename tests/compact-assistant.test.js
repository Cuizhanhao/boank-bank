const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('static/compact-assistant.js','utf8');
const context={document:{addEventListener(){}}};vm.createContext(context);vm.runInContext(source,context);
test('compact sidebar keeps latest user turn and every following response',()=>{
 const items=['assistant','user','assistant','user','assistant','system'].map(role=>({classList:{contains:x=>x===role}}));
 assert.equal(context.compactRoundStart(items),3);assert.equal(context.compactRoundStart([]),0);
});
test('critical notices must never be folded',()=>{
 assert.equal(context.compactCanFold('普通说明'.repeat(100)),true);
 for(const word of ['风险','确认','验证码','损失','未执行','失败','核对'])assert.equal(context.compactCanFold('普通说明'.repeat(100)+word),false);
 assert.equal(context.compactCanFold('短回答'),false);
});

test('reply metadata follows all business cards and ordering is idempotent',()=>{
 const node=name=>({name,classList:{contains:key=>key===name}});
 const body=node('answer-body'),copy=node('reply-tools'),related=node('answer-related'),evidence=node('response-evidence'),card=node('wealth-chat-card');
 const host={children:[body,copy,related,evidence,card],moves:0,append(n){this.children=this.children.filter(x=>x!==n);this.children.push(n);this.moves++;}};
 context.arrangeReply(host);
 assert.deepEqual(host.children,[body,card,evidence,copy,related]);
 const moves=host.moves;context.arrangeReply(host);assert.equal(host.moves,moves);
 assert.equal(host.children[1],card);
});
test('compact controls never authorize business; conversation reset requires its own click',()=>{
 assert.ok(source.includes('return openReviewDialog()'));
 assert.ok(!/api\(['"](?:confirm|cancel|workflow)/.test(source));
 assert.match(source,/confirm.onclick=.*api\('chat\/reset'/);
 assert.match(source,/待办业务、交易和审计记录会保留/);
});

test('conversation follows new replies only while reading the bottom',()=>{
 const box={scrollHeight:1000,scrollTop:100,clientHeight:300};context.$=()=>box;
 assert.equal(context.conversationNearBottom(box),false);
 vm.runInContext('conversationFollowing=false',context);
 context.followConversation();assert.equal(box.scrollTop,100);
 context.followConversation(true);assert.equal(box.scrollTop,1000);
 box.scrollTop=680;assert.equal(context.conversationNearBottom(box),true);
});

test('reply controls copy text without retrying banking operations',()=>{
 assert.ok(source.includes('navigator.clipboard.writeText'));
 assert.ok(source.includes('node.querySelector(\'.answer-body\')?.innerText'));
 assert.ok(!source.includes('重新生成'));
 const app=fs.readFileSync('static/app.js','utf8');
 assert.ok(app.includes('!e.isComposing&&e.keyCode!==229'));
});

test('only pending plans occupy the active business bar',()=>{
 const pending={id:'p',status:'pending'};
 assert.equal(context.compactPendingPlan(pending),pending);
 for(const status of ['executed','cancelled','expired','superseded','handoff'])assert.equal(context.compactPendingPlan({status}),null);
 assert.equal(context.compactPendingPlan(null),null);
 assert.ok(!source.includes('if(currentPlan)return expand()'));
});

test('completed result expands inline, deduplicates and returns focus without a dialog',()=>{
 const make=tag=>({tag,children:[],dataset:{},append(...nodes){this.children.push(...nodes);}});
 const host=make('div');const input={focus(){this.focused=true;}};
 const messages={querySelectorAll(selector){return selector==='.completed-result'?host.children.filter(n=>n.className==='completed-result'):[host];}};
 const isolated={document:{addEventListener(){},createElement:make},$:selector=>selector==='#messages'?messages:input,yuan:value=>'¥'+(value/100).toFixed(2)};
 vm.createContext(isolated);vm.runInContext(source,isolated);
 const plan={id:'p1',status:'executed',label:'转账',name:'测试人',amount:20000,result:{summary:'<script>不执行</script>',receipt:'R1',balance:80000}};
 isolated.renderCompletedResult(plan);isolated.renderCompletedResult(plan);
 assert.equal(host.children.length,1);
 const details=host.children[0];assert.equal(details.tag,'details');
 assert.equal(details.children[0].textContent,'转账 · 已完成 · ¥200.00');
 assert.equal(details.children[1].children[1].textContent,'结果说明：<script>不执行</script>');
 details.open=true;details.children[1].children.at(-1).onclick();
 assert.equal(details.open,false);assert.equal(input.focused,true);
 isolated.renderCompletedResult({...plan,id:'p2',status:'pending'});assert.equal(host.children.length,1);
});

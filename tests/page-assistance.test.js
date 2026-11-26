const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('static/compact-assistant.js','utf8');
const context={document:{addEventListener(){}}};vm.createContext(context);vm.runInContext(source,context);
test('assistance follows assessment and pending authorization without claiming success',()=>{
 assert.equal(context.assistanceHint('assessment',null,{valid:false}).title,'风险测评');
 assert.equal(context.assistanceHint('overview',{status:'pending'}).action,'review');
 assert.equal(context.assistanceHint('wealth',null,{valid:false}).action,'assessment');
 assert.equal(context.assistanceHint('wealth',null,{valid:true}).action,'conversation');
});
test('active workflow takes precedence over completed initiating operation',()=>{
 assert.equal(context.assistanceHint('overview',{status:'executed'},null,{status:'waiting'}).action,'workflow');
 assert.match(context.assistanceHint('overview',{status:'executed'}).text,/等待后续/);
 assert.equal(context.assistanceHint('overview',{status:'cancelled'}).action,'conversation');
});
test('guidance does not submit business or read secret inputs',()=>{
 const implementation=source.slice(source.indexOf('function installPageAssistance'),source.indexOf('function entryReminderText'));
 assert.doesNotMatch(implementation,/api\(|localStorage|\.value|setInterval/);
 assert.match(implementation,/业务和预约不会暂停/);
});

test('entry reminder is silent when empty and does not label large spending as fraud',()=>{
 assert.equal(context.entryReminderText({bill_count:0,subscription_count:0}),'');
 assert.equal(context.entryReminderText({bill_count:-1,subscription_count:1}),'');
 const text=context.entryReminderText({bill_count:2,subscription_count:1});
 assert.match(text,/2 笔/);assert.match(text,/1 项/);assert.match(text,/不代表异常或欺诈/);
});
test('speech is opt in, deduplicated, replayable and cancellable',()=>{
 const spoken=[],statuses=[];let cancelled=0;
 const synth={cancel(){cancelled++;},getVoices(){return [{lang:'zh-CN',name:'中文'}];},speak(u){spoken.push(u);}};
 const speaker=context.createAssistanceSpeaker(synth,function(text){this.text=text;},s=>statuses.push(s));
 speaker.speak('指引');assert.equal(spoken.length,0);
 speaker.setEnabled(true);speaker.speak('指引');speaker.speak('指引');assert.equal(spoken.length,1);
 assert.equal(spoken[0].lang,'zh-CN');
 speaker.speak('指引',true);assert.equal(spoken.length,2);
 speaker.stop();spoken[1].onstart();assert.notEqual(statuses.at(-1),'正在播报操作指引');
 speaker.setEnabled(false);speaker.speak('新指引');assert.equal(spoken.length,2);assert.ok(cancelled>0);
});
test('speech failure and unsupported browser gracefully retain text',()=>{
 assert.equal(context.createAssistanceSpeaker(null,null,()=>{}).supported,false);
 let status='';const speaker=context.createAssistanceSpeaker({cancel(){},getVoices(){return [];},speak(){throw Error('unavailable');}},function(){},s=>status=s);
 speaker.setEnabled(true);speaker.speak('指引');assert.match(status,/文字指引/);
});

test('selected workflow wins; otherwise match the pending plan before another workflow',()=>{
 const a={id:'a',status:'waiting',nodes:[{plan_id:'old'}]},b={id:'b',status:'paused',nodes:[{plan_id:'new'}]},ended={id:'end',status:'done'};
 assert.equal(context.assistanceWorkflow([a,b,ended],{id:'new',status:'pending'},'a').id,'a');
 assert.equal(context.assistanceWorkflow([a,b,ended],{id:'new',status:'pending'},'missing').id,'b');
 assert.equal(context.assistanceWorkflow([ended],null,'end'),undefined);
});

test('inline steps and each sensitive dialog have distinct actionable guidance',()=>{
 assert.equal(context.assistanceStep('order').progress,'');
 assert.equal(context.assistanceStep('assessment',7,20).progress,'第 7 / 20 题');
 assert.equal(context.assistanceStep('assessment-confirm',21,21).progress,'待提交');
 assert.equal(context.assistanceStep('assessment-done').progress,'');
 assert.equal(context.assistanceStep('cancelled').action,'conversation');
 assert.match(context.assistanceStep('statement').text,/日期范围.*强验证/);
 assert.match(context.assistanceStep('password-change').text,/验证码强验证/);
 assert.match(context.assistanceStep('rollback').text,/哪些已记账/);
 assert.notEqual(context.assistanceStep('recipient').text,context.assistanceStep('amount').text);
 assert.equal(context.assistanceStep('unknown'),null);
});

test('outcomes do not confuse scheduling or redemption with money arriving',()=>{
 assert.match(context.assistanceOutcome({status:'executed',kind:'schedule_transfer'}).text,/尚未实际转出/);
 assert.match(context.assistanceOutcome({status:'executed',kind:'redeem'}).text,/不等于已到账/);
 assert.match(context.assistanceOutcome({status:'executed',kind:'transfer'}).text,/已记账/);
 assert.match(context.assistanceOutcome({status:'cancelled'}).title,/已取消/);
 assert.match(context.assistanceOutcome({status:'expired'}).title,/已过期/);
 assert.equal(context.assistanceOutcome({status:'pending'}),null);
});

test('speech stops for microphone use and does not repeat the previous step on return',()=>{
 const spoken=[];let cancelled=0;
 const speaker=context.createAssistanceSpeaker({cancel(){cancelled++;},getVoices(){return [];},speak(u){spoken.push(u);}},function(text){this.text=text;},()=>{});
 speaker.setEnabled(true);speaker.setRate(0.8);speaker.speak('第一步');assert.equal(spoken[0].rate,0.8);
 speaker.suspend(true);speaker.speak('第二步');speaker.speak('第二步',true);assert.equal(spoken.length,1);assert.ok(cancelled>0);
 speaker.suspend(false);speaker.speak('第一步');assert.equal(spoken.length,1);
 speaker.setRate(1.2);speaker.speak('第二步');assert.equal(spoken[1].rate,1.2);
 speaker.setRate(99);speaker.speak('第三步');assert.equal(spoken[2].rate,1.2);
});

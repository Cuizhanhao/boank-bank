const test=require('node:test');
const assert=require('node:assert/strict');
const Voice=require('../static/voice.js');
class Recognition{
  constructor(){Recognition.last=this;}
  start(){this.started=true;}
  stop(){this.stops=(this.stops||0)+1;}
  abort(){this.aborted=true;}
  result(...text){this.onresult({results:text.map(transcript=>[{transcript}])});}
}
function setup(R=Recognition){
  const sent=[],errors=[],preview=[];const voice=new Voice(R,{send:t=>sent.push(t),error:(code,text)=>errors.push({code,text}),preview:t=>preview.push(t)});
  return {voice,sent,errors,preview};
}
test('real-time interim updates do not send while held; release waits for final result',()=>{
  const {voice,sent,preview}=setup();voice.start();const r=Recognition.last;
  assert.equal(r.continuous,true);assert.equal(r.interimResults,true);
  r.result('给张三转账五百');assert.equal(preview[0],'给张三转账五百');assert.equal(sent.length,0);
  voice.release();r.result('给张三转账500元');assert.equal(sent.length,0);r.onend();
  assert.deepEqual(sent,['给张三转账500元']);r.onend();assert.equal(sent.length,1);
});
test('multiple recognition segments accumulate, corrected interim replaces previous text',()=>{
  const {voice,sent}=setup();voice.start();const r=Recognition.last;r.result('查询余额，','然后');r.result('查询余额，','然后看账单');voice.release();r.onend();
  assert.deepEqual(sent,['查询余额，然后看账单']);
});
test('release is idempotent and simultaneous start is rejected',()=>{
  const {voice}=setup();assert.equal(voice.start(),true);assert.equal(voice.start(),false);assert.equal(voice.release(),true);assert.equal(voice.release(),false);assert.equal(Recognition.last.stops,1);voice.cancel();
});
test('recognition ending before release is never sent',()=>{
  const {voice,sent,errors}=setup();voice.start();Recognition.last.result('查询余额');Recognition.last.onend();voice.release();assert.equal(sent.length,0);assert.equal(errors[0].code,'ended-early');
});
test('cancellation discards all late callbacks and preserves recognized text via error callback',()=>{
  const {voice,sent,preview,errors}=setup();voice.start();const old=Recognition.last;old.result('查询余额');voice.cancel();old.result('确认');old.onend();assert.equal(old.aborted,true);assert.equal(sent.length,0);assert.equal(preview.length,1);assert.equal(errors[0].text,'查询余额');
});
test('permission and network failures never send, even after release',()=>{
  for(const code of ['not-allowed','network','audio-capture']){
    const {voice,sent,errors}=setup();voice.start();const r=Recognition.last;r.result('余额');voice.release();r.onerror({error:code});r.onend();assert.equal(sent.length,0);assert.equal(errors[0].code,code);
  }
});
test('empty recording does not submit',()=>{const {voice,sent,errors}=setup();voice.start();voice.release();Recognition.last.onend();assert.equal(sent.length,0);assert.equal(errors[0].code,'no-speech');});
test('bare spoken confirmation cannot authorize or submit',()=>{
  for(const text of ['确认','确认转账。','好的']){
    const {voice,sent,errors}=setup();voice.start();Recognition.last.result(text);voice.release();Recognition.last.onend();assert.equal(sent.length,0);assert.equal(errors[0].code,'confirmation');
  }
});
test('oversized transcript is not silently truncated and sent',()=>{
  const {voice,sent,errors}=setup();voice.start();Recognition.last.result('字'.repeat(1001));voice.release();Recognition.last.onend();assert.equal(sent.length,0);assert.equal(errors[0].text.length,1001);
});
test('unsupported engine and constructor or start errors are safe',()=>{
  const bad=[null,class{constructor(){throw Error('no');}},class extends Recognition{start(){throw Error('no');}}];
  for(const R of bad){const {voice,sent,errors}=setup(R);assert.equal(voice.start(),false);assert.equal(sent.length,0);assert.equal(errors.length,1);}
});
test('late start after release requests stop again',()=>{
  const {voice}=setup();voice.start();const r=Recognition.last;r.stop=()=>{throw Error('not started');};voice.release();let stopped=false;r.stop=()=>{stopped=true;};r.onstart();assert.equal(stopped,true);voice.cancel();
});
test('old session callbacks cannot affect new recording',()=>{
  const {voice,sent}=setup();voice.start();const old=Recognition.last;voice.cancel();voice.start();old.result('old');old.onend();Recognition.last.result('new');voice.release();Recognition.last.onend();assert.deepEqual(sent,['new']);
});
test('release watchdog and duration limit cancel rather than send',t=>{
  t.mock.timers.enable({apis:['setTimeout']});
  const a=setup();a.voice.start();Recognition.last.result('余额');a.voice.release();t.mock.timers.tick(3001);assert.equal(a.errors[0].code,'finish-timeout');assert.equal(a.sent.length,0);
  const b=setup();b.voice.start();t.mock.timers.tick(60001);assert.equal(b.errors[0].code,'time-limit');assert.equal(b.sent.length,0);
});

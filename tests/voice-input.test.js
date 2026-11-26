const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const Voice=require('../static/voice.js');
function setup(supported=true){
  const nodes=new Map(),timers=new Map(),calls=[];let next=1,last;
  class Element{
    constructor(){this.handlers={};this.value='';this.textContent='';this.classList={add(){},remove(){}};}
    set id(id){this._id=id;nodes.set('#'+id,this);}get id(){return this._id;}
    set innerHTML(html){for(const m of html.matchAll(/id="([^"]+)"/g)){const node=new Element();node.id=m[1];}}
    setAttribute(){} replaceChildren(){} after(){} append(){}
    addEventListener(name,fn){(this.handlers[name]??=[]).push(fn);}
    dispatchEvent(event){for(const fn of this.handlers[event.type]||[])fn(event);}
    fire(name,extra={}){for(const fn of this.handlers[name]||[])fn({preventDefault(){},button:0,isPrimary:true,pointerId:7,...extra});}
    showModal(){this.open=true;}close(){this.open=false;}
    setPointerCapture(id){this.capture=id;}hasPointerCapture(id){return this.capture===id;}releasePointerCapture(){this.capture=null;}
  }
  const document=new Element();document.hidden=false;document.body=new Element();document.createElement=()=>new Element();
  const window=new Element();
  if(supported)window.SpeechRecognition=class{constructor(){last=this;}start(){}stop(){}abort(){}result(text){this.onresult({results:[[{transcript:text}]]});}};
  for(const id of ['#chat-form .input-foot','#chat-input','#privacy-toggle'])nodes.set(id,new Element());
  const context={CustomEvent,document,window,$:id=>nodes.get(id),busy:false,moneyHidden:false,BankHoldVoice:Voice,setTimeout:fn=>{const id=next++;timers.set(id,fn);return id;},clearTimeout:id=>timers.delete(id),chat:async(text,options)=>{calls.push({text,options});return context.response;},response:{message:'ok'}};
  vm.runInNewContext(fs.readFileSync(require.resolve('../static/voice-input.js'),'utf8'),context);
  return {context,nodes,document,window,calls,get r(){return last;},button:nodes.get('#voice-open'),tick(){const tasks=[...timers.values()];timers.clear();tasks.forEach(fn=>fn());},accept(){nodes.get('#voice-consent-yes').onclick();}};
}
test('short tap does not open microphone; first long press asks consent without recording',()=>{
  const s=setup();s.button.fire('pointerdown');s.button.fire('pointerup');s.tick();assert.equal(s.r,undefined);
  s.button.fire('pointerdown');s.tick();assert.equal(s.nodes.get('#voice-consent-dialog').open,true);assert.equal(s.r,undefined);
});
test('long hold previews live text then release sends once without altering typed draft',async()=>{
  const s=setup();s.accept();s.nodes.get('#chat-input').value='已有草稿';s.button.fire('pointerdown');s.tick();s.r.result('查询余额');
  assert.equal(s.nodes.get('#voice-preview').textContent,'查询余额');assert.equal(s.calls.length,0);
  s.button.fire('pointerup');s.r.onend();s.r.onend();await Promise.resolve();
  assert.equal(s.calls.length,1);assert.equal(s.calls[0].text,'查询余额');assert.equal(s.calls[0].options.preserveDraft,true);assert.equal(s.nodes.get('#chat-input').value,'已有草稿');
});
test('keyboard hold/release supported, key repeat cannot restart',()=>{
  const s=setup();s.accept();s.button.fire('keydown',{key:' '});s.tick();const r=s.r;s.button.fire('keydown',{key:' ',repeat:true});assert.equal(s.r,r);r.result('账单');s.button.fire('keyup',{key:' '});r.onend();assert.equal(s.calls.length,1);
});
test('escape, pointer cancellation and backgrounding never send',()=>{
  for(const event of ['escape','pointer','background']){
    const s=setup();s.accept();s.button.fire('pointerdown');s.tick();s.r.result('查询余额');
    if(event==='escape')s.document.fire('keydown',{key:'Escape'});
    if(event==='pointer')s.button.fire('pointercancel');
    if(event==='background'){s.document.hidden=true;s.document.fire('visibilitychange');}
    s.button.fire('pointerup');s.r.onend();assert.equal(s.calls.length,0);assert.equal(s.nodes.get('#chat-input').value,'查询余额');
  }
});
test('busy or privacy mode prevents microphone start; busy on release retains draft',()=>{
  const s=setup();s.accept();s.context.busy=true;s.button.fire('pointerdown');s.tick();assert.equal(s.r,undefined);
  s.context.busy=false;s.context.moneyHidden=true;s.button.fire('pointerdown');s.tick();assert.equal(s.r,undefined);
  s.context.moneyHidden=false;s.button.fire('pointerdown');s.tick();s.r.result('余额');s.context.busy=true;s.button.fire('pointerup');s.r.onend();assert.equal(s.calls.length,0);assert.equal(s.nodes.get('#chat-input').value,'余额');
});
test('request failure keeps recognized text alongside preexisting draft',async()=>{
  const s=setup();s.accept();s.context.response=undefined;s.nodes.get('#chat-input').value='旧草稿';s.button.fire('pointerdown');s.tick();s.r.result('账单');s.button.fire('pointerup');s.r.onend();await new Promise(resolve=>setImmediate(resolve));assert.equal(s.nodes.get('#chat-input').value,'旧草稿\n账单');
});
test('unsupported browser tells user to type and never opens consent or microphone',()=>{
  const s=setup(false);s.button.fire('pointerdown');s.tick();assert.equal(s.r,undefined);assert.match(s.nodes.get('#voice-status').textContent,/不支持/);
});

test('microphone activity suspends guidance until recognition has ended, including keyboard cancel',()=>{
 const s=setup(),activity=[];s.document.addEventListener('bank-voice-activity',e=>activity.push(e.detail));s.accept();
 s.button.fire('keydown',{key:' '});s.tick();assert.deepEqual(activity,[true]);
 s.document.fire('keydown',{key:'Escape'});assert.equal(activity.at(-1),false);assert.equal(s.calls.length,0);
});

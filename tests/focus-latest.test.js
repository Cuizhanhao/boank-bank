const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
const code=source.slice(source.indexOf('function focusLatestConversation'),source.indexOf('function openReviewDialog'));
test('focus view scrolls to newest message after layout without changing draft',()=>{
  let frame;const input={value:'尚未发送的草稿',focus(o){assert.equal(o.preventScroll,true);}};
  const messages={scrollTop:10,scrollHeight:100};
  const context={$:s=>s==='#chat-input'?input:messages,requestAnimationFrame:fn=>{frame=fn;}};
  vm.runInNewContext(code,context);context.focusLatestConversation({open:true});
  assert.equal(messages.scrollTop,10);messages.scrollHeight=900;frame();
  assert.equal(messages.scrollTop,900);assert.equal(input.value,'尚未发送的草稿');
});
test('closing before next frame does not move sidebar scroll',()=>{
  let frame;const messages={scrollTop:20,scrollHeight:900};const dialog={open:true};
  const context={$:s=>s==='#chat-input'?{focus(){}}:messages,requestAnimationFrame:fn=>{frame=fn;}};
  vm.runInNewContext(code,context);context.focusLatestConversation(dialog);dialog.open=false;frame();
  assert.equal(messages.scrollTop,20);
});

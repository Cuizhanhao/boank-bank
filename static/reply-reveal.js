'use strict';
// Presentation only. The server's validated response is complete before this runs.
const BankReply = {
  pending:new Set(),
  units(text){return String(text).match(/[¥￥]?[+-]?\d[\d,.]*(?:%|元)?|\[K\d+\]|[\s\S]/gu)||[];},
  duration(length){return Math.min(2200,Math.max(260,length*6));},
  async wait(){while(this.pending.size)await Promise.all([...this.pending]);},
  show(host,content){
    if(!host.isConnected||document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches)return Promise.resolve();
    const walker=document.createTreeWalker(content,NodeFilter.SHOW_TEXT),parts=[];
    let node,total=0;
    while((node=walker.nextNode())){const units=this.units(node.data);parts.push({node,text:node.data,units,start:total});total+=units.length;}
    if(total<12)return Promise.resolve();
    const blocks=[...content.querySelectorAll('p,li,h3,h4,blockquote')];
    let resolve,timer,done=false;
    const completion=new Promise(r=>{resolve=r;});this.pending.add(completion);
    const follow=()=>{if(typeof followConversation==='function')followConversation();};
    const finish=()=>{
      if(done)return;done=true;clearTimeout(timer);
      for(const part of parts)part.node.data=part.text;
      blocks.forEach(block=>block.classList.remove('reply-block-pending'));
      host.classList.remove('reply-revealing');host.removeAttribute('aria-busy');
      document.removeEventListener('visibilitychange',visibility);
      this.pending.delete(completion);resolve();
      if(host.isConnected){host.dispatchEvent(new CustomEvent('bank-reply-ready',{bubbles:true}));follow();}
    };
    const visibility=()=>{if(document.hidden)finish();};
    host.classList.add('reply-revealing');host.setAttribute('aria-busy','true');
    parts.forEach(part=>{part.node.data='';});blocks.forEach(block=>block.classList.add('reply-block-pending'));
    document.addEventListener('visibilitychange',visibility);
    const start=performance.now(),duration=this.duration(total);
    const tick=()=>{
      if(!host.isConnected)return finish();
      const count=Math.min(total,Math.max(1,Math.ceil(total*(performance.now()-start)/duration)));
      for(const part of parts){const text=part.units.slice(0,Math.max(0,count-part.start)).join('');if(part.node.data!==text)part.node.data=text;}
      blocks.forEach(block=>{if(block.textContent.trim())block.classList.remove('reply-block-pending');});
      follow();
      if(count>=total)return finish();
      timer=setTimeout(tick,32);
    };
    tick();return completion;
  }
};
if(typeof module!=='undefined')module.exports=BankReply;

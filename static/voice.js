'use strict';
// Proposes chat messages only; never confirms a banking operation.
class BankHoldVoice {
  constructor(Recognition,callbacks={}){this.Recognition=Recognition;this.callbacks=callbacks;this.current=null;}
  start(){
    if(this.current)return false;
    if(!this.Recognition){this.callbacks.error?.('unsupported','');return false;}
    let r;try{r=new this.Recognition();}catch{this.callbacks.error?.('start-failed','');return false;}
    const s={r,text:'',released:false};this.current=s;
    r.lang='zh-CN';r.continuous=true;r.interimResults=true;
    r.onstart=()=>{if(this.current===s&&s.released)this.stop(s);};
    r.onresult=e=>{
      if(this.current!==s)return;
      s.text=Array.from(e.results,result=>result[0].transcript).join('');
      if(s.text.length>1000){this.cancel('too-long');return;}
      this.callbacks.preview?.(s.text);
    };
    r.onerror=e=>{if(this.current===s)this.cancel(e.error||'recognition-failed');};
    r.onend=()=>{
      if(this.current!==s)return;
      if(!s.released){this.cancel('ended-early');return;}
      this.current=null;this.clear(s);
      const text=s.text.trim();
      if(!text){this.callbacks.error?.('no-speech','');return;}
      if(/^(确认|确定|同意|执行|确认执行|确认转账|是的|好的|可以)[，。！？!?.\s]*$/.test(text)){this.callbacks.error?.('confirmation',text);return;}
      this.callbacks.send?.(text);
    };
    s.limit=setTimeout(()=>{if(this.current===s)this.cancel('time-limit');},60000);s.limit.unref?.();
    try{r.start();return this.current===s;}catch{this.cancel('start-failed');return false;}
  }
  clear(s){clearTimeout(s.limit);clearTimeout(s.finish);}
  stop(s){try{s.r.stop();}catch{/* onstart retries if microphone permission is still pending. */}}
  release(){
    const s=this.current;if(!s||s.released)return false;s.released=true;
    s.finish=setTimeout(()=>{if(this.current===s)this.cancel('finish-timeout');},3000);s.finish.unref?.();
    this.stop(s);return true;
  }
  cancel(reason='cancelled'){
    const s=this.current;if(!s)return;this.current=null;this.clear(s);try{s.r.abort();}catch{}
    this.callbacks.error?.(reason,s.text);
  }
}
if(typeof module!=='undefined')module.exports=BankHoldVoice;

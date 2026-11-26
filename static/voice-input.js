'use strict';
function installHoldVoice(){
  const button=document.createElement('button');button.type='button';button.id='voice-open';button.className='text-button';button.textContent='按住说话';button.setAttribute('aria-describedby','voice-help voice-status');
  const help=document.createElement('span');help.id='voice-help';help.textContent='松手发送 · Esc取消';
  $('#chat-form .input-foot').replaceChildren(button,help);
  button.title='按住说话，松手发送；也可聚焦后按住空格';
  const panel=document.createElement('div');panel.id='voice-live';panel.innerHTML='<p id="voice-status" role="status" aria-live="polite"></p><p id="voice-preview" aria-label="实时识别文字"></p>';
  $('#chat-form .input-foot').after(panel);
  const consent=document.createElement('dialog');consent.id='voice-consent-dialog';consent.innerHTML='<h2>启用长按语音输入</h2><p>长按时请求麦克风并实时识别，松手后自动发送识别文字给泊岸客。当前配置云端模型时，文字也会发送给该模型服务。</p><p>浏览器可能将音频发送给其语音服务商，需要网络支持。本应用不保存音频；发送的文字会进入会话记录。请勿说出密码、验证码或完整卡号。</p><p>语音只提交需求，不能代替交易确认。按Esc、切到后台或识别失败时不发送。</p><button type="button" class="primary" id="voice-consent-yes">同意，返回后按住说话</button> <button type="button" class="secondary" id="voice-consent-no">暂不使用</button>';
  document.body.append(consent);
  let accepted=false,held=false,pointer=null,key=null,arming=null,working=false;
  const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
  const status=text=>{$('#voice-status').textContent=text;};
  function idle(){working=false;document.dispatchEvent(new CustomEvent('bank-voice-activity',{detail:false}));button.classList.remove('listening');button.textContent='按住说话';button.setAttribute('aria-pressed','false');}
  function retain(text){if(!text)return;const input=$('#chat-input');input.value=(input.value?input.value+'\n':'')+text;}
  const errors={unsupported:'当前浏览器不支持语音识别，请使用文字输入。','not-allowed':'麦克风未授权，请在浏览器设置中允许后重试。','audio-capture':'没有可用麦克风，请检查设备。',network:'语音服务连接失败，请使用文字输入。','no-speech':'未听到内容，请按住再说一次。','ended-early':'识别提前结束，请松手后重试。','finish-timeout':'识别服务未及时结束，未自动发送。','time-limit':'已达到60秒上限，未自动发送。','too-long':'内容超过1000字，未自动发送，请编辑缩短。',confirmation:'语音不能确认交易，请核对操作卡片并在页面确认。',cancelled:'语音已取消，未发送。'};
  const voice=new BankHoldVoice(Recognition,{
    preview:text=>{$('#voice-preview').textContent=text;},
    error:(code,text)=>{idle();retain(text);status((errors[code]||'语音识别失败，未发送，请重试。')+(text?' 已识别文字已保留在输入框。':''));},
    send:async text=>{
      if(busy||moneyHidden||document.hidden){idle();retain(text);status('当前不便发送，已保留为文字草稿。');return;}
      status('已松手，正在发送…');button.textContent='正在发送…';
      try{const result=await chat(text,{preserveDraft:true});if(!result){retain(text);status('未获得响应，文字已保留。请检查会话结果，勿重复提交。');}else status('语音消息已发送。资金操作仍需核对卡片并确认。');}
      catch{retain(text);status('发送失败，文字已保留，请检查会话结果。');}
      finally{idle();}
    }
  });
  function begin(){
    if(held||working)return false;
    if(busy){status('助手正在处理上一条请求，请稍后再说。');return false;}
    if(moneyHidden){status('请先关闭隐私模式，再使用语音输入。');return false;}
    if(!Recognition){status(errors.unsupported);return false;}
    held=true;
    arming=setTimeout(()=>{
      arming=null;if(!held)return;
      if(!accepted){held=false;pointer=null;key=null;consent.showModal();return;}
      working=true;document.dispatchEvent(new CustomEvent('bank-voice-activity',{detail:true}));$('#voice-preview').textContent='';button.textContent='正在聆听 · 松手发送';button.classList.add('listening');button.setAttribute('aria-pressed','true');status('正在请求麦克风或识别… 松手发送，Esc取消。');voice.start();
    },250);
    return true;
  }
  function release(){if(!held)return;held=false;clearTimeout(arming);arming=null;if(voice.current){status('正在结束识别并发送…');voice.release();}}
  function cancel(){held=false;pointer=null;key=null;clearTimeout(arming);arming=null;voice.cancel();}
  button.addEventListener('pointerdown',e=>{if(e.button!==0||!e.isPrimary)return;e.preventDefault();if(begin()){pointer=e.pointerId;button.setPointerCapture(e.pointerId);}});
  button.addEventListener('pointerup',e=>{if(e.pointerId!==pointer)return;pointer=null;release();if(button.hasPointerCapture(e.pointerId))button.releasePointerCapture(e.pointerId);});
  button.addEventListener('pointercancel',cancel);
  button.addEventListener('lostpointercapture',()=>{if(held)cancel();});
  button.addEventListener('contextmenu',e=>e.preventDefault());
  button.addEventListener('click',e=>{e.preventDefault();if(!working&&!held)status(Recognition?'请长按按钮说话，松手自动发送；也可按住空格。':errors.unsupported);});
  button.addEventListener('keydown',e=>{if(![' ','Enter'].includes(e.key))return;e.preventDefault();if(!e.repeat&&begin())key=e.key;});
  button.addEventListener('keyup',e=>{if(e.key===key){e.preventDefault();key=null;release();}});
  button.addEventListener('blur',()=>{if(key)cancel();});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')cancel();});
  window.addEventListener('blur',cancel);window.addEventListener('pagehide',cancel);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)cancel();});
  $('#privacy-toggle').addEventListener('click',()=>{if(moneyHidden){cancel();$('#voice-preview').textContent='';}});
  $('#voice-consent-yes').onclick=()=>{accepted=true;consent.close();status('已同意。按住按钮说话，松手自动发送。');};
  $('#voice-consent-no').onclick=()=>consent.close();
  if(!Recognition)status(errors.unsupported);
}
installHoldVoice();

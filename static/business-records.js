'use strict';
// Business results remain reachable from conversation; no demo feature catalog.
document.addEventListener('DOMContentLoaded',()=>{
  for(const view of ['services','bills','wealth','audit']){
    const back=document.createElement('button');back.type='button';back.className='text-button';back.textContent='← 返回对话';
    back.onclick=()=>setView('overview').then(()=>$('#chat-input').focus()).catch(error=>toast(error.message));
    document.getElementById(view+'-view').prepend(back);
  }
});

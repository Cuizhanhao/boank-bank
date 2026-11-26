'use strict';
const TransferImage = {
  validate(account, name, contact, checked) {
    if(!checked)throw Error('请先核对图片、收款人和金额，再勾选确认。');
    if(!contact)throw Error('请选择已登记收款人；未登记的请先添加。');
    const value=account.replace(/\s/g,'');
    if(!/^[0-9*×•]{4,32}$/.test(value)||!/\d{4}$/.test(value))throw Error('请核对收款账号，至少保留可辨认的末4位；不得猜测被遮挡的数字。');
    if(value.slice(-4)!==contact.tail)throw Error('账号末4位与所选联系人不一致，请重新核对。');
    if(name.trim() && name.trim()!==contact.name)throw Error('图片收款人姓名与所选联系人不一致，请重新核对。');
    return true;
  }
};
if(typeof module!=='undefined')module.exports=TransferImage;
if(typeof document!=='undefined')document.addEventListener('DOMContentLoaded',()=>{
  const host=document.querySelector('#transfer-dialog .transfer-dialog-body');
  const section=document.createElement('section');section.className='transfer-image';
  section.innerHTML=`<h3>图片转账</h3><p class="muted">上传转账截图或回执，在本机识别，不发送云端、不保存图片。仅支持 PNG/JPEG，最大4MB、边长4096像素。</p><label class="secondary image-upload">选择图片<input id="transfer-image-file" type="file" accept="image/png,image/jpeg"></label><p id="transfer-image-status" role="status"></p><div id="transfer-image-review" hidden><img id="transfer-image-preview" alt="待核对的转账图片"><p class="transfer-warning">识别可能有误，回执不证明到账，再次转账可能重复付款。银行卡仅核对末4位，不代表真实账户验证。</p><label>收款人姓名（可修改）<input id="image-name" maxlength="20" autocomplete="off" list="image-names"></label><datalist id="image-names"></datalist><label>收款账号（可修改）<input id="image-account" maxlength="40" autocomplete="off" list="image-accounts"></label><datalist id="image-accounts"></datalist><label>转账金额（元，可修改）<input id="image-amount" inputmode="decimal" maxlength="12" autocomplete="off" list="image-amounts"></label><datalist id="image-amounts"></datalist><label>对应已登记收款人<select id="image-contact"><option value="">请手动选择，不自动匹配</option></select></label><p class="muted">未登记收款人：返回对话发送“我要转账”，先添加模拟联系人。遮挡账号不可自动补全。</p><details><summary>查看识别原文与候选信息</summary><pre id="image-raw"></pre></details><label class="image-check"><input id="image-reviewed" type="checkbox">已核对原图、收款账号、联系人和金额，确认不是重复付款</label><button type="button" class="primary" id="image-use">填入转账表单，不转账</button><button type="button" class="text-button" id="image-clear">清除图片</button></div>`;
  host.prepend(section);
  const get=id=>document.getElementById(id);
  TransferImage.open=()=>{
    if(!get('transfer-dialog').open)BankTransfer.open();
    if(!get('transfer-dialog').open)return;
    get('transfer-image-file').focus();
    section.scrollIntoView({block:'start'});
  };
  const shortcut=document.createElement('button');shortcut.type='button';shortcut.className='text-button';
  shortcut.id='image-transfer-open';shortcut.textContent='图片转账';shortcut.onclick=TransferImage.open;
  document.querySelector('#overview-view .section-heading').append(shortcut);
  const chatShortcut=document.createElement('button');chatShortcut.type='button';chatShortcut.innerHTML='<span aria-hidden="true">▧</span><b>图片转账</b>';
  chatShortcut.onclick=TransferImage.open;(document.querySelector('.assistant-quick-services')||document.querySelector('.assistant-starters')).append(chatShortcut);
  let revision=0, controller=null;
  function reset(){
    revision++;controller?.abort();controller=null;
    get('transfer-image-file').value='';get('transfer-image-preview').removeAttribute('src');
    get('transfer-image-review').hidden=true;get('transfer-image-status').textContent='';
    for(const id of ['image-name','image-account','image-amount'])get(id).value='';
    for(const id of ['image-names','image-accounts','image-amounts','image-raw'])get(id).replaceChildren();
    get('image-contact').replaceChildren(new Option('请手动选择，不自动匹配',''));
    get('image-reviewed').checked=false;get('image-use').disabled=false;
  }
  get('transfer-dialog').addEventListener('close',reset);
  get('image-clear').onclick=reset;
  for(const id of ['image-name','image-account','image-amount','image-contact'])get(id).addEventListener('input',()=>{get('image-reviewed').checked=false;});
  get('transfer-image-file').addEventListener('change',async()=>{
    const file=get('transfer-image-file').files[0];reset();if(!file)return;
    const token=revision;
    const status=text=>{if(token===revision)get('transfer-image-status').textContent=text;};
    if(!['image/png','image/jpeg'].includes(file.type)||file.size>4*1024*1024){status('请选择4MB以内的PNG/JPEG图片。');return;}
    status('正在本机识别…');controller=new AbortController();
    const activeController=controller;
    const timer=setTimeout(()=>activeController.abort(),30000);
    try{
      const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(Error('无法读取图片。'));reader.readAsDataURL(file);});
      if(token!==revision)return;
      const response=await fetch('/api/transfer/ocr',{method:'POST',headers:{'Content-Type':'application/json','X-Bank-Client':'sandbox-ui'},body:JSON.stringify({image:data.split(',')[1]}),signal:controller.signal});
      const result=await response.json();if(token!==revision)return;
      if(!response.ok)throw Error(result.error||'识别失败，请手动填写。');
      get('transfer-image-preview').src=data;get('transfer-image-review').hidden=false;
      for(const [key,input,list]of [['names','image-name','image-names'],['accounts','image-account','image-accounts'],['amounts','image-amount','image-amounts']]){
        for(const candidate of result[key]){const option=new Option(candidate.value);get(list).append(option);}
        get(input).value=result[key].length===1?result[key][0].value:'';
      }
      for(const contact of state.contacts)get('image-contact').append(new Option(`${contact.name} · 尾号${contact.tail}`,contact.id));
      get('image-raw').textContent=result.text;
      status('请逐项核对。空白字段表示未识别或存在多个候选，请从候选选择或手动填写。');
    }catch(error){status(error.name==='AbortError'?'识别已取消或超时，请重试。':error.message);}
    finally{clearTimeout(timer);}
  });
  get('image-use').onclick=()=>{
    try{
      const contact=state.contacts.find(c=>c.id===get('image-contact').value);
      TransferImage.validate(get('image-account').value,get('image-name').value,contact,get('image-reviewed').checked);
      BankTransfer.amount(get('image-amount').value);
      get('transfer-contact').value=contact.id;get('transfer-amount').value=get('image-amount').value;
      get('transfer-amount').dispatchEvent(new Event('input',{bubbles:true}));
      get('transfer-image-status').textContent='已填入表单，尚未创建转账。请继续核对下方表单。';
      get('transfer-amount').focus();get('transfer-amount').scrollIntoView({block:'center',behavior:'smooth'});
    }catch(error){get('transfer-image-status').textContent=error.message;}
  };
});

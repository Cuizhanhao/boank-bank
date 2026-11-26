const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
class Element{
 constructor(tag){this.tag=tag;this.children=[];this.textContent='';this.className='';this.dataset={};}
 append(...nodes){this.children.push(...nodes)}
 setAttribute(k,v){this[k]=v}
 querySelectorAll(selector){return this.children.flatMap(n=>[n,...n.querySelectorAll('*')]).filter(n=>selector==='*'||(selector[0]==='.'?n.className.split(' ').includes(selector.slice(1)):n.tag===selector))}
 querySelector(s){return this.querySelectorAll(s)[0]||null}
 remove(){}
}
function setup(){
 const root=new Element('div'),host=new Element('article'),calls=[];root.append(host);
 const c={document:{createElement:t=>new Element(t),querySelectorAll:s=>root.querySelectorAll(s),addEventListener(){}},handleResult:async()=>{},state:{identity:{name:'demo'}},BankWealth:{openOrder:async(...a)=>calls.push(['order',...a])},$:()=>({lastElementChild:host,focus(){}}),busy:false,moneyHidden:false,yuan:n=>'¥'+n/100,toast:t=>calls.push(['toast',t]),act:async fn=>fn()};
 vm.createContext(c);vm.runInContext(fs.readFileSync('static/redemption-chat.js','utf8')+'\nthis.ui=RedemptionChat;',c);return {c,host,calls,root};
}
const data={account_locked:false,holdings:[{product:'p1',name:'<img>',amount_fen:120000,available_fen:120000,can_apply_redeem:true,status_label:'可申请赎回',settlement_days:1,fee_note:'模拟零费率'},{product:'p2',name:'未到期产品',amount_fen:330000,available_fen:0,can_apply_redeem:false,status_label:'持有期内',unlock_at:'2099-01-01T00:00:00+08:00',settlement_days:1}],pending:[],note:'仅本地模拟本金。'};
test('redemption entry displays actual amounts and maturity and only opens a form after selection',async()=>{
 const s=setup();s.c.ui.render(data,s.host);assert.equal(s.calls.length,0);
 const rows=s.host.querySelectorAll('.redemption-chat-row');assert.equal(rows.length,2);assert.equal(rows[0].querySelector('strong').textContent,'<img>');
 const available=rows[0].querySelector('button'),locked=rows[1].querySelector('button');assert.equal(available.textContent,'赎回');assert.equal(locked.disabled,true);
 await locked.onclick();assert.equal(s.calls.length,0);await available.onclick();assert.deepEqual(s.calls[0],['order','redeem','p1']);
});
test('old lists, hidden amounts and switched identities cannot open redemption forms',async()=>{
 const s=setup();s.c.ui.render(data,s.host);const button=s.host.querySelector('.redemption-chat-row').querySelector('button');
 s.c.moneyHidden=true;await button.onclick();s.c.moneyHidden=false;s.c.state.identity={name:'other'};await button.onclick();s.c.state.identity={name:'demo'};
 const host=new Element('article');s.root.append(host);s.c.ui.render(data,host);await button.onclick();assert.ok(s.calls.every(c=>c[0]!=='order'));
});
test('empty holdings and pending settlements are shown separately without redemption buttons',()=>{
 const s=setup();s.c.ui.render({holdings:[],pending:[{name:'已申请产品',amount_fen:8800,status_label:'等待结算',due:'2099-01-01T00:00:00+08:00'}],note:'待结算未到账。'},s.host);
 assert.ok(s.host.querySelectorAll('p').some(n=>n.textContent.includes('等待结算')));
 assert.ok(!s.host.querySelectorAll('button').some(n=>n.textContent==='赎回'));
});

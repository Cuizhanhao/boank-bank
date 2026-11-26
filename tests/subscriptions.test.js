const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
function setup(){
  class Element{
    constructor(tag){this.tag=tag;this.children=[];this.events={};}
    append(...nodes){this.children.push(...nodes);}
    setAttribute(key,value){this[key]=value;}
    addEventListener(key,fn){this.events[key]=fn;}
  }
  const card=new Element('div'), calls=[];
  const context={document:{createElement:tag=>new Element(tag)},yuan:n=>'¥'+n/100,busy:false,chat:(...args)=>calls.push(args)};
  vm.createContext(context);
  vm.runInContext(source.slice(0,source.indexOf('const $ =')),context);
  return {card,calls,context,render:items=>context.renderSubscriptionChoices({querySelector:()=>card},items)};
}
test('actual subscription choices preserve target and require a new proposal',()=>{
  const s=setup();s.render([{name:'云盘会员',amount:3000,next_due:'2026-10-14',status:'active'},{name:'视频会员',amount:2500,next_due:'2026-10-14',status:'active'}]);
  const rows=s.card.children[0].children.filter(x=>x.className==='subscription-choice');
  assert.equal(rows.length,2);
  rows[1].children[1].events.click();
  assert.equal(s.calls[0][0],'规则：取消视频会员订阅');
  assert.equal(s.calls[0][1].preserveDraft,true);
  s.context.busy=true;rows[0].children[1].events.click();assert.equal(s.calls.length,1);
});
test('cancelled subscriptions disabled and empty list explained',()=>{
  const s=setup();s.render([{name:'云盘会员',status:'cancelled'}]);
  const panel=s.card.children[0];
  assert.equal(panel.children[2].children[1].disabled,true);
  assert.equal(panel.children.at(-1).textContent,'暂无可取消的订阅。');
  const empty=setup();empty.render([]);assert.equal(empty.card.children[0].children.at(-1).textContent,'暂无可取消的订阅。');
});
test('query result retains subscription selection after demo entry removal',()=>{
  assert.ok(source.includes("plan.kind==='subscription_list' && plan.status==='executed'"));
});

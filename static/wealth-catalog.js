'use strict';
// Display-only synthetic NAV fixtures. Never used for settlement or suitability.
const WealthCatalog={
  selected:'全部',
  groups:['全部','固收+','稳健理财','基金','高端理财','银行存款'],
  fixtures:{p1:['稳健理财',1.052],p2:['稳健理财',1.085],p3:['固收+',1.128],p4:['基金',1.189],p5:['基金',1.078],p6:['基金',0.945],p7:['基金',1.112]},
  performance(id){if(typeof state!=='undefined'&&Array.isArray(state?.products))return state.products.find(p=>p.id===id)?.performance||null;const fixture=this.fixtures[id];if(!fixture)return null;const start='2023-01-01',end='2026-09-30',days=(Date.parse(end)-Date.parse(start))/86400000;return {group:fixture[0],start,end,nav:fixture[1],rate:(Math.pow(fixture[1],365/days)-1)*100};},
  render(){
    if(!state)return;let root=$('#wealth-catalog');if(!root){root=document.createElement('section');root.id='wealth-catalog';$('#wealth-guide-toolbar').before(root);}root.replaceChildren();
    const tabs=document.createElement('div');tabs.className='wealth-category-tabs';tabs.setAttribute('aria-label','理财产品分类');
    for(const group of this.groups){const button=document.createElement('button');button.type='button';button.textContent=group;button.setAttribute('aria-pressed',String(this.selected===group));button.onclick=()=>{this.selected=group;this.render();};tabs.append(button);}root.append(tabs);
    const info=document.createElement('p');info.className='wealth-category-note';info.textContent=({'固收+':'以固定收益资产为主，少量配置股票等资产；“固定收益”不等于收益固定或保本。','稳健理财':'相对较低风险取向，仍可能亏损；不属于银行存款。','基金':'债券、指数、黄金主题及长期配置等模拟产品，风险和期限各不相同。','高端理财':'高端是服务分类，不代表高收益或低风险；部分产品还需额外的投资者资格审核。','银行存款':'存款与非保本理财分开展示，利率使用年利率口径，不使用成立以来年化收益率。'})[this.selected]||'先看风险、期限和起购金额，再看收益指标。红色数值仅为虚构样例，不用于收益预测或推荐排序。';root.append(info);
    document.querySelectorAll('#products .product').forEach((card,i)=>{
      const product=state.products[i],data=this.performance(product.id);card.classList.toggle('hidden',this.selected!=='全部'&&data?.group!==this.selected);
      card.querySelector('.catalog-metrics')?.remove();if(!data)return;
      const metrics=document.createElement('section');metrics.className='catalog-metrics';const rate=document.createElement('strong');rate.className=data.rate<0?'catalog-rate is-negative':'catalog-rate';rate.textContent=(data.rate>=0?'+':'')+data.rate.toFixed(2)+'%';
      const label=document.createElement('span');label.className='catalog-rate-label';label.textContent='成立以来年化收益率 · 虚构演示';metrics.append(rate,label);
      const tags=document.createElement('div');tags.className='catalog-tags';const add=(text,tone)=>{const tag=document.createElement('span');tag.className='catalog-tag '+tone;tag.textContent=text;tags.append(tag);};
      add(data.group,'blue');add('R'+product.risk+' · '+(product.risk===1?'低风险':product.risk===2?'中低风险':product.risk===3?'中风险':'中高风险'),product.risk<=2?'green':'orange');
      if(data.rate<0)add('样例亏损','red');else if(data.rate<=3)add('较低收益样例','blue');
      add(product.holding_days?product.holding_days+'天最低持有':'无最低持有期','purple');add('不保本','orange');metrics.append(tags);
      const details=document.createElement('details');const summary=document.createElement('summary');summary.textContent='数据口径与风险说明';const note=document.createElement('p');note.textContent=`虚构成立日 ${data.start}，统计截至 ${data.end}。演示起始净值1.0000、期末复权净值${data.nav.toFixed(4)}，按（期末/期初）^(365/实际天数)−1折算。不是真实净值或历史业绩，不参与模拟结算，不代表未来收益。“较低收益样例”仅指本页演示年化值在0—3%之间，不代表低风险。`+(product.id==='p3'?' 本产品展示策略为固定收益资产80%、股票等权益资产20%的虚构配置，债券和权益均存在亏损风险。':'');details.append(summary,note);metrics.append(details);
      card.querySelector('.product-top').after(metrics);
    });
    let special=$('#wealth-special-category');if(!special){special=document.createElement('section');special.id='wealth-special-category';$('#products').after(special);}special.replaceChildren();special.classList.toggle('hidden',!['高端理财','银行存款'].includes(this.selected));
    if(this.selected==='高端理财'){
      const h=document.createElement('h3');h.textContent='高端理财 · 待接入';const p=document.createElement('p');p.textContent='暂无已接入产品、可靠业绩或资格核验服务。不凭余额自动认定合格投资者，暂不提供申购。';special.append(h,p);
    }else if(this.selected==='银行存款'){
      const h=document.createElement('h3');h.textContent='一年期定期存款 · 展示样例';const rate=document.createElement('strong');rate.className='catalog-rate';rate.textContent='1.50%';const label=document.createElement('p');label.textContent='年利率 · 人工设定的虚构示例，非任何银行挂牌利率';const note=document.createElement('p');note.textContent='期限一年；提前支取及计息规则尚未接入，不能据此计算实际利息。未接入银行存款账户，暂不提供存入或支取。';special.append(h,rate,label,note);
    }
  }
};
if(typeof document!=='undefined')document.addEventListener('bank-state',()=>WealthCatalog.render());
if(typeof module!=='undefined')module.exports=WealthCatalog;

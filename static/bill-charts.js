'use strict';
// Self-contained SVG images; amounts come exclusively from completed bill queries.
const BillCharts={
  titles:{category:'消费构成',trend:'消费趋势',cashflow:'收入与消费',comparison:'期间消费对比',anomaly:'待核对消费'},
  colors:['#303a46','#6489a7','#8a9caa','#b2bdc5','#d3d9de','#e6e9ec'],
  escape(value){return String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));},
  money(fen){return '¥'+(fen/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});},
  valid(d){return d?.version===1&&d.unit==='fen'&&Number.isSafeInteger(d.expense)&&d.expense>=0&&Number.isSafeInteger(d.income)&&d.income>=0&&Object.values(d.categories||{}).every(v=>Number.isSafeInteger(v)&&v>=0)&&Object.values(d.categories||{}).reduce((s,v)=>s+v,0)===d.expense&&Number.isSafeInteger(d.anomaly?.amount)&&d.anomaly.amount>=0&&d.anomaly.amount<=d.expense&&Array.isArray(d.trend)&&d.trend.every(p=>typeof p.label==='string'&&Number.isSafeInteger(p.amount)&&p.amount>=0);},
  text(x,y,value,size=17,color='#64707d',anchor='start'){return `<text x="${x}" y="${y}" font-size="${size}" fill="${color}" text-anchor="${anchor}">${this.escape(value)}</text>`;},
  categoryRows(d){const rows=Object.entries(d.categories).filter(([,v])=>v>0).sort((a,b)=>b[1]-a[1]);return rows.length>6?[...rows.slice(0,5),['其他',rows.slice(5).reduce((s,r)=>s+r[1],0)]]:rows;},
  bars(rows){
    const max=Math.max(1,...rows.map(r=>r[1]));let s='';
    rows.forEach(([label,amount,color],i)=>{const y=32+i*82;s+=this.text(24,y,label,17)+this.text(536,y,this.money(amount),18,'#303a46','end');s+=`<rect x="24" y="${y+14}" width="512" height="16" rx="8" fill="#f0f2f4"/><rect x="24" y="${y+14}" width="${512*amount/max}" height="16" rx="8" fill="${color||'#6489a7'}"/>`;});return s;
  },
  picture(d,kind){
    let s='',height=300,rows=[];
    if(kind==='category'){
      rows=this.categoryRows(d);let offset=0;
      if(!rows.length)s=this.text(280,140,'所选期间没有已记录消费',20,'#64707d','middle');
      else{
        s+='<circle cx="126" cy="144" r="82" fill="none" stroke="#f0f2f4" stroke-width="27"/>';
        rows.forEach(([name,amount],i)=>{const pct=amount/d.expense*100;s+=`<circle cx="126" cy="144" r="82" pathLength="100" fill="none" stroke="${this.colors[i]}" stroke-width="27" stroke-dasharray="${pct} ${100-pct}" stroke-dashoffset="${-offset}" transform="rotate(-90 126 144)"/>`;offset+=pct;const y=43+i*40;s+=`<circle cx="248" cy="${y-6}" r="5" fill="${this.colors[i]}"/>`+this.text(263,y,String(name).slice(0,10))+this.text(538,y,this.money(amount),17,'#303a46','end')+this.text(263,y+18,pct.toFixed(1)+'%',12);});
        s+=this.text(126,137,'消费合计',16,'#64707d','middle')+this.text(126,165,this.money(d.expense),20,'#303a46','middle');
      }
    }else if(kind==='trend'){
      const points=d.trend;
      if(!points.length)s=this.text(280,140,'所选期间没有趋势数据',20,'#64707d','middle');
      else{
        const max=Math.max(1,...points.map(p=>p.amount)),x=i=>58+(points.length===1?230:i*460/(points.length-1)),y=v=>225-v/max*170;
        for(let i=0;i<4;i++){const py=225-i*170/3;s+=`<line x1="58" y1="${py}" x2="530" y2="${py}" stroke="#edf0f2"/>`+this.text(48,py+5,(max*i/3/100).toLocaleString('zh-CN',{maximumFractionDigits:0}),12,'#7d8790','end');}
        const coordinates=points.map((p,i)=>`${x(i)},${y(p.amount)}`).join(' ');
        if(points.length>1)s+=`<polygon points="${x(0)},225 ${coordinates} ${x(points.length-1)},225" fill="#6489a7" fill-opacity=".08"/><polyline points="${coordinates}" fill="none" stroke="#6489a7" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>`;
        points.forEach((p,i)=>{s+=`<circle cx="${x(i)}" cy="${y(p.amount)}" r="4" fill="#6489a7"><title>${this.escape(p.label+' '+this.money(p.amount))}</title></circle>`;if(i===0||i===points.length-1||i%Math.max(1,Math.ceil(points.length/4))===0)s+=this.text(x(i),256,p.label.slice(5)||p.label,12,'#64707d','middle');});
        s+=this.text(25,24,'元 · 按'+d.granularity+'汇总',13);
      }
    }else if(kind==='cashflow'){
      height=230;rows=[['已记录收入',d.income,'#538372'],['已记录消费',d.expense,'#303a46']];s=this.bars(rows);
      s+=this.text(24,219,'已记录收支差额 '+this.money(d.income-d.expense),17);
    }else if(kind==='comparison'){
      height=230;const c=d.comparison;
      if(!c?.has_records)s=this.text(280,115,'缺少前期记录，暂不绘制对比',20,'#64707d','middle');
      else{rows=[['本期 '+d.start+' — '+d.end,d.expense,'#303a46'],['前期 '+c.start+' — '+c.end,c.expense,'#9aabb8']];s=this.bars(rows);s+=this.text(24,219,'已记录消费差额 '+this.money(d.expense-c.expense),17);}
    }else{
      height=230;rows=[['单笔 ≥ ¥3,000 的消费',d.anomaly.amount,'#b77932'],['其他已记录消费',Math.max(0,d.expense-d.anomaly.amount),'#a5b2bd']];s=this.bars(rows);s+=this.text(24,219,d.anomaly.count+' 笔规则提示 · 不代表欺诈或浪费',16);
    }
    const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="${height*2}" viewBox="0 0 560 ${height}"><rect width="560" height="${height}" fill="white"/><g font-family="system-ui,Microsoft YaHei,sans-serif">${s}</g></svg>`;
    return {svg,rows};
  },
  render(d,host){
    if(!host||!this.valid(d)||moneyHidden)return;
    if(host.querySelector('.bill-chart-card'))return;
    const identity=JSON.stringify(state?.identity||{}),section=document.createElement('section');section.className='bill-chart-card';section.setAttribute('aria-label','账单可视化');
    const head=document.createElement('div');head.className='bill-chart-head';const title=document.createElement('strong'),select=document.createElement('select');select.setAttribute('aria-label','切换账单图表');
    for(const [value,label]of Object.entries(this.titles)){if(!d.cashflow_available&&value==='cashflow')continue;const o=document.createElement('option');o.value=value;o.textContent=label;select.append(o);}select.value=this.titles[d.kind]&&!(d.kind==='cashflow'&&!d.cashflow_available)?d.kind:'category';head.append(title,select);
    const period=document.createElement('p');period.className='bill-chart-period';period.textContent=`${d.start} — ${d.end}`+(d.category_filter?.length?' · '+d.category_filter.join('、'):'');
    const image=document.createElement('img');image.className='bill-chart-image';image.decoding='async';
    const note=document.createElement('p');note.className='bill-chart-note';
    const details=document.createElement('details'),summary=document.createElement('summary');summary.textContent='查看图表数据';details.append(summary);const table=document.createElement('table');details.append(table);
    const save=document.createElement('button');save.type='button';save.className='text-button';save.textContent='保存图片';
    let currentSvg='';
    const draw=()=>{
      if(moneyHidden||identity!==JSON.stringify(state?.identity||{})){section.remove();return;}
      const kind=select.value,p=this.picture(d,kind);currentSvg=p.svg;title.textContent=this.titles[kind];image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(p.svg);image.alt=title.textContent+'，'+d.start+'至'+d.end+'。具体金额见下方图表数据。';
      note.textContent=kind==='comparison'?(d.comparison?.note||'当前没有可比较的前期记录。'):kind==='trend'?'仅连接有消费记录的时段，空缺不补零；按'+d.granularity+'汇总，首尾仅含所选日期，周标签为周一。':d.note;
      table.replaceChildren();const caption=document.createElement('caption');caption.textContent=title.textContent+'数据（元）';table.append(caption);
      const rows=kind==='category'?this.categoryRows(d):kind==='trend'?d.trend.map(p=>[p.label,p.amount]):p.rows;
      for(const [label,amount]of rows){const tr=document.createElement('tr'),th=document.createElement('th'),td=document.createElement('td');th.scope='row';th.textContent=label;td.textContent=this.money(amount);tr.append(th,td);table.append(tr);}
    };
    select.onchange=draw;
    save.onclick=()=>{
      if(moneyHidden||identity!==JSON.stringify(state?.identity||{}))return toast('请重新查询后保存图表。');
      // The standalone SVG is a local image and includes no account identifiers.
      const safeText=this.escape;
      const svg=currentSvg.replace(/<rect width="560" height="(\d+)" fill="white"\/>/,(_,h)=>`<rect y="-52" width="560" height="${Number(h)+52}" fill="white"/>`).replace(/height="\d+" viewBox="0 0 560 (\d+)"/,(_,h)=>`height="${Number(h)*2+104}" viewBox="0 -52 560 ${Number(h)+52}"`).replace('<g font-family=',`<text x="24" y="-28" font-family="sans-serif" font-size="17">${safeText(title.textContent+' · '+period.textContent)}</text><text x="24" y="-9" font-family="sans-serif" font-size="10">仅本地已记录数据 · 无记录不等于实际为零</text><g font-family=`);
      const url=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download='泊岸客-'+title.textContent+'-'+d.start+'.svg';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    };
    section.append(head,period,image,note,details,save);
    const bill=host.querySelector('.bills-chat-card');
    if(bill){const fold=document.createElement('details');fold.className='bill-chart-source';const heading=document.createElement('summary');heading.textContent='查看流水与账单操作';fold.append(heading);host.insertBefore(fold,bill);fold.append(bill);host.insertBefore(section,fold);}
    else{const before=host.querySelector('.reply-tools,.answer-related');if(before)host.insertBefore(section,before);else host.append(section);}
    draw();
    requestAnimationFrame(()=>section.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'}));
  }
};
const handleBeforeBillCharts=handleResult;
handleResult=async function(result){await handleBeforeBillCharts(result);BillCharts.render(result.bill_visualization,$('#messages').lastElementChild);if(typeof followConversation==='function')followConversation();};
let chartIdentity=null;
document.addEventListener('bank-state',()=>{const identity=JSON.stringify(state?.identity||{});if(moneyHidden||(chartIdentity!==null&&chartIdentity!==identity))document.querySelectorAll('.bill-chart-card').forEach(n=>n.remove());chartIdentity=identity;});
document.addEventListener('click',event=>{if(moneyHidden&&event.target.closest?.('#privacy-toggle'))document.querySelectorAll('.bill-chart-card').forEach(n=>n.remove());});
if(typeof module!=='undefined')module.exports=BillCharts;

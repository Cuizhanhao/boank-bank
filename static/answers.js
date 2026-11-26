'use strict';
// Presentation only: retain every source character; never interpret HTML or infer success.
const BankAnswers = {
  presentation(result) {
    const status=result?.plan?.status;
    if(status==='pending')return {label:'待你确认',tone:'pending'};
    if(status==='executed')return {label:'模拟业务结果',tone:'complete'};
    if(status==='cancelled')return {label:'已取消',tone:'neutral'};
    const labels={wealth_advice:'闲钱安排',goal_plan:'理财规划',balance:'账户查询',bills:'账单分析',assessment_status:'风险测评',holdings_query:'持仓查询',products:'产品参考',health_check:'资金检查'};
    labels.banking_advice='办理建议';
    if(result?.knowledge_answer?.verified)return {label:'有据可查',tone:'neutral'};
    const label=result?.bill_display==='records'?'账单明细':labels[result?.query_topic]||(result?.report?'账单分析':null);
    if(label)return {label,tone:'neutral'};
    return result?.response_style==='model-concise'?{label:result.dialogue==='clarify'?'补充信息':'AI 分析',tone:'neutral'}:null;
  },
  escape(text) {return String(text).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));},
  sources(result) {
    const knowledge=result?.knowledge_answer;
    if(!knowledge?.verified||!Array.isArray(knowledge.sources)||!knowledge.sources.length)return '';
    const items=knowledge.sources.slice(0,3).map(s=>`<div class="knowledge-source"><strong>[${this.escape(s.citation)}] ${this.escape(s.title)} · ${this.escape(s.section)}</strong><small>${s.scope==='simulator'?'本地模拟规则':'通用办理提示'} · 核对日期 ${this.escape(s.reviewed_at)} · 版本 ${this.escape(s.version)}</small><p>${this.escape(s.text)}</p></div>`).join('');
    return `<details class="knowledge-sources"><summary>参考资料 · ${Math.min(knowledge.sources.length,3)} 条</summary>${items}<small>资料解释不代表已办理业务，个人状态以业务查询为准。</small></details>`;
  },
  inline(text) {
    const pattern=/(?:[¥￥]\s*[\d,]+(?:\.\d{1,2})?|\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?|(?:SIM|JOB|BDAY|HELP|WF)-[A-Za-z0-9-]+)/g;
    let out='',start=0;
    for(const match of String(text).matchAll(pattern)){
      out+=this.escape(text.slice(start,match.index));
      out+=`<span class="${/^[¥￥]/.test(match[0])?'answer-amount':'answer-reference'}">${this.escape(match[0])}</span>`;
      start=match.index+match[0].length;
    }
    return (out+this.escape(String(text).slice(start))).replace(/\*\*([^*\n]+)\*\*/g,'<strong>$1</strong>');
  },
  items(text) {
    // Preserve explicit items, quoted examples and nested parenthetical disclaimers.
    // This is display segmentation, not model reasoning or a rewrite of bank facts.
    const result=[],pairs={'（':'）','(':')','【':'】','[':']','“':'”','「':'」','『':'』'};
    let buffer='',stack=[],explicit=false;
    const flush=()=>{if(buffer.trim())result.push(buffer);buffer='';explicit=false;};
    const source=String(text ?? '').replace(/\r\n/g,'\n');
    for(let i=0;i<source.length;i++){
      const c=source[i];
      if(!buffer)explicit=/^\s*(?:\d+[.、）)]\s*|[-*•]\s+)/.test(source.slice(i));
      if(c==='\n'&&!stack.length){flush();continue;}
      buffer+=c;
      if(stack.at(-1)===c)stack.pop();
      else if(pairs[c])stack.push(pairs[c]);
      else if(c==='"')stack.push('"');
      if(stack.length || explicit)continue;
      const rest=source.slice(i+1);
      const boundary=/[。！？；]/.test(c) || /[，,]/.test(c)&&/^\s*(?:账面余额|今日已转出|今日转出|可用余额|\d+\s*笔(?:非期初流水|大额消费提示))/.test(rest);
      if(boundary&&!/^[）)】\]”」』]/.test(rest))flush();
    }
    flush();
    // A continuation such as "否则" belongs to its condition, not a new instruction.
    return result.reduce((items,item)=>{
      if(items.length && /^\s*(?:否则|但不|但未|但需|且需)/.test(item))items[items.length-1]+=item;
      else items.push(item);
      return items;
    },[]);
  },
  modelRender(text) {
    const lines=String(text??'').replace(/\r\n/g,'\n').split('\n').map(line=>line.trim()).filter(Boolean);
    let html='',pending=[],kind=null,lead=true;
    const flush=()=>{if(!pending.length)return;html+=`<${kind} class="answer-list model-answer-list">${pending.join('')}</${kind}>`;pending=[];kind=null;};
    for(const line of lines){
      const numbered=line.match(/^(\d{1,2})[.、）)](?!\d)\s*(.+)$/),bullet=line.match(/^[-*•]\s+(.+)$/);
      if(numbered||bullet){const type=numbered?'ol':'ul';if(kind&&kind!==type)flush();kind=type;pending.push(`<li${numbered?` value="${Number(numbered[1])}"`:''}><p class="answer-paragraph">${this.inline(numbered?numbered[2]:bullet[1])}</p></li>`);lead=false;continue;}
      flush();
      if(/^#{1,3}\s+/.test(line)){html+=`<p class="answer-section">${this.inline(line.replace(/^#{1,3}\s+/,''))}</p>`;continue;}
      const caution=/^(?:提示|注意|温馨提示|风险提示)[：:]/.test(line);
      html+=`<p class="answer-paragraph${caution?' answer-caution':lead?' answer-lead':''}">${this.inline(line)}</p>`;lead=false;
    }
    flush();return html;
  },
  render(text, {listed=true,model=false}={}) {
    if(model&&listed)return this.modelRender(text);
    if(!listed)return String(text ?? '').split('\n').map(line=>`<p class="answer-paragraph">${this.inline(line) || '<br>'}</p>`).join('');
    const items=this.items(text).reduce((all,line)=>{
      // Keep a semicolon's explanation with its preceding clause.
      if(all.length&&/；\s*$/.test(all.at(-1)))all[all.length-1]+=line;
      else all.push(line);
      return all;
    },[]);
    if(!items.length)return '';
    let html='',list=[];
    const flush=()=>{if(list.length){html+=`<ul class="answer-list">${list.map(line=>`<li><p class="answer-paragraph">${this.inline(line)}</p></li>`).join('')}</ul>`;list=[];}};
    const explicit=items.some(line=>/^\s*(?:\d+[.、）)]\s*|[-*•]\s+)/.test(line));
    items.forEach((line,index)=>{
      if(/^\s*#{1,3}\s+/.test(line)){flush();html+=`<p class="answer-section">${this.inline(line.replace(/^\s*#{1,3}\s+/,''))}</p>`;}
      else if(/^\s*(?:（仅|\(仅|风险提示[：:]|注意[：:]|温馨提示[：:])/.test(line)){flush();html+=`<p class="answer-paragraph answer-caution">${this.inline(line)}</p>`;}
      else if(index===0&&!explicit){html+=`<p class="answer-paragraph answer-lead">${this.inline(line)}</p>`;}
      else list.push(line.replace(/^\s*[-*•]\s+/,''));
    });flush();return html;
  },
  heading(result) {
    if(result?.plan?.status==='pending')return '请核对待办详情';
    if(result?.plan?.status==='executed')return result.plan.outcome_label || '业务回执';
    if(result?.report)return result.bill_display==='records'?'账单明细':'账单分析结果';
    return '泊岸客为你整理';
  }
};
if(typeof module!=='undefined')module.exports=BankAnswers;

'use strict';
const BankRelated={
  suggestions(text,result={}){
    const topic=result?.query_topic||'',kind=result?.plan?.kind||'';
    const tables={
      transfer:['查看最近转账记录','查看办理进度','查询银行卡限额'],
      balance:['查询本月消费','根据我的收支分析','查看我的持仓'],
      bills:['根据我的收支分析','查询余额','查看最近转账记录'],
      wealth:['查看风险测评结果','查看理财产品','查看我的持仓'],
      assessment:['查看理财产品','查看我的持仓','根据我的收支分析'],
      cards:['查询银行卡限额','查询余额','查看办理进度'],
      subscriptions:['查询订阅','查询本月消费','查询余额'],
      progress:['查看办理进度','查看最近转账记录','查询余额'],
      advice:['你能直接办理哪些银行业务？','我想继续说明刚才的银行业务需求'],
      general:['查询余额','查询本月消费','查看办理进度']
    };
    let key;
    if(topic==='banking_advice')key='advice';
    else if(['transfer','schedule_transfer'].includes(kind)||['transaction_status','recipients_query'].includes(topic))key='transfer';
    else if(topic==='balance')key='balance';
    else if(topic==='bills'||result?.report)key='bills';
    else if(topic==='assessment_status')key='assessment';
    else if(['products','holdings_query','goal_plan','health_check'].includes(topic)||['invest','redeem'].includes(kind))key='wealth';
    else if(topic==='cards')key='cards';
    else if(['task_status','recovery'].includes(topic))key='progress';
    else if(/订阅|代扣/.test(text))key='subscriptions';
    else if(/转账|收款人/.test(text))key='transfer';
    else if(/风险测评|风险评估/.test(text))key='assessment';
    else if(/理财|申购|赎回|持仓|基金|黄金|备用金/.test(text))key='wealth';
    else if(/消费|账单|流水|支出/.test(text))key='bills';
    else if(/余额/.test(text))key='balance';
    else if(/银行卡|支付密码|开户行|卡号|限额/.test(text))key='cards';
    else key='general';
    return tables[key];
  },
  render(host,text,result){
    if(result?.hide_related_questions)return;
    if(result?.savings_followup||result?.savings_subscriptions||result?.spending_reminder_list)return;
    if(!host?.isConnected||host.querySelector('.answer-related'))return;
    if(host.querySelector('.recipient-picker,.transfer-amount-card,.statement-options,.goal-conversation,.wealth-conversation'))return;
    if(result?.plan?.status==='pending'||result?.dialogue==='clarify'||result?.clear_plan===true&&!result?.query_topic)return;
    const section=document.createElement('section');section.className='answer-related';section.setAttribute('aria-label','您可能还想了解');
    const title=document.createElement('h3');title.textContent='您可能还想了解';section.append(title);
    for(const prompt of this.suggestions(text,result)){
      const button=document.createElement('button');button.type='button';button.className='answer-action-link';button.textContent=prompt;
      button.onclick=()=>{if(!busy)chat(prompt,{preserveDraft:true});};section.append(button);
    }
    host.append(section);
  }
};
if(typeof module!=='undefined')module.exports=BankRelated;

const test=require('node:test');
const assert=require('node:assert/strict');
const answers=require('../static/answers.js');
test('parenthetical disclaimer is one complete item, never dangling punctuation',()=>{
  const text='请先选择收款人。（仅对话说明，未执行新业务；交易状态请以操作卡片为准。）';
  assert.deepEqual(answers.items(text),['请先选择收款人。','（仅对话说明，未执行新业务；交易状态请以操作卡片为准。）']);
});
test('nested brackets and quoted examples retain sentence punctuation',()=>{
  const text='例如“先查余额；再转账。”请核对（说明【仅模拟；不扣款】）。下一步确认。';
  assert.equal(answers.items(text).length,2);assert.equal(answers.items(text).join(''),text);
});
test('numbered items keep explanations with their step',()=>{
  assert.deepEqual(answers.items('1. 选择收款人。核对姓名与尾号。\n2. 输入金额。不要输入验证码。'),['1. 选择收款人。核对姓名与尾号。','2. 输入金额。不要输入验证码。']);
});
test('conditional continuation remains attached and decimals remain unchanged',()=>{
  const text='若核对无误，请继续；否则请修改。金额为1000.01元。';
  assert.deepEqual(answers.items(text),['若核对无误，请继续；否则请修改。','金额为1000.01元。']);
});
test('newline inside disclaimer cannot produce isolated closing bracket',()=>{
  assert.deepEqual(answers.items('（仅说明；\n未执行。）\n请核对。'),['（仅说明；\n未执行。）','请核对。']);
});
test('renders untrusted text as text, never HTML or links',()=>{
  const result=answers.render('<img src=x onerror=alert(1)> & "test"\n[点这里](javascript:alert(1))');
  assert.ok(!result.includes('<img'));assert.ok(!result.includes('<a'));assert.ok(result.includes('&lt;img'));assert.ok(result.includes('&amp;'));assert.ok(result.includes('&quot;'));
});
test('formats money, references and line breaks without changing original facts',()=>{
  const input='尚未消费 ¥1,000.00\n2026-10-20 09:00 SIM-12345';
  const out=answers.render(input);assert.ok(out.includes('尚未消费'));assert.ok(out.includes('class="answer-amount">¥1,000.00</span>'));assert.ok(out.includes('class="answer-reference">SIM-12345</span>'));assert.equal((out.match(/answer-paragraph/g)||[]).length,2);
});
test('status headings only come from structured state, not success words in messages',()=>{
  assert.equal(answers.heading({message:'不要宣称成功'}),'泊岸客为你整理');
  assert.equal(answers.heading({plan:{status:'pending'}}),'请核对待办详情');
  assert.equal(answers.heading({plan:{status:'executed',outcome_label:'预算已预留，尚未消费'}}),'预算已预留，尚未消费');
  assert.equal(answers.heading({report:{}}),'账单分析结果');
});
test('escapes highlighted text and preserves negation, zero and negative amounts',()=>{
  const out=answers.render('余额不足，未执行。¥0.00 -¥100.00 <script>');
  assert.ok(out.includes('余额不足，未执行。'));assert.ok(out.includes('¥0.00'));assert.ok(out.includes('-<span'));assert.ok(!out.includes('<script>'));
});
test('answers lead with a conclusion and keep semicolon explanations together',()=>{
  const out=answers.render('操作已规划，尚未执行。请核对详情；确认后执行。');
  assert.ok(out.startsWith('<p class="answer-paragraph answer-lead">'));assert.equal((out.match(/<li>/g)||[]).length,1);
  assert.ok(out.includes('操作已规划，尚未执行。'));
});
test('safe emphasis and section titles render without exposing HTML',()=>{
 const out=answers.render('## 分析结果\n**消费** ¥100.00\n注意：仅为模拟。');
 assert.ok(out.includes('answer-section'));assert.ok(out.includes('<strong>消费</strong>'));assert.ok(out.includes('answer-caution'));
 assert.ok(!answers.render('**<img src=x onerror=alert(1)>**').includes('<img'));
});
test('parallel account facts get separate items without splitting currency commas or decimals',()=>{
  const text='模拟账户可用余额 ¥1,000,000.00，账面余额 ¥1,000,000.00，今日已转出 ¥0.00。数据来自本地账本。';
  const items=answers.items(text);assert.equal(items.length,4);assert.equal(items.join(''),text);assert.ok(items[0].includes('1,000,000.00'));
});
test('bill totals and counts are separated and all source facts are preserved',()=>{
  const text='2026-10-01 至 2026-10-31：消费 ¥4,187.10，13 笔非期初流水，1 笔大额消费提示。未确认数据完整性。';
  assert.equal(answers.items(text).length,4);assert.equal(answers.items(text).join(''),text);
});
test('user and system messages can retain plain paragraphs',()=>{
  const out=answers.render('余额不足，未执行。请重试。',{listed:false});assert.ok(!out.includes('<li>'));assert.ok(out.includes('余额不足，未执行。请重试。'));
});
test('blank lines produce no empty bullets and numbered source text is not removed',()=>{
  assert.equal(answers.render('\n \n'),'');
  const out=answers.render('1. 查询余额\n\n2. 核对金额');assert.equal((out.match(/<li>/g)||[]).length,2);assert.ok(out.includes('1. 查询余额'));assert.ok(out.includes('2. 核对金额'));
});
test('subscription summaries keep each subscription separate from reminders',()=>{
  const text='已确认查询模拟代扣协议：\n云盘会员：¥30.00，已取消，下次 2026-10-13\n视频会员：¥25.00，有效，下次 2026-10-13\n未来3天续费提醒：视频会员（仅页面提醒，不发送外部通知）。';
  const items=answers.items(text);assert.equal(items.length,4);assert.ok(items[1].includes('已取消'));assert.ok(items[2].includes('有效'));assert.equal(items.join('\n'),text);
});

test('reply context labels never infer execution from model prose',()=>{
 assert.equal(answers.presentation({message:'转账成功'}),null);
 assert.deepEqual(answers.presentation({query_topic:'wealth_advice'}),{label:'闲钱安排',tone:'neutral'});
 assert.deepEqual(answers.presentation({plan:{status:'pending'},message:'已执行'}),{label:'待你确认',tone:'pending'});
 assert.deepEqual(answers.presentation({plan:{status:'cancelled'}}),{label:'已取消',tone:'neutral'});
 assert.deepEqual(answers.presentation({plan:{status:'executed'}}),{label:'模拟业务结果',tone:'complete'});
});

test('concise model layout keeps each numbered suggestion together without double bullets',()=>{
 const text='先核对购物和订阅，不机械削减必要支出。\n1. **购物** ¥3,814.10。先区分必要采购与可延后消费。\n2. **订阅** ¥55.00。核对使用频率，不自动取消。\n提示：仅按分类汇总，不能判断每笔性质。';
 const out=answers.render(text,{model:true});
 assert.match(out,/<ol class="answer-list model-answer-list">/);
 assert.equal((out.match(/<li /g)||[]).length,2);
 assert.ok(out.includes('先区分必要采购与可延后消费。'));
 assert.match(out,/answer-caution/);assert.ok(out.includes('<strong>购物</strong>'));
 assert.ok(out.includes('¥3,814.10'));assert.ok(!out.includes('>1. '));
});

test('concise model renderer escapes untrusted HTML and never truncates cautions or amounts',()=>{
 const text='不能保证收益。\n1. <img src=x> -¥100.00。\n提示：'+ '风险说明'.repeat(120);
 const out=answers.render(text,{model:true});
 assert.ok(!out.includes('<img'));assert.ok(out.includes('&lt;img'));
 assert.ok(out.includes('-<span'));assert.ok(out.includes('风险说明'.repeat(120)));
 assert.equal((answers.render('本期 ¥100.50',{model:true}).match(/<li/g)||[]).length,0);
});

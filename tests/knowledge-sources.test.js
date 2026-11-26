const test=require('node:test');
const assert=require('node:assert/strict');
const answers=require('../static/answers.js');
test('knowledge sources are collapsed, scoped and escaped',()=>{
  const data={knowledge_answer:{verified:true,sources:[{citation:'K1',title:'<script>',section:'到账规则',text:'未到账 <img src=x>',scope:'simulator',reviewed_at:'2026-11-02',version:'1'}]}};
  const html=answers.sources(data);
  assert.ok(html.includes('<details'));assert.ok(!html.includes(' open'));
  assert.ok(html.includes('本地模拟规则'));assert.ok(html.includes('2026-11-02'));
  assert.ok(!html.includes('<script>'));assert.ok(!html.includes('<img'));
  assert.equal(answers.presentation(data).label,'有据可查');
  assert.equal(answers.sources({knowledge_answer:{verified:false,sources:data.knowledge_answer.sources}}),'');
});

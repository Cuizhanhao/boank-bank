const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
test('demo catalog removed while conversation and business records remain',()=>{
 const html=fs.readFileSync('static/index.html','utf8');
 const app=fs.readFileSync('static/app.js','utf8');
 assert.ok(!html.includes('/experience.js'));
 assert.ok(!app.includes('一键体验'));
 assert.ok(!app.includes('体验多步骤任务'));
 assert.ok(app.includes("section.id='services-view'"));
 assert.ok(html.includes('/compact-assistant.js'));
 const back=fs.readFileSync('static/business-records.js','utf8');
 assert.ok(back.includes("setView('overview')"));
});

const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('static/p1.js','utf8');
const context={};
vm.runInNewContext(source.slice(source.indexOf('function statementDates('),source.indexOf('function showStatementOptions(')),context);
test('statement presets cover today, month, year boundary and leap February',()=>{
  for(const [preset,today,start,end] of [
    ['today','2026-10-24','2026-10-24','2026-10-24'],
    ['month','2026-10-24','2026-10-01','2026-10-24'],
    ['last-month','2026-01-05','2025-12-01','2025-12-31'],
    ['last-month','2024-03-01','2024-02-01','2024-02-29'],
    ['custom','2026-10-24','','']]){
    assert.equal(context.statementDates(preset,today).start,start);
    assert.equal(context.statementDates(preset,today).end,end);
  }
});
test('selection opens confirmation only, with no automatic verification or export',()=>{
  const chooser=source.slice(source.indexOf('function showStatementOptions('),source.indexOf('function openStatement('));
  assert.match(chooser,/openStatement\(\{start,end,direction\}\)/);
  assert.doesNotMatch(chooser,/api\(|window\.print/);
  assert.match(chooser,/form.elements.start.disabled=true/);
});

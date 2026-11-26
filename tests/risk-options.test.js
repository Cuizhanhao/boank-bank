const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
test('risk questions are required radio groups with unchanged values and no defaults',()=>{
  function element(tag){return {tag,children:[],append(...items){this.children.push(...items);},replaceChildren(){this.children=[];}};}
  const form=element('form');
  const source=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
  const fn=source.slice(source.indexOf('function renderRiskQuestionnaire(){'),source.indexOf('viewNames.assessment='));
  const questions=[{id:'q1',title:'题一',group:'基本信息',options:['A','B']},{id:'q2',title:'题二',group:'经历',options:['C','D','E']}];
  const context={$:()=>form,state:{account:{questionnaire:{questions}}},document:{createElement:element,createTextNode:text=>({text})}};
  vm.runInNewContext(fn+';renderRiskQuestionnaire();',context);
  const flatten=n=>[n,...(n.children||[]).flatMap(flatten)];const nodes=flatten(form);
  assert.equal(nodes.filter(n=>n.tag==='select').length,0);
  assert.equal(nodes.filter(n=>n.tag==='fieldset').length,3);
  const radios=nodes.filter(n=>n.type==='radio');assert.equal(radios.length,7);
  assert.ok(radios.every(r=>r.required&&!r.checked));
  assert.deepEqual(radios.filter(r=>r.name==='q2').map(r=>r.value),['0','1','2']);
  assert.deepEqual(radios.filter(r=>r.name==='capacity').map(r=>r.value),['yes','no']);
  assert.ok(nodes.some(n=>n.type==='checkbox'&&n.name==='truthful'&&n.required));
});

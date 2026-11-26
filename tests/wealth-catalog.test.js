const test=require('node:test'),assert=require('node:assert/strict');
const catalog=require('../static/wealth-catalog.js');
test('catalog supports requested groups without assigning unrelated products',()=>{
 for(const group of ['固收+','稳健理财','基金','高端理财','银行存款'])assert.ok(catalog.groups.includes(group));
 assert.equal(catalog.performance('p3').group,'固收+');assert.equal(catalog.performance('p1').group,'稳健理财');
 assert.equal(catalog.performance('unknown'),null);
});
test('synthetic annualization is dated and preserves negative returns',()=>{
 const p=catalog.performance('p6');assert.ok(p.rate<0);assert.equal(p.end,'2026-09-30');
 const days=(Date.parse(p.end)-Date.parse(p.start))/86400000;
 assert.ok(Math.abs((Math.pow(1+p.rate/100,days/365))-p.nav)<1e-10);
});

test('negative annualized rates use a green override without changing positive rates',()=>{
 const fs=require('node:fs');
 const source=fs.readFileSync('static/wealth-catalog.js','utf8');
 const css=fs.readFileSync('static/refined.css','utf8');
 assert.ok(source.includes("rate.className=data.rate<0?'catalog-rate is-negative':'catalog-rate'"));
 assert.match(css,/\.catalog-rate\.is-negative\{color:#16804a\}/);
 assert.match(css,/\.catalog-rate\{[^}]*color:#c62f3d/);
});
test('live catalog consumes backend metrics and does not substitute old frontend fixtures',()=>{
 const fs=require('node:fs'),vm=require('node:vm'),c={state:{products:[{id:'p1',performance:{rate:4.2,simulated:true}}]},module:{exports:{}}};
 vm.createContext(c);vm.runInContext(fs.readFileSync('static/wealth-catalog.js','utf8'),c);
 assert.equal(c.module.exports.performance('p1').rate,4.2);assert.equal(c.module.exports.performance('p2'),null);
});

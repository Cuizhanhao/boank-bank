const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const context={document:{addEventListener(){}},handleResult:async()=>{},module:{exports:{}}};vm.createContext(context);vm.runInContext(fs.readFileSync('static/bill-charts.js','utf8'),context);const charts=context.module.exports;
const data={version:1,unit:'fen',start:'2026-10-01',end:'2026-10-27',expense:50000,income:100000,categories:{餐饮:10000,购物:40000},trend:[{label:'2026-10-01',amount:10000},{label:'2026-10-20',amount:40000}],granularity:'日',anomaly:{amount:0,count:0},comparison:{start:'2026-09-04',end:'2026-09-30',expense:20000,has_records:true}};
test('all chart types use the same integer-fen facts and valid SVG coordinates',()=>{
 assert.ok(charts.valid(data));
 for(const kind of Object.keys(charts.titles)){const {svg}=charts.picture(data,kind);assert.match(svg,/<svg/);assert.doesNotMatch(svg,/NaN|Infinity|undefined/);}
 assert.match(charts.picture(data,'cashflow').svg,/1,000.00/);assert.match(charts.picture(data,'cashflow').svg,/500.00/);
 assert.equal(charts.valid({...data,expense:50001}),false);assert.equal(charts.valid({...data,income:NaN}),false);
});
test('untrusted labels are escaped and categories beyond top five preserve total',()=>{
 const categories={'<script>':100,甲:100,乙:100,丙:100,丁:100,戊:100,己:100};const d={...data,expense:700,categories};
 assert.equal(charts.categoryRows(d).reduce((s,r)=>s+r[1],0),700);
 const svg=charts.picture(d,'category').svg;assert.doesNotMatch(svg,/<script>/);assert.match(svg,/&lt;script&gt;/);
});
test('empty, single-point and missing comparison states never fabricate trends',()=>{
 assert.doesNotMatch(charts.picture({...data,trend:[data.trend[0]]},'trend').svg,/NaN|polyline/);
 assert.match(charts.picture({...data,trend:[]},'trend').svg,/没有趋势数据/);
 assert.match(charts.picture({...data,comparison:null},'comparison').svg,/缺少前期记录/);
 assert.doesNotMatch(charts.picture({...data,expense:0,categories:{}},'category').svg,/NaN|Infinity/);
});

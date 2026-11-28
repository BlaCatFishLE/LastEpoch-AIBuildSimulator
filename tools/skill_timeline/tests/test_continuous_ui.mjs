import test from 'node:test';
import assert from 'node:assert/strict';
import {damageIndex,cumulativeAt,curveSeries} from '../skilltimeline/web/ui-model.mjs';

test('连续区段在任意悬停时刻精确积分，区段结束后停止增加',()=>{
 const i=damageIndex([],[{start_s:.25,end_s:2.25,rate_per_s:10}]);
 assert.equal(cumulativeAt(i,.5),2.5);assert.ok(Math.abs(cumulativeAt(i,1.37)-11.2)<1e-12);assert.equal(cumulativeAt(i,3),20);
});
test('混合曲线保留连续斜率和离散跳点左右值',()=>{
 const i=damageIndex([{t:1,amount:100}],[{start_s:0,end_s:2,rate_per_s:10}]);
 const rows=curveSeries(i,{start:0,end:4},1);
 const at1=rows.find(r=>r.t===1),at2=rows.find(r=>r.t===2);
 assert.equal(at1.totalLeft,10);assert.equal(at1.total,110);assert.equal(at1.dpsLeft,10);assert.equal(at1.dps,110);
 assert.equal(at2.dpsLeft,110);assert.equal(at2.dps,10);
});
test('连续区段首尾与滑窗退出拐点不受显示采样限制',()=>{
 const rows=curveSeries(damageIndex([],[{start_s:.25,end_s:2.25,rate_per_s:10}]),{start:0,end:4},1,[0,4]);
 for(const t of [.25,1.25,2.25,3.25])assert.ok(rows.some(r=>r.t===t));
 assert.equal(rows.find(r=>r.t===1.25).dps,10);assert.equal(rows.at(-1).total,20);
});

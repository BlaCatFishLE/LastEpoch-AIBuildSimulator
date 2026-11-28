import test from 'node:test';
import assert from 'node:assert/strict';
import {parseManualTimes,manualBindings,trackOf,editManualTime,removeManualTime,convertTrack,
  checkedRange,fitRange,zoomRange,panRange,damageIndex,cumulativeAt,curveSeries,effectCoverage} from '../skilltimeline/web/ui-model.mjs';

const config=()=>({settings:{stop_cast_s:5,observe_until_s:8},tracks:[{skill_id:'main',manual_times_s:[0,0,2]},{skill_id:'main',manual_times_s:[0]}]});
const events=[{t:0,amount:100},{t:1,amount:50},{t:1,amount:25},{t:3,amount:200}];

test('时间输入支持中文逗号、空格和尾逗号，不额外产生0',()=>assert.deepEqual(parseManualTimes('1，2 3,'),[1,2,3]));
test('重复时间保留，空白为零次释放',()=>{assert.deepEqual(parseManualTimes('0,0'),[0,0]);assert.deepEqual(parseManualTimes('  '),[]);});
test('非法和负时间明确报错',()=>{assert.throws(()=>parseManualTimes('1,no'));assert.throws(()=>parseManualTimes('-1'));});
test('纯手动重复技能轨道与重复时间均有唯一映射',()=>{
 const casts=[{cast_id:'a',skill_id:'main',start_s:0,source:'manual'},{cast_id:'b',skill_id:'main',start_s:0,source:'manual'},{cast_id:'c',skill_id:'main',start_s:0,source:'manual'},{cast_id:'d',skill_id:'main',start_s:2,source:'manual'}];
 const bindings=manualBindings(config(),casts);
 assert.deepEqual([...bindings.values()],[{trackIndex:0,manualIndex:0},{trackIndex:0,manualIndex:1},{trackIndex:1,manualIndex:0},{trackIndex:0,manualIndex:2}]);
 assert.equal(trackOf(casts[2],bindings),1);
});
test('自动混排映射遵守引擎给出的轨道编号',()=>{
 const casts=[{cast_id:'x',skill_id:'main',start_s:0,source:'manual',track_index:1},{cast_id:'auto',skill_id:'main',start_s:1,source:'auto',track_index:0}];
 const bindings=manualBindings(config(),casts);assert.deepEqual(bindings.get('x'),{trackIndex:1,manualIndex:0});assert.equal(bindings.has('auto'),false);
});
test('精确编辑只移动对应重复点，不修改输入',()=>{
 const d=config(),before=structuredClone(d),next=editManualTime(d,{trackIndex:0,manualIndex:1},1.125);
 assert.deepEqual(next.tracks[0].manual_times_s,[0,1.125,2]);assert.deepEqual(d,before);
});
test('到达停止时刻与负时间拒绝，原配置完整保留',()=>{
 const d=config(),before=structuredClone(d);for(const t of [5,-1,NaN,Infinity])assert.throws(()=>editManualTime(d,{trackIndex:0,manualIndex:0},t));assert.deepEqual(d,before);
});
test('自动点不能直接冒充手动点编辑',()=>assert.throws(()=>editManualTime(config(),null,1)));
test('删除只删除选中的一个重复时间',()=>assert.deepEqual(removeManualTime(config(),{trackIndex:0,manualIndex:1}).tracks[0].manual_times_s,[0,2]));
test('转换自动序列保留混入的手动次数与顺序',()=>{
 const d=config();d.tracks[0].auto={mode:'fastest'};
 const casts=[{cast_id:'a',source:'manual',skill_id:'main',start_s:0,track_index:0},{cast_id:'b',source:'auto',skill_id:'main',start_s:1,track_index:0},{cast_id:'c',source:'manual',skill_id:'main',start_s:0,track_index:1}];
 const next=convertTrack(d,{casts},0,manualBindings(d,casts));assert.deepEqual(next.tracks[0].manual_times_s,[0,1]);assert.equal(next.tracks[0].auto,undefined);assert.ok(d.tracks[0].auto);
});
test('范围字段拒绝倒置与越界',()=>{assert.deepEqual(checkedRange(1,3,8),{start:1,end:3});assert.throws(()=>checkedRange(4,3,8));assert.throws(()=>checkedRange(0,9,8));});
test('以区间中点缩放并保持范围边界',()=>{assert.deepEqual(zoomRange({start:0,end:8},8,.5),{start:2,end:6});assert.deepEqual(zoomRange({start:2,end:6},8,2),{start:0,end:8});});
test('平移越界只平移可视范围，不改变跨度',()=>{assert.deepEqual(panRange({start:2,end:6},8,20),{start:4,end:8});assert.deepEqual(panRange({start:2,end:6},8,-20),{start:0,end:4});});
test('观察时长变短后显示范围仍合法',()=>assert.deepEqual(fitRange({start:6,end:10},8),{start:4,end:8}));
test('零长度观察区间仍能显示',()=>{assert.deepEqual(zoomRange({start:0,end:0},0,.5),{start:0,end:0});assert.deepEqual(checkedRange(0,0,0),{start:0,end:0});});
test('累计伤害包含同刻全部命中，0秒前为0',()=>{const index=damageIndex(events);assert.equal(cumulativeAt(index,-1),0);assert.equal(cumulativeAt(index,0),100);assert.equal(cumulativeAt(index,1),175);assert.equal(cumulativeAt(index,8),375);});
test('最近一秒DPS的左端点不计入',()=>{const rows=curveSeries(damageIndex(events),{start:0,end:3},1);assert.equal(rows.find(r=>r.t===1).dps,75);assert.equal(rows.find(r=>r.t===2).dps,0);});
test('缩放后的累计曲线保留此前伤害，不从0重新计算',()=>{const rows=curveSeries(damageIndex(events),{start:2,end:4},1);assert.equal(rows[0].total,175);assert.equal(rows.at(-1).total,375);});
test('滑窗退出点进入曲线，即使不在采样网格',()=>{const rows=curveSeries(damageIndex([{t:.35,amount:100}]),{start:0,end:2},1,[0,1,2]);assert.equal(rows.find(r=>r.t===.35).dps,100);assert.equal(rows.find(r=>r.t===1.35).dps,0);});
test('窗口与显示范围变化不改原伤害记录和全程总量',()=>{const before=structuredClone(events),index=damageIndex(events);curveSeries(index,{start:1,end:4},2);assert.deepEqual(events,before);assert.equal(index.totals.at(-1),375);});
test('刷新切片不重复计算同一个实例的层数',()=>{
 const rows=[{instance_id:'a',start_s:0,end_s:3},{instance_id:'a',start_s:3,end_s:5},{instance_id:'b',start_s:2,end_s:4}];
 assert.deepEqual(effectCoverage(rows,10),{covered:5,fraction:.5,maxStacks:2});
});
test('无覆盖与瞬时区段不会制造覆盖率',()=>assert.deepEqual(effectCoverage([{instance_id:'a',start_s:0,end_s:0}],5),{covered:0,fraction:0,maxStacks:0}));
test('独立区段覆盖率按并集算，非逐层累加',()=>assert.deepEqual(effectCoverage([{instance_id:'a',start_s:1,end_s:3},{instance_id:'b',start_s:2,end_s:5}],8),{covered:4,fraction:.5,maxStacks:2}));
test('精确编辑后的配置JSON往返保留时间和其他参数',()=>{
 const edited=editManualTime(config(),{trackIndex:0,manualIndex:2},1.234);edited.initial={stats:{cast_speed_multiplier:1.5},buffs:[{effect_id:'power',remaining_s:2,stacks:1}]};assert.deepEqual(JSON.parse(JSON.stringify(edited)),edited);
});

// Pure UI operations. No simulation formulas or browser state live here.
export const clone = value => structuredClone(value);
export const time = value => Number(Number(value).toFixed(12));

export function parseManualTimes(text) {
  if (!text.trim()) return [];
  return text.trim().split(/[,，\s]+/).filter(Boolean).map(part => {
    const value = Number(part);
    if (!Number.isFinite(value) || value < 0) throw new Error('手动时间需要填写非负数字');
    return time(value);
  });
}

export function manualBindings(config, casts) {
  const slots = new Map(), bindings = new Map();
  config.tracks.forEach((track, trackIndex) => track.manual_times_s.forEach((t, manualIndex) => {
    const key = JSON.stringify([track.skill_id, time(t)]);
    if (!slots.has(key)) slots.set(key, []);
    slots.get(key).push({trackIndex, manualIndex});
  }));
  for (const cast of casts) {
    if (cast.source !== 'manual') continue;
    const queue = slots.get(JSON.stringify([cast.skill_id, time(cast.start_s)])) || [];
    const match = queue.findIndex(slot => cast.track_index == null || slot.trackIndex === cast.track_index);
    if (match >= 0) bindings.set(cast.cast_id, queue.splice(match, 1)[0]);
  }
  return bindings;
}

export function trackOf(cast, bindings) {
  return cast.track_index ?? bindings.get(cast.cast_id)?.trackIndex;
}

function checkBinding(config, binding) {
  if (!binding || !config.tracks[binding.trackIndex] ||
      binding.manualIndex < 0 || binding.manualIndex >= config.tracks[binding.trackIndex].manual_times_s.length)
    throw new Error('请先将自动轨道转为手动序列，再调整时间点');
}

export function editManualTime(config, binding, value) {
  checkBinding(config, binding);
  const t = time(value);
  if (!Number.isFinite(Number(value)) || !Number.isFinite(t) || t < 0 || t >= config.settings.stop_cast_s)
    throw new Error('释放开始时间必须大于等于 0，并早于停止施法时刻');
  const next = clone(config);
  next.tracks[binding.trackIndex].manual_times_s[binding.manualIndex] = t;
  return next;
}

export function removeManualTime(config, binding) {
  checkBinding(config, binding);
  const next = clone(config);
  next.tracks[binding.trackIndex].manual_times_s.splice(binding.manualIndex, 1);
  return next;
}

export function convertTrack(config, result, index, bindings) {
  if (!config.tracks[index]?.auto) throw new Error('此轨道已是手动序列');
  const next = clone(config);
  next.tracks[index].manual_times_s = result.casts.filter(c => trackOf(c, bindings) === index).map(c => c.start_s);
  delete next.tracks[index].auto;
  return next;
}

export function checkedRange(start, end, horizon) {
  const a = time(start), b = time(end);
  if (!Number.isFinite(a) || !Number.isFinite(b) || a < 0 || b > horizon || (horizon > 0 ? b <= a : a !== 0 || b !== 0))
    throw new Error('显示范围需位于观察区间内，且结束晚于开始');
  return {start: a, end: b};
}

export function fitRange(range, horizon) {
  if (horizon === 0) return {start: 0, end: 0};
  const span = Math.min(horizon, Math.max(0.000001, range.end - range.start));
  const start = Math.min(Math.max(0, range.start), horizon-span);
  return {start: time(start), end: time(start+span)};
}

export function zoomRange(range, horizon, factor, anchor = (range.start+range.end)/2) {
  if (horizon === 0) return {start: 0, end: 0};
  const span = Math.min(horizon, Math.max(Math.min(.01,horizon), (range.end-range.start)*factor));
  return fitRange({start: anchor-span/2, end: anchor+span/2}, horizon);
}

export function panRange(range, horizon, delta) {
  return fitRange({start: range.start+delta, end: range.end+delta}, horizon);
}

export function damageIndex(events, continuous=[]) {
  const times = [], totals = [0];
  for (const event of events) {times.push(event.t); totals.push(totals.at(-1)+event.amount);}
  return {times, totals, continuous};
}

export function cumulativeAt(index, t) {
  if (t < 0) return 0;
  const value = time(t);
  let lo=0, hi=index.times.length;
  while (lo<hi) {const mid=(lo+hi)>>1; if(index.times[mid]<=value)lo=mid+1;else hi=mid;}
  return index.totals[lo]+(index.continuous||[]).reduce((sum,s)=>sum+s.rate_per_s*Math.max(0,Math.min(value,s.end_s)-s.start_s),0);
}

export function curveSeries(index, range, window, samples=[]) {
  const inside = t => t >= range.start && t <= range.end;
  const edges=(index.continuous||[]).flatMap(s=>[s.start_s,s.end_s,time(s.start_s+window),time(s.end_s+window)]);
  const points = [...new Set([range.start,range.end,...edges.filter(inside),...samples.filter(inside),
    ...index.times.filter(inside),...index.times.map(t=>time(t+window)).filter(inside)])].sort((a,b)=>a-b);
  const jumps=new Map();
  index.times.forEach((t,i)=>jumps.set(t,(jumps.get(t)||0)+index.totals[i+1]-index.totals[i]));
  return points.map(t => {
    const row={t,total:cumulativeAt(index,t),dps:(cumulativeAt(index,t)-cumulativeAt(index,time(t-window)))/window};
    if((index.continuous||[]).length){row.totalLeft=row.total-(jumps.get(t)||0);row.dpsLeft=row.dps-((jumps.get(t)||0)-(jumps.get(time(t-window))||0))/window;}
    return row;
  });
}

function merge(intervals) {
  const merged=[];
  for(const [start,end] of intervals.sort((a,b)=>a[0]-b[0])) {
    if(end<=start)continue;
    if(merged.length && start<=merged.at(-1)[1])merged.at(-1)[1]=Math.max(end,merged.at(-1)[1]);
    else merged.push([start,end]);
  }
  return merged;
}

export function effectCoverage(intervals, horizon) {
  const byInstance=new Map();
  intervals.forEach((v,i)=>{const key=v.instance_id??i;if(!byInstance.has(key))byInstance.set(key,[]);
    byInstance.get(key).push([Math.max(0,v.start_s),Math.min(horizon,v.end_s)]);});
  const all=[...byInstance.values()].flatMap(merge);
  const union=merge(all.map(v=>[...v]));
  const covered=union.reduce((sum,[a,b])=>sum+b-a,0);
  let layers=0,maxStacks=0;
  const changes=all.flatMap(([a,b])=>[[a,1],[b,-1]]).sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  for(const [,delta] of changes){layers+=delta;maxStacks=Math.max(maxStacks,layers);}
  return {covered:time(covered),fraction:horizon?covered/horizon:0,maxStacks};
}

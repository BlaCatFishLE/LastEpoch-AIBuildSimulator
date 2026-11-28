import {clone,time,parseManualTimes,manualBindings,trackOf,editManualTime,removeManualTime,
  convertTrack,checkedRange,fitRange,zoomRange,panRange,damageIndex,cumulativeAt,curveSeries,effectCoverage} from '/ui-model.mjs';

const leContext=window.LE_TIMELINE;
const $=id=>document.getElementById(id);
const esc=x=>String(x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(n,d=2)=>n==null?'—':Number(n).toLocaleString('zh-CN',{maximumFractionDigits:d});
const modes={manual:'仅手动',fastest:'最速释放',on_ready:'CD 就绪释放',interval:'固定间隔',maintain_buff:'自动续 Buff',after_skill:'紧接指定技能'};
const reasons={trigger_condition:'触发前置条件未满足',action_busy:'动作被占用',cooldown:'冷却未就绪',no_charge:'充能不足',reserved_manual_action:'为手动动作让位',manual_override:'同刻手动优先',not_due:'尚未到释放时刻'};
const statNames={cast_speed_multiplier:'施法速度倍率',attack_speed_multiplier:'攻击速度倍率',cooldown_reduction:'冷却缩减比例',cooldown_recovery:'冷却恢复比例',damage_flat:'附加伤害',damage_increased:'增加伤害比例',damage_multiplier:'独立伤害倍率'};
const baseStats={cast_speed_multiplier:1,attack_speed_multiplier:1,cooldown_reduction:0,cooldown_recovery:0,damage_flat:0,damage_increased:0,damage_multiplier:1};
let config,result,resultConfig,dirty=true,revision=0,busy=false,selected=null,pendingSelection=null;
let bindings=new Map(),index=damageIndex([]),view=null,cursor=0,drag=null,suppressClickUntil=0;
let seriesIndex=index;
const X0=155,X1=980,W=1000;
function notice(text,kind=''){$('notice').textContent=text;$('notice').className='notice '+kind;}
function markDirty(){dirty=true;revision++;if(config)setScenario(null,config.name);notice('设置已修改 · 图中仍为上次结果，请运行模拟更新。','dirty');updateConvert();}
function options(values,chosen){return Object.entries(values).map(([v,label])=>`<option value="${esc(v)}" ${v===String(chosen)?'selected':''}>${esc(label)}</option>`).join('');}
function input(label,value,attr='',type='number'){return `<label>${esc(label)}<input type="${type}" value="${esc(value)}" ${attr}></label>`;}
function num(el,label){if(!el||el.value.trim()===''||!Number.isFinite(Number(el.value)))throw new Error(label+'需要填写有效数字');return Number(el.value);}
async function api(url,options){
 if(leContext){
   const query='?id='+encodeURIComponent(leContext.id)+'&evaluation='+encodeURIComponent(leContext.evaluation);
   if(url==='/api/examples')return [{id:'bound',name:'当前 BD · 时间轴模式'}];
   if(url.startsWith('/api/example?'))url='/api/timeline/bootstrap'+query;
   if(['/api/simulate','/api/validate','/api/timeline/save'].includes(url)){
     const action=url==='/api/simulate'?'simulate':url==='/api/validate'?'validate':'save';
     const document=JSON.parse(options.body);url='/api/timeline/'+action;
     options={...options,headers:{'Content-Type':'application/json','X-LE-Editor':leContext.token},body:JSON.stringify({id:leContext.id,evaluation:leContext.evaluation,document})};
   }
 }
 const response=await fetch(url,options),body=await response.json();if(!response.ok)throw new Error(body.error||'请求失败');return body;
}
const validate=d=>api('/api/validate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});
function mobileView(edit){document.body.classList.toggle('mobile-edit',edit);$('show-editor').classList.toggle('active',edit);$('show-results').classList.toggle('active',!edit);}

function editor(){
 $('stop').value=config.settings.stop_cast_s;$('observe').value=config.settings.observe_until_s;
 const window=String(config.settings.dps_window_s||1);if(![...$('window').options].some(o=>o.value===window))$('window').add(new Option(window+' 秒',window));$('window').value=window;
 renderOutputs(new Set(config.output_skill_ids));
 const picker=$('new-skill'), previousChoice=picker.value;
 const choices=Object.entries(config.skills).sort(([aid,a],[bid,b])=>(a.name||aid).localeCompare(b.name||bid));
 picker.innerHTML=choices.map(([sid,sk])=>`<option value="${esc(sid)}">${esc(sk.name||sid)}${sk.le_timing_blocked?'（待补时序）':''}</option>`).join('');
 if(config.skills[previousChoice])picker.value=previousChoice;
 $('tracks').innerHTML=config.tracks.map(trackMarkup).join('');
 syncTrackControls();
 parameterEditor();if(leContext)renderLEWindows();$('json-editor').value=JSON.stringify(config,null,2);updateConvert();
}

function renderOutputs(checked){
 const scheduled=new Set(config.tracks.map(track=>track.skill_id));
 $('outputs').innerHTML=Object.entries(config.skills).filter(([sid,sk])=>!leContext||sk.le_damage_supported!==false||scheduled.has(sid)).map(([sid,sk])=>`<label><input type="checkbox" data-output="${esc(sid)}" ${sk.le_damage_supported===false?'disabled':''} ${checked.has(sid)?'checked':''}>${esc(sk.name||sid)}${sk.le_damage_supported===false?'（仅动作/Buff）':''}</label>`).join('');
}

function trackMarkup(track){
 const skill=config.skills[track.skill_id],name=esc(skill.name||track.skill_id);
 const rule=track.auto||{},mode=rule.mode||'manual';
 const buffs=Object.fromEntries((skill.applications||[]).filter(ap=>config.effects[ap.effect_id]?.kind==='buff').map(ap=>[ap.effect_id,config.effects[ap.effect_id].name||ap.effect_id]));
 const timingNote=skill.le_timing_note?`<p class="panel-note">${esc(skill.le_timing_note)}</p>`:'';
 return `<article class="track-card" data-track>
   <div class="track-title"><span class="skill-name"><i class="skill-dot"></i>${name}</span><div class="track-tools">
     <button data-move="-1" aria-label="上移${name}">↑</button><button data-move="1" aria-label="下移${name}">↓</button><button data-remove aria-label="移除${name}">×</button>
   </div></div>
   <label>手动开始时间<input data-key="times" placeholder="如 0, 6, 12" value="${esc(track.manual_times_s.join(', '))}"></label>
   <label>自动设置<select data-key="mode">${options(modes,mode)}</select></label>
   <div class="auto-fields ${mode==='manual'?'hidden':''}">
     <div class="track-grid">${input('开始',rule.start_s??0,'data-key="start" min="0" step="0.1"')}${input('结束',rule.end_s??$('stop').value,'data-key="end" min="0" step="0.1"')}</div>
     <label class="interval-field ${mode==='interval'?'':'hidden'}">间隔（秒）<input data-key="interval" type="number" min="0.001" step="0.1" value="${rule.interval_s??2}"></label>
     <label class="buff-field ${mode==='maintain_buff'?'':'hidden'}">维护哪个 Buff<select data-key="buff">${options(buffs,rule.buff_id||Object.keys(buffs)[0])}</select></label>
     <label class="follow-field ${mode==='after_skill'?'':'hidden'}">前置技能<select data-key="after" data-initial-skill="${esc(rule.after_skill_id||'')}"></select></label>
   </div>${timingNote}<button class="convert" data-convert disabled>自动序列 → 手动时间点</button></article>`;
}

function syncTrackControls(){
 const cards=[...$('tracks').children];
 const scheduled=new Set(config.tracks.map(track=>track.skill_id));
 for(const [i,card] of cards.entries()){
   card.dataset.track=i;
   card.querySelector('.skill-dot').style.background=['#4678d5','#078d80','#ce954e','#8d72c5'][i%4];
   card.querySelector('[data-move="-1"]').disabled=i===0;
   card.querySelector('[data-move="1"]').disabled=i===cards.length-1;
   for(const [key,label] of [['times','手动时间'],['mode','自动设置'],['after','前置技能']]){
     card.querySelector(`[data-key="${key}"]`).setAttribute('aria-label',`轨道${i+1}${label}`);
   }
   const after=card.querySelector('[data-key="after"]');
   const choice=after.dataset.initialSkill??after.value;
   delete after.dataset.initialSkill;
   const predecessors=Object.fromEntries([...scheduled].filter(sid=>sid!==config.tracks[i].skill_id).map(sid=>[sid,config.skills[sid].name||sid]));
   if(choice&&config.skills[choice]&&!scheduled.has(choice)){
     predecessors[choice]=`${config.skills[choice].name||choice}（未排入）`;
   }
   after.innerHTML=options({'':'选择前置技能',...predecessors},choice);
 }
}

function trackListChanged(){
 syncTrackControls();
 renderOutputs(new Set([...$('outputs').querySelectorAll('[data-output]:checked')].map(el=>el.dataset.output)));
 refreshLEAuthority();
 markDirty();
}

function parameterEditor(){
 let html='<details class="parameter-section"><summary>初始属性与预先 Buff</summary><p class="panel-note">比例使用小数，例如 0.5 表示增加 50%。</p><div class="track-grid">';
 for(const [key,def] of Object.entries(baseStats))html+=input(statNames[key],config.initial?.stats?.[key]??def,`data-stat="${key}" step="0.01"`);
 html+='</div><div id="initial-buffs">';
 for(const [i,seed] of (config.initial?.buffs||[]).entries()){
   const choices=Object.fromEntries(Object.entries(config.effects).filter(([,ef])=>ef.kind==='buff').map(([eid,ef])=>[eid,ef.name||eid]));
   html+=`<div class="seed-row" data-seed="${i}"><label>预先 Buff<select data-seed-key="effect_id">${options(choices,seed.effect_id)}</select></label>${input('剩余秒数',seed.remaining_s,'data-seed-key="remaining_s" min="0" step="0.1"')}${input('层数',seed.stacks??1,'data-seed-key="stacks" min="1" step="1"')}<button data-remove-seed="${i}" aria-label="移除预先Buff${i+1}">×</button></div>`;
 }
 html+='</div><button id="add-seed" type="button">＋ 预先 Buff</button></details>';
 for(const [sid,sk] of Object.entries(config.skills)){
   const kind=sk.charges?'charges':sk.cooldown?'cooldown':'none';
   html+=`<details class="parameter-section" data-skill="${esc(sid)}"><summary>${esc(sk.name||sid)} · 技能</summary><label class="inline-check"><input type="checkbox" data-skey="instant" ${sk.instant?'checked':''}>瞬发（不占用动作）</label><div class="track-grid">${input('基础动作时间',sk.base_action_s,`data-skey="base_action_s" min="0" step="0.01" ${sk.instant?'disabled':''}`)}${input('生效延迟',sk.activation_delay_s,'data-skey="activation_delay_s" min="0" step="0.01"')}<label>速度来源<select data-skey="action_speed_stat">${options({cast_speed_multiplier:'施法速度',attack_speed_multiplier:'攻击速度'},sk.action_speed_stat)}</select></label><label>冷却模式<select data-skey="resource">${options({none:'无冷却',cooldown:'普通 CD',charges:'充能'},kind)}</select></label></div><div class="resource-cd track-grid ${kind==='cooldown'?'':'hidden'}">${input('基础 CD',sk.cooldown?.base_s??0,'data-skey="cd_base" min="0" step="0.1"')}<label>CD 起点<select data-skey="cd_start">${options({start:'开始释放',activation:'效果生效'},sk.cooldown?.start||'start')}</select></label></div><div class="resource-charges track-grid ${kind==='charges'?'':'hidden'}">${input('最大充能',sk.charges?.max??1,'data-skey="max" min="1" step="1"')}${input('初始充能',sk.charges?.initial??sk.charges?.max??1,'data-skey="initial" min="0" step="1"')}${input('基础恢复秒数',sk.charges?.recovery_s??0,'data-skey="recovery_s" min="0" step="0.1"')}<label>恢复方式<select data-skey="recovery_mode">${options({sequential:'逐次恢复',parallel:'并行恢复'},sk.charges?.recovery_mode||'sequential')}</select></label><label>恢复起点<select data-skey="recovery_start">${options({start:'开始释放',activation:'效果生效'},sk.charges?.recovery_start||'start')}</select></label></div>${sk.damage?`<div class="track-grid">${input('直接命中基础伤害',sk.damage.base,'data-skey="damage_base" min="0" step="1"')}${input('生效后命中延迟',sk.damage.offset_s??0,'data-skey="hit_offset" min="0" step="0.01"')}</div>`:'<p class="panel-note">此技能不产生直接命中伤害。</p>'}</details>`;
 }
 for(const [eid,ef] of Object.entries(config.effects)){
   html+=`<details class="parameter-section" data-effect="${esc(eid)}"><summary>${esc(ef.name||eid)} · ${ef.kind==='buff'?'Buff':'持续伤害'}</summary><div class="track-grid">${input('持续时间',ef.duration_s,'data-ekey="duration_s" min="0" step="0.1"')}<label>重复施加<select data-ekey="instance_policy">${options({replace:'替换 / 刷新',coexist:'独立并存',stack:'叠层'},ef.instance_policy)}</select></label><label>刷新方式<select data-ekey="refresh">${options(ef.kind==='buff'?{reset:'重置时间',extend:'延长时间',none:'不刷新'}:{reset:'重启跳伤',none:'不刷新'},ef.refresh||'reset')}</select></label></div><div class="effect-stack track-grid ${ef.instance_policy==='stack'?'':'hidden'}">${input('层数上限',ef.max_stacks??1,'data-ekey="max_stacks" min="1" step="1"')}<label>层数到期<select data-ekey="expiry">${options({independent:'各层独立',shared:'共享到期'},ef.expiry||'independent')}</select></label><label>满层时<select data-ekey="at_cap">${options({ignore:'忽略新增',refresh_oldest:'刷新最旧层',refresh_all:'刷新所有层'},ef.at_cap||'ignore')}</select></label></div>`;
   if(ef.kind==='buff'){
     html+='<p class="panel-note">增加量相加，倍率相乘；每层各计一次。</p>';
     for(const [i,mod] of (ef.modifiers||[]).entries())html+=`<div class="modifier-row" data-mod="${i}"><label>属性<select data-mod-key="stat">${options(statNames,mod.stat)}</select></label><label>方式<select data-mod-key="op">${options({add:'增加量',multiply:'倍率'},mod.op)}</select></label>${input('数值',mod.value,'data-mod-key="value" step="0.01"')}</div>`;
     html+=`<button data-add-mod="${esc(eid)}">＋ 修正项</button>`;
   }else{
     if(ef.rate_per_s!==undefined)html+=input('连续伤害 / 秒',ef.rate_per_s,'data-ekey="rate_per_s" min="0" step="0.01"');
     html+='<p class="panel-note">每跳偏移相对生效时刻，必须早于持续时间。</p><div class="tick-list">';
     for(const [i,tick] of ef.ticks.entries())html+=`<div class="tick-row" data-tick="${i}">${input('偏移秒数',tick.offset_s,'data-tick-key="offset_s" min="0" step="0.01"')}${input('基础伤害',tick.base,'data-tick-key="base" min="0" step="1"')}<button data-remove-tick="${i}" aria-label="删除${esc(ef.name||eid)}第${i+1}跳">×</button></div>`;
     html+=`</div><button data-add-tick="${esc(eid)}">＋ 跳伤</button>`;
   }
   html+='</details>';
 }
 $('parameters').innerHTML=html;
}

function collect(){
 const d=clone(config);if(leContext){d.le_buff_windows=readLEWindows();if($('le-pass-times'))d.le_pass_times_s=parseManualTimes($('le-pass-times').value);}d.settings.stop_cast_s=num($('stop'),'停止施法');d.settings.observe_until_s=num($('observe'),'观察结束');d.settings.dps_window_s=num($('window'),'DPS 窗口');
 d.output_skill_ids=[...document.querySelectorAll('[data-output]:checked')].map(el=>el.dataset.output);
 document.querySelectorAll('[data-track]').forEach(card=>{const tr=d.tracks[Number(card.dataset.track)],q=k=>card.querySelector(`[data-key="${k}"]`),mode=q('mode').value;
   tr.manual_times_s=parseManualTimes(q('times').value);delete tr.auto;
   if(mode!=='manual'){tr.auto={mode,start_s:num(q('start'),'自动开始'),end_s:num(q('end'),'自动结束')};if(mode==='interval')tr.auto.interval_s=num(q('interval'),'间隔');if(mode==='maintain_buff')tr.auto.buff_id=q('buff').value;if(mode==='after_skill')tr.auto.after_skill_id=q('after').value;}
 });
 d.initial??={stats:{},buffs:[]};d.initial.stats??={};
 document.querySelectorAll('[data-stat]').forEach(el=>d.initial.stats[el.dataset.stat]=num(el,statNames[el.dataset.stat]));
 d.initial.buffs=[...document.querySelectorAll('[data-seed]')].map(row=>({effect_id:row.querySelector('[data-seed-key="effect_id"]').value,remaining_s:num(row.querySelector('[data-seed-key="remaining_s"]'),'预先 Buff 剩余时间'),stacks:num(row.querySelector('[data-seed-key="stacks"]'),'预先 Buff 层数')}));
 document.querySelectorAll('[data-skill]').forEach(card=>{const sk=d.skills[card.dataset.skill],q=k=>card.querySelector(`[data-skey="${k}"]`);
   sk.instant=q('instant').checked;sk.base_action_s=sk.instant?0:num(q('base_action_s'),'动作时间');sk.activation_delay_s=num(q('activation_delay_s'),'生效延迟');sk.action_speed_stat=q('action_speed_stat').value;
   delete sk.cooldown;delete sk.charges;
   if(q('resource').value==='cooldown')sk.cooldown={base_s:num(q('cd_base'),'基础 CD'),start:q('cd_start').value};
   if(q('resource').value==='charges')sk.charges={max:num(q('max'),'最大充能'),initial:num(q('initial'),'初始充能'),recovery_s:num(q('recovery_s'),'恢复时间'),recovery_start:q('recovery_start').value,recovery_mode:q('recovery_mode').value};
   if(sk.damage){sk.damage.base=num(q('damage_base'),'命中伤害');sk.damage.offset_s=num(q('hit_offset'),'命中延迟');}
 });
 document.querySelectorAll('[data-effect]').forEach(card=>{const ef=d.effects[card.dataset.effect],q=k=>card.querySelector(`[data-ekey="${k}"]`);
   if(ef.rate_per_s!==undefined)ef.rate_per_s=num(q('rate_per_s'),'连续伤害 / 秒');
   ef.duration_s=num(q('duration_s'),'效果持续时间');ef.instance_policy=q('instance_policy').value;ef.refresh=q('refresh').value;
   if(ef.instance_policy==='stack'){ef.max_stacks=num(q('max_stacks'),'层数上限');ef.expiry=q('expiry').value;ef.at_cap=q('at_cap').value;}
   else{delete ef.max_stacks;delete ef.expiry;delete ef.at_cap;}
   if(ef.kind==='buff')ef.modifiers=[...card.querySelectorAll('[data-mod]')].map(row=>({stat:row.querySelector('[data-mod-key="stat"]').value,op:row.querySelector('[data-mod-key="op"]').value,value:num(row.querySelector('[data-mod-key="value"]'),'Buff 修正数值')}));
   else ef.ticks=[...card.querySelectorAll('[data-tick]')].map(row=>({offset_s:num(row.querySelector('[data-tick-key="offset_s"]'),'跳伤偏移'),base:num(row.querySelector('[data-tick-key="base"]'),'跳伤基础伤害')}));
 });
 return d;
}

async function run(){
 if(busy)return;busy=true;$('run').disabled=true;$('run').textContent='计算中…';
 try{
   const candidate=collect(),rev=revision;
   const value=await api('/api/simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(candidate)});
   const previousHorizon=resultConfig?.settings.observe_until_s;result=value;resultConfig=clone(candidate);if(leContext){Object.assign(resultConfig.effects,value.le_effects||{});if(value.le_runtime_tracks)resultConfig.tracks=value.le_runtime_tracks;}dirty=rev!==revision;
   if(!dirty)config=candidate;bindings=manualBindings(resultConfig,result.casts);index=damageIndex(result.damage_events,result.continuous_damage||[]);
   view=view&&previousHorizon===resultConfig.settings.observe_until_s?fitRange(view,resultConfig.settings.observe_until_s):{start:0,end:resultConfig.settings.observe_until_s};
   selected=null;
   if(pendingSelection){selected=result.casts.find(c=>{const b=bindings.get(c.cast_id);return b&&b.trackIndex===pendingSelection.trackIndex&&b.manualIndex===pendingSelection.manualIndex;})?.cast_id;pendingSelection=null;}
   draw();updateConvert();if(!dirty){$('json-editor').value=JSON.stringify(config,null,2);mobileView(false);}
   notice(dirty?'计算期间设置有修改，请重新运行。':`模拟完成 · ${fmt(result.casts.length,0)} 次释放，${fmt(result.damage_events.length,0)} 次伤害结算 · 拖动手动点可自动重算`,dirty?'dirty':'');
 }catch(error){notice(error.message,'error');}
 finally{busy=false;$('run').disabled=false;$('run').textContent='▶ 运行模拟';}
}

function setScenario(exampleId,name){
 if(exampleId){$('example').value=exampleId;return;}
 let custom=$('custom-example');if(!custom){custom=new Option('自定义配置','__custom__');custom.id='custom-example';$('example').add(custom);}
 custom.textContent='自定义 · '+name;$('example').value='__custom__';
}
async function loadDocument(candidate,compute=true,exampleId=null){
 const checked=await validate(candidate);config=clone(checked);config.effects??={};config.initial??={stats:{},buffs:[]};config.initial.stats??={};config.initial.buffs??=[];dirty=true;revision++;view=null;selected=null;pendingSelection=null;editor();
 setScenario(exampleId,config.name);
 if(compute)await run();else notice('配置已应用，请运行模拟更新结果。','dirty');
}
async function loadExample(id){try{await loadDocument(await api('/api/example?id='+encodeURIComponent(id)),true,id);}catch(e){notice(e.message,'error');}}
function updateConvert(){document.querySelectorAll('[data-convert]').forEach(b=>b.disabled=dirty||!result||!config?.tracks[Number(b.closest('[data-track]').dataset.track)]?.auto);}
function cumulative(t){return cumulativeAt(index,t);}
function sx(t){return X0+(X1-X0)*(t-view.start)/(view.end-view.start||1);}
function visible(start,end=start){return end>=view.start&&start<=view.end;}
function axes(height){return Array.from({length:6},(_,i)=>{const t=view.start+(view.end-view.start)*i/5;return `<line x1="${sx(t)}" y1="8" x2="${sx(t)}" y2="${height-22}" stroke="#edf1f4"/><text x="${sx(t)}" y="${height-5}" text-anchor="middle" font-size="10" fill="#95a4b0">${fmt(t,3)}s</text>`;}).join('');}
function svg(content,height,id){return `<svg viewBox="0 0 ${W} ${height}" role="group" aria-label="${id==='timeline'?'技能释放图':id==='coverage'?'效果覆盖图':id==='dps'?'DPS 曲线':'累计伤害曲线'}"><defs><clipPath id="clip-${id}"><rect x="${X0}" y="0" width="${X1-X0}" height="${height-20}"/></clipPath></defs>${content}<line data-cursor x1="${X0}" x2="${X0}" y1="5" y2="${height-20}" stroke="#779baf" stroke-dasharray="3 4" opacity="0"/></svg>`;}

function drawTimeline(){
 const height=43+resultConfig.tracks.length*38;let body=axes(height),bars='';
 resultConfig.tracks.forEach((tr,i)=>{const y=14+i*38;body+=`<rect x="${X0}" y="${y}" width="${X1-X0}" height="28" rx="4" fill="${i%2?'#f8fafb':'#f2f6f8'}"/><text x="8" y="${y+18}" font-size="12" fill="#567084">${esc(resultConfig.skills[tr.skill_id].name||tr.skill_id)}</text>`;
   for(const c of result.casts.filter(c=>trackOf(c,bindings)===i&&visible(c.start_s,c.action_end_s))){
     const color=c.forced?'#d96c60':c.source!=='manual'?'#079587':'#4d7dd4',xx=sx(c.start_s),end=sx(c.action_end_s),isManual=bindings.has(c.cast_id);
     const title=`${fmt(c.start_s,4)}s · ${isManual?'手动，可拖动':'自动，先转换后可调整'} · 生效 ${fmt(c.activation_s,4)}s`;
     bars+=`<g data-cast="${esc(c.cast_id)}" class="cast-marker ${isManual?'draggable':''} ${selected===c.cast_id?'selected':''}" tabindex="0" role="button" aria-label="${esc(resultConfig.skills[c.skill_id].name||c.skill_id)} ${esc(title)}"><title>${esc(title)}</title>${end-xx>1?`<rect x="${xx}" y="${y+7}" width="${Math.max(2,end-xx)}" height="14" rx="3" fill="${color}" opacity=".7"/>`:`<path d="M${xx} ${y+5}l6 9-6 9-6-9z" fill="${color}"/>`}<line x1="${xx}" x2="${xx}" y1="${y+5}" y2="${y+23}" stroke="${color}" stroke-width="2"/></g>`;
   }
 });
 body+=`<g clip-path="url(#clip-timeline)">${bars}</g>`;$('timeline').innerHTML=svg(body,height,'timeline');
}

function drawCoverage(){
 const effects=Object.entries(resultConfig.effects).filter(([eid])=>result.effect_intervals.some(i=>i.effect_id===eid));
 if(!effects.length){$('coverage').innerHTML='<div class="empty-plot">本场景没有 Buff 或持续效果</div>';$('coverage-note').textContent='无覆盖效果';return;}
 const height=43+effects.length*30;let body=axes(height),bars='';
 effects.forEach(([eid,ef],i)=>{const y=12+i*30,intervals=result.effect_intervals.filter(v=>v.effect_id===eid),coverage=effectCoverage(intervals,resultConfig.settings.observe_until_s);
   body+=`<text x="8" y="${y+16}" font-size="11" fill="#6a8192"><title>全观察区间覆盖 ${fmt(coverage.fraction*100,1)}%，最多 ${coverage.maxStacks} 层</title>${esc(ef.name||eid)} · ${fmt(coverage.fraction*100,0)}%</text>`;
   for(const v of intervals.filter(v=>visible(v.start_s,v.end_s)))bars+=`<rect x="${sx(v.start_s)}" y="${y+3}" width="${Math.max(1,sx(v.end_s)-sx(v.start_s))}" height="18" rx="3" fill="${ef.kind==='buff'?'#0e9a88':'#7e89c2'}" opacity=".35"><title>${esc(ef.name||eid)} · ${fmt(v.start_s,3)}–${fmt(v.end_s,3)}s · ${esc(v.end_reason)}</title></rect>`;
 });
 body+=`<g clip-path="url(#clip-coverage)">${bars}</g>`;$('coverage').innerHTML=svg(body,height,'coverage');$('coverage-note').textContent='百分比按完整观察区间统计';
}

function drawCharts(){
 const series=curveSeries(seriesIndex,view,resultConfig.settings.dps_window_s||1,result.curves.sample_times_s);
 for(const [id,key,color] of [['dps-chart','dps','#4678d5'],['total-chart','total','#079587']]){
   const height=185,bottom=155,max=series.reduce((m,p)=>Math.max(m,p[key]),1),y=v=>bottom-143*v/max;
   let body=axes(height);
   for(let i=0;i<4;i++){const value=max*i/3,yy=y(value);body+=`<line x1="${X0}" x2="${X1}" y1="${yy}" y2="${yy}" stroke="#edf1f4"/><text x="${X0-14}" y="${yy+4}" text-anchor="end" font-size="10" fill="#91a1af">${fmt(value,1)}</text>`;}
   let path=`M${sx(series[0].t)} ${y(series[0][key])}`;series.slice(1).forEach((p,i)=>path+=`L${sx(p.t)} ${y(p[key+'Left']??series[i][key])}V${y(p[key])}`);
   body+=`<g clip-path="url(#clip-${key})"><path d="${path}V${bottom}H${sx(view.start)}Z" fill="${color}" opacity=".065"/><path d="${path}" stroke="${color}" stroke-width="2" fill="none"/></g>`;
   $(id).innerHTML=svg(body,height,key);
 }
}

function draw(){
 const summary=result.summary,manual=result.casts.filter(c=>c.source==='manual').length;
 const skipped=result.attempts.filter(a=>!a.executed),forced=result.casts.filter(c=>c.forced);
 $('total').textContent=fmt(summary.observed_damage);$('average').textContent=fmt(summary.observed_average_dps);$('cast-count').textContent=fmt(result.casts.length,0);
 $('cast-modes').textContent=`手动 ${manual} / 自动 ${result.casts.length-manual}`;$('issues').textContent=`${skipped.length} / ${forced.length}`;$('observe-label').textContent=`截至 ${fmt(resultConfig.settings.observe_until_s)} 秒`;
 const breakdown=$('skill-breakdown'), outputs=resultConfig.output_skill_ids;
 const selectedSkill=$('skill-curve')?.value||'';
 breakdown.hidden=outputs.length<2;
 seriesIndex=index;
 if(!breakdown.hidden){
   const names=Object.fromEntries(outputs.map(sid=>[sid,resultConfig.skills[sid].name||sid]));
   breakdown.innerHTML=`<h2>技能伤害贡献</h2><label>显示曲线<select id="skill-curve">${options({'':'合计',...names},names[selectedSkill]?selectedSkill:'')}</select></label>${outputs.map(sid=>{
     const n=summary.by_skill[sid]?.damage||0, horizon=resultConfig.settings.observe_until_s;
     return `<div class="detail-row"><span>${esc(names[sid])}</span><strong>${fmt(n)} 总伤 · ${fmt(horizon?n/horizon:0)} DPS</strong></div>`;
   }).join('')}`;
   $('skill-curve').onchange=()=>{selectCurve($('skill-curve').value);redrawPlots();};
   selectCurve($('skill-curve').value);
 }else breakdown.innerHTML='';
 const notes=result.le_modeling?.player_notes||[];
 $('modeling-notes').hidden=notes.length===0;
 $('modeling-notes').textContent=notes.join(' ');
 redrawPlots();$('dps-note').textContent=`最近 ${fmt(resultConfig.settings.dps_window_s||1)} 秒`;
 const rows=[...skipped.map(v=>({...v,manual:false})),...forced.map(v=>({...v,t:v.start_s,reasons:v.conflicts,manual:true}))].sort((a,b)=>a.t-b.t);
 $('issue-count').textContent=`${rows.length} 条`;$('issue-list').innerHTML=rows.length?rows.map(v=>`<div class="issue-item"><span class="issue-time">${fmt(v.t,3)}s</span><div><b>${esc(resultConfig.skills[v.skill_id].name||v.skill_id)} · ${v.manual?'手动强制执行':'自动跳过'}</b><small>${esc(v.reasons.map(r=>reasons[r]||r).join(' / '))}</small></div></div>`).join(''):'<p class="panel-note">没有跳过或冲突，释放安排可正常执行。</p>';
 if(selected)detail(selected);else $('cast-detail').innerHTML='点击释放点查看属性；手动点可拖动，也可输入精确时间。';$('export-result').disabled=false;
}

function selectCurve(sid){
 const belongs=event=>event.owner_skill_id===sid;
 seriesIndex=sid?damageIndex(result.damage_events.filter(belongs),(result.continuous_damage||[]).filter(belongs)):index;
}

function redrawPlots(){
 if(!result)return;drawTimeline();drawCoverage();drawCharts();
 $('view-start').value=view.start;$('view-end').value=view.end;$('range-label').textContent=`${fmt(view.start,3)} – ${fmt(view.end,3)} 秒`;
 $('pan').max=Math.max(0,resultConfig.settings.observe_until_s-(view.end-view.start));$('pan').value=view.start;
 $('scrub').min=view.start;$('scrub').max=view.end;cursor=Math.min(view.end,Math.max(view.start,cursor));$('scrub').value=cursor;showTime(cursor);
}

function showTime(t){
 if(!result||!view)return;cursor=Math.max(view.start,Math.min(t,view.end));
 document.querySelectorAll('[data-cursor]').forEach(el=>{el.setAttribute('x1',sx(cursor));el.setAttribute('x2',sx(cursor));el.setAttribute('opacity',1);});
 $('scrub').value=cursor;const window=resultConfig.settings.dps_window_s||1;
 const active=new Map();for(const v of result.effect_intervals)if(v.start_s<=cursor&&v.end_s>=cursor){if(!active.has(v.effect_id))active.set(v.effect_id,new Set());active.get(v.effect_id).add(v.instance_id);}
 const text=[...active].map(([eid,layers])=>`${resultConfig.effects[eid].name||eid} ×${layers.size}`).join('，');
 const damageAt=t=>cumulativeAt(seriesIndex,t);
 $('hover-readout').textContent=`${fmt(cursor,3)}s　DPS ${fmt((damageAt(cursor)-damageAt(time(cursor-window)))/window)}　累计 ${fmt(damageAt(cursor))}${text?'　'+text:''}`;
}

function detail(id){
 selected=id;const c=result.casts.find(v=>v.cast_id===id);if(!c)return;
 const previous=result.casts.find(cast=>cast.cast_id===c.followed_cast_id);
 const source=c.source==='manual'?'手动指定':c.source==='triggered'?'Prepared Wards 触发':previous?`紧接 ${resultConfig.skills[previous.skill_id].name}`:'自动规则';
 const rows=[['技能',resultConfig.skills[c.skill_id].name||c.skill_id],['释放来源',source],['开始 → 动作结束',`${fmt(c.start_s,4)} → ${fmt(c.action_end_s,4)} 秒`],['效果生效',`${fmt(c.activation_s,4)} 秒${c.activated?'':'（观察范围外）'}`],['本次已发生伤害',fmt(result.summary.by_cast[id]?.damage||0)],['释放状态',c.forced?c.conflicts.map(r=>reasons[r]||r).join(' / ')+'，仍执行':'正常执行']];
 if(c.rhythm_of_fire){const r=c.rhythm_of_fire;rows.push(['Rhythm of Fire',`${r.before} → ${r.after} 层${r.consumed?' · 本次消耗':''}`]);}
 const hits=result.damage_events.filter(e=>e.cast_id===id&&e.hit_index!==undefined);
 if(hits.length>1)rows.push(['分段命中',hits.map(e=>`${fmt(e.t,4)}秒 · ${fmt(e.amount)}`).join(' / ')]);
 let html=rows.map(([label,value])=>`<div class="detail-row"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`).join('');
 const binding=bindings.get(id),trackIndex=trackOf(c,bindings);
 if(binding)html+=`<div class="point-edit"><label>开始时间（秒）<input id="selected-start" type="number" min="0" step="0.001" value="${c.start_s}" aria-label="选中释放开始时间"></label><button id="apply-point" ${dirty?'disabled':''}>应用并重算</button><button id="remove-point" ${dirty?'disabled':''}>删除此点</button></div>`;
 else html+=`<button id="convert-selected" data-index="${trackIndex}" ${dirty?'disabled':''}>将此轨道转为手动后调整</button>`;
 const snapshots=result.effect_events.filter(e=>e.kind==='apply'&&e.cast_id===id&&e.snapshot);
 if(snapshots.length)html+=`<details class="snapshot-detail"><summary>本次持续效果的生效属性</summary>${snapshots.map(e=>`<div class="snapshot-item"><b>${esc(resultConfig.effects[e.effect_id].name||e.effect_id)} · ${fmt(e.t,3)}s</b>${Object.entries(e.snapshot).map(([stat,value])=>`<div class="detail-row"><span>${esc(statNames[stat]||stat)}</span><strong>${fmt(value,4)}</strong></div>`).join('')}</div>`).join('')}</details>`;
 $('cast-detail').innerHTML=html;document.querySelectorAll('[data-cast]').forEach(el=>el.classList.toggle('selected',el.dataset.cast===id));showTime(Math.min(view.end,Math.max(view.start,c.start_s)));
}

async function editPoint(binding,value,remove=false){
 if(dirty||busy)throw new Error('请先运行当前设置，再编辑时间轴');
 const current=collect();config=remove?removeManualTime(current,binding):editManualTime(current,binding,value);
 pendingSelection=remove?null:binding;markDirty();editor();await run();
}
function convert(index){if(!config.tracks[index])throw new Error('请调整穿墙触发时刻，或先添加 Flame Ward 轨道');if(dirty||busy)throw new Error('请先运行当前设置');config=convertTrack(collect(),result,index,bindings);markDirty();editor();mobileView(true);notice('已转换为手动序列，运行后即可拖动释放点。','dirty');}
function download(value,name){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function graphTime(e,svg){const rect=svg.getBoundingClientRect();return view.start+((e.clientX-rect.left)*W/rect.width-X0)/(X1-X0)*(view.end-view.start);}

// Events and entry point are deliberately kept below the view functions.
$('run').onclick=run;$('show-results').onclick=()=>mobileView(false);$('show-editor').onclick=()=>mobileView(true);$('example').onchange=()=>{if($('example').value!=='__custom__')loadExample($('example').value);};
for(const id of ['stop','observe','window','outputs'])$(id).addEventListener('change',markDirty);
$('tracks').addEventListener('input',markDirty);
$('tracks').addEventListener('change',e=>{if(e.target.dataset.key==='mode'){const card=e.target.closest('[data-track]'),mode=e.target.value;card.querySelector('.auto-fields').classList.toggle('hidden',mode==='manual');card.querySelector('.interval-field').classList.toggle('hidden',mode!=='interval');card.querySelector('.buff-field').classList.toggle('hidden',mode!=='maintain_buff');card.querySelector('.follow-field').classList.toggle('hidden',mode!=='after_skill');}markDirty();});
$('tracks').addEventListener('click',e=>{
 const card=e.target.closest('[data-track]');if(!card)return;
 const i=Number(card.dataset.track);
 if(e.target.hasAttribute('data-move')){
   const offset=Number(e.target.dataset.move),j=i+offset;
   [config.tracks[i],config.tracks[j]]=[config.tracks[j],config.tracks[i]];
   if(offset<0)card.after(card.previousElementSibling);else card.before(card.nextElementSibling);
   trackListChanged();
 }else if(e.target.hasAttribute('data-remove')){
   config.tracks.splice(i,1);
   card.remove();
   trackListChanged();
 }else if(e.target.hasAttribute('data-convert')){
   try{convert(i);}catch(error){notice(error.message,'error');}
 }
});
$('add-track').onclick=()=>{
 const skillId=$('new-skill').value;
 if(!config?.skills[skillId])return;
 const track={skill_id:skillId,manual_times_s:[]};
 config.tracks.push(track);
 $('tracks').insertAdjacentHTML('beforeend',trackMarkup(track));
 trackListChanged();
 $('tracks').lastElementChild.querySelector('[data-key="mode"]').focus();
};
$('parameters').addEventListener('input',markDirty);
$('parameters').addEventListener('change',e=>{const skill=e.target.closest('[data-skill]'),effect=e.target.closest('[data-effect]');if(e.target.dataset.skey==='instant')skill.querySelector('[data-skey="base_action_s"]').disabled=e.target.checked;if(e.target.dataset.skey==='resource'){skill.querySelector('.resource-cd').classList.toggle('hidden',e.target.value!=='cooldown');skill.querySelector('.resource-charges').classList.toggle('hidden',e.target.value!=='charges');}if(e.target.dataset.ekey==='instance_policy')effect.querySelector('.effect-stack').classList.toggle('hidden',e.target.value!=='stack');markDirty();});
$('parameters').addEventListener('click',e=>{if(!e.target.matches('button'))return;try{
 const openSkills=[...document.querySelectorAll('[data-skill][open]')].map(el=>el.dataset.skill),openEffects=[...document.querySelectorAll('[data-effect][open]')].map(el=>el.dataset.effect);config=collect();
 if(e.target.id==='add-seed'){const eid=Object.keys(config.effects).find(id=>config.effects[id].kind==='buff');if(!eid)throw new Error('本场景没有可预先激活的 Buff');config.initial.buffs.push({effect_id:eid,remaining_s:config.effects[eid].duration_s,stacks:1});}
 else if(e.target.hasAttribute('data-remove-seed'))config.initial.buffs.splice(Number(e.target.dataset.removeSeed),1);
 else if(e.target.hasAttribute('data-add-mod'))config.effects[e.target.dataset.addMod].modifiers.push({stat:'damage_increased',op:'add',value:0});
 else if(e.target.hasAttribute('data-add-tick'))config.effects[e.target.dataset.addTick].ticks.push({offset_s:0,base:0});
 else if(e.target.hasAttribute('data-remove-tick'))config.effects[e.target.closest('[data-effect]').dataset.effect].ticks.splice(Number(e.target.dataset.removeTick),1);
 else return;
 markDirty();editor();document.querySelector('#parameters>.parameter-section').open=true;for(const sid of openSkills)document.querySelectorAll('[data-skill]').forEach(el=>{if(el.dataset.skill===sid)el.open=true;});for(const eid of openEffects)document.querySelectorAll('[data-effect]').forEach(el=>{if(el.dataset.effect===eid)el.open=true;});
 }catch(error){notice(error.message,'error');}});

$('sync-json').onclick=()=>{try{$('json-editor').value=JSON.stringify(collect(),null,2);}catch(e){notice(e.message,'error');}};
$('apply-json').onclick=async()=>{try{await loadDocument(JSON.parse($('json-editor').value),false);}catch(e){notice('JSON 无法应用：'+e.message,'error');}};
$('save-local').onclick=async()=>{try{const current=collect();await validate(current);localStorage.setItem('skilltimeline-config',JSON.stringify(current));notice('配置已保存到当前浏览器。'+(dirty?' 请运行更新结果。':''),dirty?'dirty':'');}catch(e){notice(e.message,'error');}};
$('restore-local').onclick=async()=>{try{const saved=localStorage.getItem('skilltimeline-config');if(!saved)throw new Error('当前浏览器尚无保存配置');await loadDocument(JSON.parse(saved));}catch(e){notice(e.message,'error');}};
$('export-config').onclick=async()=>{try{const current=collect();await validate(current);download(current,'skilltimeline-config.json');}catch(e){notice(e.message,'error');}};
$('export-result').onclick=()=>{if(result)download(result,'skilltimeline-result.json');};
$('import-config').onclick=()=>$('file-input').click();
$('file-input').onchange=async e=>{try{if(e.target.files[0])await loadDocument(JSON.parse(await e.target.files[0].text()));}catch(error){notice('载入失败：'+error.message,'error');}e.target.value='';};

function changeView(next){view=next;redrawPlots();}
$('apply-range').onclick=()=>{try{if(result)changeView(checkedRange(num($('view-start'),'显示开始'),num($('view-end'),'显示结束'),resultConfig.settings.observe_until_s));}catch(e){notice(e.message,'error');}};
$('zoom-in').onclick=()=>{if(result)changeView(zoomRange(view,resultConfig.settings.observe_until_s,.5,(view.start+view.end)/2));};
$('zoom-out').onclick=()=>{if(result)changeView(zoomRange(view,resultConfig.settings.observe_until_s,2,(view.start+view.end)/2));};
$('reset-range').onclick=()=>{if(result)changeView({start:0,end:resultConfig.settings.observe_until_s});};
$('pan-left').onclick=()=>{if(result)changeView(panRange(view,resultConfig.settings.observe_until_s,-(view.end-view.start)/2));};
$('pan-right').onclick=()=>{if(result)changeView(panRange(view,resultConfig.settings.observe_until_s,(view.end-view.start)/2));};
$('pan').oninput=()=>{if(result)changeView(panRange(view,resultConfig.settings.observe_until_s,Number($('pan').value)-view.start));};
$('scrub').oninput=()=>showTime(Number($('scrub').value));
document.querySelector('.results').addEventListener('mousemove',e=>{if(drag)return;const svg=e.target.closest('.plot svg');if(svg&&result)showTime(graphTime(e,svg));});
$('cast-detail').addEventListener('click',async e=>{try{if(e.target.id==='apply-point')await editPoint(bindings.get(selected),num($('selected-start'),'开始时间'));if(e.target.id==='remove-point')await editPoint(bindings.get(selected),0,true);if(e.target.id==='convert-selected')convert(Number(e.target.dataset.index));}catch(error){notice(error.message,'error');}});
$('timeline').addEventListener('click',e=>{if(performance.now()<suppressClickUntil)return;const marker=e.target.closest('[data-cast]');if(marker)detail(marker.dataset.cast);});
$('timeline').addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.dataset.cast)detail(e.target.dataset.cast);});
$('timeline').addEventListener('pointerdown',e=>{
 const marker=e.target.closest('[data-cast]');if(!marker||!result||e.button!==0)return;
 const binding=bindings.get(marker.dataset.cast);if(!binding||dirty||busy)return;
 const svg=marker.closest('svg'),c=result.casts.find(c=>c.cast_id===marker.dataset.cast);svg.setPointerCapture(e.pointerId);
 drag={marker,svg,binding,startX:e.clientX,startTime:c.start_s,pointer:e.pointerId,moved:false,value:c.start_s};e.preventDefault();
});
$('timeline').addEventListener('pointermove',e=>{if(!drag||drag.pointer!==e.pointerId)return;const dx=e.clientX-drag.startX;if(Math.abs(dx)<3&&!drag.moved)return;drag.moved=true;const width=drag.svg.getBoundingClientRect().width,delta=dx*W/width/(X1-X0)*(view.end-view.start),step=Number($('snap').value);drag.value=time(Math.round((drag.startTime+delta)/step)*step);drag.marker.setAttribute('transform',`translate(${sx(drag.value)-sx(drag.startTime)},0)`);$('drag-hint').textContent=`${fmt(drag.startTime,3)} → ${fmt(drag.value,3)} 秒 · 松开后重算`;});
$('timeline').addEventListener('pointerup',async e=>{
 if(!drag||drag.pointer!==e.pointerId)return;const movement=drag;drag=null;
 if(movement.svg.hasPointerCapture(e.pointerId))movement.svg.releasePointerCapture(e.pointerId);
 movement.marker.removeAttribute('transform');$('drag-hint').textContent='精确时间也可在释放详情中输入';
 suppressClickUntil=performance.now()+300;
 if(movement.moved){try{await editPoint(movement.binding,movement.value);}catch(error){notice(error.message,'error');}}
 else detail(movement.marker.dataset.cast);
});
$('timeline').addEventListener('pointercancel',()=>{if(drag){drag.marker.removeAttribute('transform');drag=null;$('drag-hint').textContent='拖动已取消';}});
$('timeline').addEventListener('dblclick',async e=>{
 if(e.target.closest('[data-cast]')||!result)return;
 try{if(dirty||busy)throw new Error('请先运行当前设置，再添加释放点');const svg=e.target.closest('svg');if(!svg)return;
   const rect=svg.getBoundingClientRect(),row=Math.floor(((e.clientY-rect.top)*svg.viewBox.baseVal.height/rect.height-14)/38),value=time(Number(graphTime(e,svg).toFixed(3)));
   if(row<0||row>=config.tracks.length||value<view.start||value>view.end)return;
   const candidate=collect(),point={trackIndex:row,manualIndex:candidate.tracks[row].manual_times_s.length};candidate.tracks[row].manual_times_s.push(0);config=editManualTime(candidate,point,value);pendingSelection=point;markDirty();editor();await run();
 }catch(error){notice(error.message,'error');}
});


function leOwnership(){
 const owned=new Map();
 for(const card of document.querySelectorAll('[data-track]')){
   const tr=config.tracks[Number(card.dataset.track)],mode=card.querySelector('[data-key="mode"]').value;
   const manual=card.querySelector('[data-key="times"]').value.trim();
   const active=manual||(mode!=='manual'&&Number(card.querySelector('[data-key="end"]').value)>Number(card.querySelector('[data-key="start"]').value));
   if(active)for(const item of leContext.auxiliary_skills||[])if(item.skill_id===tr.skill_id)for(const effect of item.effects)owned.set(effect.control,item.name);
 }
 if($('le-pass-times')?.value.trim())for(const item of leContext.auxiliary_skills||[])if(item.skill_id==='fw3d')for(const effect of item.effects)owned.set(effect.control,'Prepared Wards / Flame Ward');
 return owned;
}
function refreshLEAuthority(){
 if(!leContext||!$('le-windows'))return;
 const owned=leOwnership();
 const notes=leContext.controls.filter(c=>c.timeline_skills?.length).map(c=>`<p class="panel-note">${esc(c.label)}：${owned.has(c.key)?'以时间轴为准 · '+esc(owned.get(c.key))+'；覆盖固定条件及独立窗口。':'未排对应技能，可使用独立窗口。'}</p>`).join('');
 $('le-authority').innerHTML=notes;
 for(const row of document.querySelectorAll('[data-le-window]')){
   const key=row.querySelector('[data-le-control]').value,select=row.querySelector('[data-le-value]');
   if(owned.has(key)){if(select.value!=='timeline')select.dataset.manualValue=select.value;select.value='timeline';select.disabled=true;}
   else{select.disabled=false;if(select.dataset.manualValue){select.value=select.dataset.manualValue;delete select.dataset.manualValue;}}
   row.querySelectorAll('[data-le-start],[data-le-duration]').forEach(el=>el.disabled=owned.has(key)||select.value==='timeline');
   const note=row.querySelector('[data-le-effect]');
   if(note){const c=leContext.controls.find(c=>c.key===key);note.textContent=owned.has(key)?`由 ${owned.get(key)} 的实际生效与到期控制；重复生效重置持续时间。`:(c?.effect||'')+(c?.single_cast_only?' · 仅下一次释放':'');}
 }
}
function readLEWindows(strict=true){
 return [...document.querySelectorAll('[data-le-window]')].map(row=>{
   const control=row.querySelector('[data-le-control]').value,c=leContext.controls.find(c=>c.key===control)||{type:'boolean'};
   const raw=row.querySelector('[data-le-value]').value;
   if(raw==='timeline'||leOwnership().has(control))return {control,value:'timeline'};
   const number=(selector,label)=>strict?num(row.querySelector(selector),label):(row.querySelector(selector).value===''?'':Number(row.querySelector(selector).value));
   return {control,value:c.type==='boolean'?raw==='true':(Number.isFinite(Number(raw))?Number(raw):1),start_s:number('[data-le-start]','Buff 生效时间'),duration_s:number('[data-le-duration]','Buff 持续时间')};
 });
}
function renderLEWindows(){
 let host=$('le-windows');
 if(!host){
   host=document.createElement('section');host.id='le-windows';host.className='panel';
   $('parameters').closest('section').before(host);
   const save=document.createElement('button');save.id='save-to-bd';save.textContent='保存时间轴到 BD';$('run').after(save);
   save.onclick=async()=>{try{if(dirty||busy||!result)throw new Error('请先运行当前设置');save.disabled=true;await api('/api/timeline/save',{method:'POST',body:JSON.stringify(collect())});notice('时间轴已保存到 BD · 返回编辑台即可查看总伤害和 DPS');}catch(e){notice(e.message,'error');}finally{save.disabled=false;}};
 }
 $('parameters').closest('section').hidden=true;
 host.innerHTML='<h2>动态 Buff 与条件窗口</h2><p class="panel-note">已排辅助技能计入动作、CD 与充能，并自动建立关联 Buff；技能时间轴优先。辅助技能自身伤害暂不计入。未排的条件仍可独立设置，目标冰缓/冻结保持独立。</p><div id="le-authority"></div>'+(config.le_buff_windows||[]).map((w,i)=>{
   const c=leContext.controls.find(c=>c.key===w.control)||{key:w.control,label:'已失效 Buff（请移除）',type:typeof w.value==='boolean'?'boolean':'number'};
   return `<div data-le-window="${i}" class="track-card"><label>Buff / 条件<select data-le-control>${options(Object.fromEntries([...leContext.controls.map(c=>[c.key,c.label]),[c.key,c.label]]),c.key)}</select></label><label>状态 / 层数${c.type==='boolean'?`<select data-le-value>${options(c.timeline_skills?.length?{true:'开启',false:'关闭',timeline:'以时间轴为准'}:{true:'开启',false:'关闭'},w.value==='timeline'?'timeline':w.value!==false)}</select>`:`<input type="number" data-le-value value="${esc(w.value??1)}" min="${c.min??0}" max="${c.max??999}">`}</label>${input('生效时刻（秒）',w.start_s??0,'data-le-start min="0" step="0.01"')}${input('持续时间（秒，需填写）',w.duration_s??'','data-le-duration min="0.001" step="0.01"')}<p class="panel-note" data-le-effect>${esc(c.effect||'')}${c.single_cast_only?' · 仅下一次释放':''}</p><button data-le-remove="${i}">移除此窗口</button></div>`;
 }).join('')+'<button id="le-add-window">＋ Buff 窗口</button>';
 if(leContext.auxiliary_skills?.some(p=>p.prepared_wards)){
   const passage=document.createElement('div');
   passage.innerHTML=`<label>穿过 Frost Wall 的时刻<input id="le-pass-times" value="${esc((config.le_pass_times_s||[]).join(', '))}" placeholder="如 2, 5, 9"></label><p class="panel-note">Prepared Wards：墙存在至少 0.2 秒时，消耗一层可用 Flame Ward 充能来触发；无充能则跳过。</p>`;
   $('le-add-window').before(passage);
 }
 $('le-add-window').onclick=()=>{try{config.le_buff_windows=readLEWindows(false);config.le_buff_windows.push({control:leContext.controls[0].key,value:true,start_s:0});markDirty();renderLEWindows();}catch(e){notice(e.message,'error');}};
 host.querySelectorAll('[data-le-remove]').forEach(b=>b.onclick=()=>{config.le_buff_windows=readLEWindows(false).filter((_,i)=>i!==Number(b.dataset.leRemove));markDirty();renderLEWindows();});
 host.querySelectorAll('[data-le-control]').forEach(el=>el.onchange=()=>{config.le_buff_windows=readLEWindows(false);markDirty();renderLEWindows();});
 host.querySelectorAll('input,select').forEach(el=>el.addEventListener('input',()=>{markDirty();refreshLEAuthority();}));
 refreshLEAuthority();
}

if(leContext){$('tracks').addEventListener('input',refreshLEAuthority);$('tracks').addEventListener('change',refreshLEAuthority);}
try{const examples=await api('/api/examples');$('example').innerHTML=examples.map(e=>`<option value="${esc(e.id)}">${esc(e.name)}</option>`).join('');const initial=examples.find(e=>e.id.includes('17-auto-lab'))||examples[0];$('example').value=initial.id;await loadExample(initial.id);}catch(error){notice(error.message,'error');}

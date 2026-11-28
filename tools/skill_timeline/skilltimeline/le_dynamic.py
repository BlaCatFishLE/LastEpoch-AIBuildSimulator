"""Event-state LE evaluation, reusing the current unified executor and formulas."""
from copy import deepcopy
import math

from .le_bindings import bind_build
from .le_support import prepare_support_triggers
from .validation import validate


class DynamicLE:
    def __init__(self, plan, result, evaluate, *, auxiliaries=None, timing=None, secondary=(), rotation=None, library_profiles=()):
        self.plan,self.result,self.evaluate=plan,result,evaluate
        self.states=deepcopy(result['scenario'].get('states',{}))
        self.controls={c['key']:deepcopy(c) for c in result['report_details']['controls']}
        self.secondary={other['subject']['main_ability_id']:(other, solve) for _,other,solve in secondary}
        for other,_ in self.secondary.values():
            for control in other['report_details']['controls']:
                self.controls.setdefault(control['key'],deepcopy(control))
            for key,value in other['scenario']['states'].items():
                self.states.setdefault(key,value)
        primary_states=result['scenario']['states']
        neutral={k:(False if self.controls.get(k,{}).get('single_cast_only') else v) for k,v in self.states.items()}
        primary_neutral={key:neutral[key] for key in primary_states}
        baseline=evaluate(primary_neutral) if primary_neutral!=primary_states else result
        profiles=list(auxiliaries or [])
        self.auxiliaries={p['skill_id']:p for p in profiles}
        self.rotation=rotation
        self.rhythm_enabled=False
        secondary_baselines=[]
        for other_plan,other,solve in secondary:
            other_neutral={key:neutral[key] for key in other['scenario']['states']}
            secondary_baselines.append((other_plan,solve(other_neutral)))
        self.base,self.bound=bind_build(plan,baseline,self.controls,[*profiles,*library_profiles],timing=timing,
            secondary=secondary_baselines)
        self.primary_skill_id=self.bound.primary_skill_id
        self.timeline_owned=set()
        self.pools={}
        self.cache={}
        self.evaluations={}
        self.secondary_evaluations={}
        initial=self.values(neutral,evaluated=baseline)[self.primary_skill_id]
        self.base_action=initial.action_s
        self.base_recovery=initial.recovery_s or 0

    def values(self, states, *, evaluated=None):
        key=tuple(sorted(states.items()))
        if key not in self.cache:
            primary_states={key:states[key] for key in self.result['scenario']['states']}
            value=evaluated if evaluated is not None else self.evaluate(primary_states)
            self.evaluations[key]=value
            def pool(stat):
                return sum(float(c['value']) for c in value['contributions'] if c.get('included') and c.get('stat_key')==stat
                    and c.get('operation') in ('increased','added') and (c.get('source_kind')!='skill_node' or str(c.get('group','')).startswith('buff:')))
            self.pools[key]=dict(cast=pool('cast_speed'),attack=pool('attack_speed'),recovery=pool('cooldown_recovery_speed'),reduction=pool('cooldown_reduction'))
            snapshots={}
            for sid,binding in self.bound.skills.items():
                result_for_skill=value
                if sid in self.secondary:
                    other,solve=self.secondary[sid]
                    other_states={name:states[name] for name in other['scenario']['states']}
                    cache_key=(sid,tuple(sorted(other_states.items())))
                    if cache_key not in self.secondary_evaluations:
                        self.secondary_evaluations[cache_key]=solve(other_states)
                    result_for_skill=self.secondary_evaluations[cache_key]
                snapshots[sid]=binding.evaluate(dict(states=states,result=result_for_skill,pools=self.pools[key]))
            self.cache[key]=snapshots
        return self.cache[key]

    def stats_at(self, stats, buffs):
        states=deepcopy(self.states)
        for key,c in self.controls.items():
            if c.get('single_cast_only'):states[key]=False
        for eid,cfg in buffs.definitions.items():
            if cfg.get('le_control') and buffs.active(eid):
                states[cfg['le_control']]=cfg['le_value']
        for key in self.timeline_owned:states[key]=False
        for eid,cfg in buffs.definitions.items():
            if cfg.get('le_control') in self.timeline_owned and cfg.get('le_aux_effect') and buffs.active(eid):states[cfg['le_control']]=cfg['le_value']
        current=self.values(states)[self.primary_skill_id]
        action,recovery=current.action_s,current.recovery_s
        stats.update(cast_speed_multiplier=self.base_action/action if action else 1,
                     cooldown_recovery=self.base_recovery/recovery-1 if recovery else 0,
                     _le_states=states,_le_pools=self.pools[tuple(sorted(states.items()))])
        return stats

    def action_at(self,sid,sk,stats):
        return self.values(stats['_le_states'])[sid].action_s

    def recovery_at(self,sid,base,stats):
        recovery=self.values(stats['_le_states'])[sid].recovery_s
        return base if recovery is None else recovery

    def effect_at(self,eid,stats):
        return self.bound.effect_at(eid,self.values(stats['_le_states']))

    def hit_at(self,sid,stats):
        return self.values(stats['_le_states'])[sid].hit_amount

    def cast_started(self,cast,stats):
        if not self.rhythm_enabled:
            return
        sid=cast['skill_id']
        if sid not in self.rotation['gains']:
            return
        threshold=self.rotation['threshold']
        before=self.rhythm_stacks
        consume=sid=='fr11mv' and before>=threshold
        self.rhythm_stacks=0 if consume else min(threshold,before+self.rotation['gains'][sid])
        cast['rhythm_of_fire']=dict(before=before,after=self.rhythm_stacks,consumed=consume)

    def hit_for_cast(self,cast,stats):
        rhythm=cast.get('rhythm_of_fire')
        if rhythm is not None and cast['skill_id']=='fr11mv':
            states=dict(stats['_le_states'],rhythm_of_fire_stacks=rhythm['before'],consume_rhythm_of_fire=rhythm['consumed'])
            return self.values(states)['fr11mv'].hit_amount
        return self.hit_at(cast['skill_id'],stats)

    def prepare(self, document):
        normalized=validate(document)
        baseline=validate(self.base)
        for key in ('skills','effects','initial'):
            expected=baseline[key]
            if key in ('skills','effects'):
                # Prior exports contain only the definitions known at export time.
                expected={entry:expected.get(entry) for entry in normalized[key]}
            if normalized[key]!=expected:
                raise ValueError('构筑与伤害参数由 BD 绑定；请在 BD 编辑台修改后重新计算')
        d=deepcopy(self.base)
        for key in ('settings','tracks','output_skill_ids'):
            if key in document:d[key]=deepcopy(document[key])
        active=set()
        for tr in d['tracks']:
            auto=tr.get('auto')
            if tr['manual_times_s'] or (auto and auto.get('end_s',d['settings']['stop_cast_s'])>auto.get('start_s',0)):
                active.add(tr['skill_id'])
        triggered=prepare_support_triggers(d,document,self.auxiliaries)
        self.bound.require_available(active|triggered)
        self.timeline_owned=self.bound.controls_for(active|triggered)
        for sid in d['output_skill_ids']:
            if not self.bound.skills[sid].damage_supported:
                raise ValueError('辅助技能当前仅参与动作与 Buff，未计入伤害')
        eligible=[sid for sid,b in self.bound.skills.items() if b.consumes_next_cast]
        consume=dict(skill_id=eligible[0],event='activation',stacks=1,additional_skill_ids=eligible[1:]) if eligible else None
        windows=document.get('le_buff_windows',[])
        self.rhythm_enabled=bool(self.rotation and not self.states.get('consume_rhythm_of_fire') and
            not any(w['control'] in ('rhythm_of_fire_stacks','consume_rhythm_of_fire') for w in windows))
        self.rhythm_stacks=int(self.states.get('rhythm_of_fire_stacks',0))
        for i,w in enumerate(windows):
            key=w['control']
            if key not in self.controls:raise ValueError('该 Buff 未绑定到当前构筑')
            c=self.controls[key];value=w.get('value',True)
            if value=='timeline':
                if not c.get('timeline_skills'):raise ValueError('该条件没有关联的技能时间轴')
                self.timeline_owned.add(key)
                continue
            if key in self.timeline_owned:continue
            if c['type']=='boolean':
                if not isinstance(value,bool):raise ValueError('Buff 状态需要开或关')
            elif isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<c.get('min',0) or value>c.get('max',float('inf')):
                raise ValueError('Buff 层数超出范围')
            start,duration=w['start_s'],w['duration_s']
            if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in (start,duration)) or start<0 or duration<=0:
                raise ValueError('Buff 生效时间应非负，持续时间应为正')
            eid=f'le-window-{i}'
            label=c.get('label',key)+(' · 关闭' if value is False else (f' · {value} 层' if not isinstance(value,bool) else ''))
            d['effects'][eid]=dict(name=label,kind='buff',owner_scope='actor',duration_s=duration,
                instance_policy='replace',replacement_key='le-control:'+key,refresh='reset',modifiers=[],le_control=key,le_value=value)
            if c.get('single_cast_only') and consume:
                d['effects'][eid]['consume_on']=consume
            if start>=d['settings']['stop_cast_s']:
                raise ValueError('Buff 窗口开始必须早于停止施法时间')
            d.setdefault('state_windows',[]).append(dict(effect_id=eid,start_s=start))
        # Existing next-cast switches become a consumable initial state, never permanent loop boosts.
        for key,c in self.controls.items():
            if c.get('single_cast_only') and self.states.get(key) and consume:
                eid='le-initial:'+key
                d['effects'][eid]=dict(name=c.get('label',key),kind='buff',owner_scope='actor',duration_s=d['settings']['observe_until_s']+1,
                    instance_policy='replace',replacement_key='le-control:'+key,refresh='reset',modifiers=[],le_control=key,le_value=self.states[key],
                    consume_on=consume)
                d['initial']['buffs'].append(dict(effect_id=eid,remaining_s=d['settings']['observe_until_s']+1,stacks=1))
        validate(d)
        return d

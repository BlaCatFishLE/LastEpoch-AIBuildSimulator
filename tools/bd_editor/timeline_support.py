"""Resolve auxiliary timings from the selected evaluation's frozen BuildSpec."""
import json


def numeric(text):
    if text is None:return None
    text=str(text).strip()
    try:return float(text.rstrip('%'))/(100 if text.endswith('%') else 1)
    except ValueError:return None


def resolve_rhythm(spec):
    tree = next((s for s in spec['specializations'] if s['tree']['entity_id'].endswith(':fr11mv')), None)
    if not tree:
        return None
    points = {str(n['node_id']): n['points'] for n in tree['nodes']}
    if not points.get('3') or any(n['points'] and n.get('ref',{}).get('name')=='Accelerando' for n in tree['nodes']):
        return None
    gains = {'fr11mv': 4}
    if points.get('4'):
        gains.update(su5g3=6, f1b4d=3)
    return {'threshold':12, 'gains':gains, 'source':'docs/evidence/flame-reave/FR-MECHANICS.zh-CN.md#45-rhythm-of-fire'}


def resolve_supports(workspace, spec, controls, *, timing=None, include_unspecialized=False):
    rules=json.loads((workspace.root/'tools/phase3/rules/timeline-support-v1.json').read_text(encoding='utf-8'))
    by_skill={s['tree']['entity_id'].rsplit(':',1)[-1]:s for s in spec.get('specializations',[])}
    result=[]
    timing=timing or {}
    class_id=spec['character']['class']['ref']['entity_id']
    for rule in rules['skills']:
        sid=rule['skill_id']
        if sid not in by_skill and not (include_unspecialized and (timing.get(sid) or {}).get('class',{}).get('entity_id')==class_id):
            continue
        if rule.get('timing_only') and (sid not in timing or 'consume_rhythm_of_fire' not in controls):continue
        specialization=by_skill.get(sid)
        row=workspace.c.execute('select * from skills where source_skill_id=?',(sid,)).fetchone()
        if not row:continue
        row=dict(row);extra=json.loads(row['extensions'])
        points={str(n['node_id']):n['points'] for n in (specialization or {}).get('nodes',[]) if n.get('points',0)>0}
        local_cast,local_more,flat_cd,local_cdr,local_icr,extra_charges=0,1,0,0,0,0
        local_attack=0
        durations=dict(rule.get('duration_defaults',{}))
        nodes=workspace.tree(specialization['tree']['entity_id'])['nodes'] if specialization else []
        blocked=[];prepared_wards=False
        for node in nodes:
            count=points.get(str(node['node_index']),0)
            if not count:continue
            if node['name']=='Prepared Wards':prepared_wards=True
            for record in workspace.c.execute('select extensions from effects where owner_entity_id=?',(node['entity_id'],)):
                e=json.loads(record[0]);stat=e.get('stat')
                if not stat:continue  # Display rows only; raw mirrored stats are not counted twice.
                value=numeric(stat.get('value'))
                if value is None:continue
                value*=1 if stat.get('noScaling') else count
                label=e.get('stat_name','').lower()
                if label=='cast speed':local_cast+=value
                elif label in ('attack speed','increased attack speed'):local_attack+=value
                elif label=='cooldown (seconds)':flat_cd+=value
                elif label in ('cooldown recovery speed','increased cooldown recovery speed'):local_icr+=value
                elif label=='charges':extra_charges+=int(value)
        for binding in rule.get('effects',[]):
            if binding.get('duration_node'):
                item=binding['duration_node'];durations[binding['control']]=binding['base_duration_s']*(1+item.get('increased_per_point',0)*points.get(str(item['node']),0))+item.get('added_per_point',0)*points.get(str(item['node']),0)
            else:durations[binding['control']]=binding['base_duration_s']
        timing_row=timing.get(sid)
        action=(timing_row or {}).get('action',{})
        resource=(timing_row or {}).get('charges',{})
        base_rate=action.get('base_rate_per_s') if timing_row else float(extra.get('as') or 0)*float(extra.get('speedMultiplier') or 1)
        if base_rate<=0:blocked.append('当前目录缺少动作速率')
        charge_max=int(resource.get('max_charges',extra.get('maxCharges')) or 0)+extra_charges
        regen=float(resource.get('regen_per_s',extra.get('chargesGainedPerSecond')) or 0)
        recharge=1/regen+flat_cd if regen>0 else None
        effects=[]
        for binding in rule.get('effects',[]):
            control=binding['control']
            if control not in controls or (binding.get('required_node') is not None and points.get(str(binding['required_node']),0)<=0):continue
            effects.append(dict(control=control,name=controls[control].get('label',control),duration_s=durations[control],refresh='reset',effect_id=binding['effect_id']))
        # Active duration can be shown even when it has no modeled effect on the main skill.
        active_duration=None
        if rule.get('active_duration'):
            entry=rule['active_duration'];active_duration=entry['base_s']*(1+entry.get('increased_per_point',0)*points.get(str(entry.get('node')),0))+entry.get('added_per_point',0)*points.get(str(entry.get('node')),0)
        name=specialization['tree']['name'] if specialization else timing[sid]['name']
        result.append(dict(skill_id=sid,name=name,base_rate_per_s=base_rate,
            instant=action.get('instant_cast',rule.get('instant',False)),local_cast_speed=local_cast,local_cast_more=local_more,
            speed_stat=action.get('action_speed_stat',{}).get('value','cast_speed'),local_attack_speed=local_attack,
            max_charges=charge_max,recharge_s=recharge,cooldown_s=(rule['prepared_wards']['cooldown_s'] if prepared_wards else (float(row['cooldown_ms'])/1000+flat_cd if row['cooldown_ms'] is not None else None)),
            local_cooldown_reduction=local_cdr,local_cooldown_recovery=local_icr,effects=effects,
            active_duration_s=active_duration,consumes_next_cast=rule.get('consumes_next_cast',False),
            blocked_reason='；'.join(blocked),damage_supported=False,prepared_wards=prepared_wards,prepared_wards_min_age_s=rule.get('prepared_wards',{}).get('min_wall_age_s',0),
            auto_on_ready=bool(rule.get('auto_on_ready_node') and points.get(rule['auto_on_ready_node']) and 'enchant_weapon_active' in controls),
            timing_source='skill-timing-v1 and frozen allocated nodes' if timing_row else 'catalog skill animation + current allocated node display stats',
            assumptions=rules.get('assumptions',[])+(['辅助攻击或位移动作按登记的动作率估算，未计后摇。'] if rule.get('timing_only') else []),evidence=rules.get('evidence',[]),
            basis=dict(dataset_id=workspace.catalog.dataset_id,skill_ref=row['entity_id'],allocated_points=points)))
    return result


def resolve_class_library(workspace, spec, timing, existing_ids):
    """Project player abilities with the frozen character's class identity."""
    from le_calc.model import decode_tags, ELEMENT_TAGS

    class_id = spec['character']['class']['ref']['entity_id']
    rows = sorted(timing.values(), key=lambda row: (row['name'].casefold(), row['source_skill_id']))
    profiles = []
    for row in rows:
        sid = row['source_skill_id']
        if row['class']['entity_id'] != class_id or sid in existing_ids:
            continue
        action, charges = row['action'], row['charges']
        base_rate = action['base_rate_per_s']
        reason = ''
        if action['channelled']:
            reason = '引导时长与结束规则尚未绑定'
        elif not action['instant_cast'] and not base_rate:
            reason = '当前资料缺少动作速率'
        elif charges['max_charges'] and not charges['implied_recovery_s']:
            reason = '当前资料缺少充能恢复时间'
        note = reason or '基础动作与资源；尚未绑定的技能效果不参与计算'
        tags = workspace.c.execute('select tags_raw from skills where entity_id=?', (row['stable_id'],)).fetchone()
        tags = set(decode_tags(int(tags[0] or 0))) if tags else set()
        profiles.append(dict(skill_id=sid, name=row['name'], base_rate_per_s=base_rate,
            instant=action['instant_cast'], speed_stat=action['action_speed_stat']['value'],
            local_cast_speed=0, local_attack_speed=0, local_cast_more=1,
            max_charges=charges['max_charges'], recharge_s=charges['implied_recovery_s'], cooldown_s=None,
            local_cooldown_reduction=0, local_cooldown_recovery=0, effects=[], damage_supported=False,
            blocked_reason=f"{row['name']}：{reason}" if reason else '', timing_note=note,
            consumes_next_cast='Spell' in tags and bool(tags & (ELEMENT_TAGS | {'Elemental'})),
            timing_source='skill-timing-v1',
            basis=dict(dataset_id=workspace.catalog.dataset_id, skill_ref=row['stable_id']),
            assumptions=['职业技能库的基础排程使用目录动作率与资源数据，未绑定的技能专用时序修正不计入。']))
    return profiles

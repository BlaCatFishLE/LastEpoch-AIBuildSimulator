"""Bind the current auxiliary profiles and their explicit skill interactions."""
from copy import deepcopy

from .bindings import SkillBinding, SkillSnapshot


def bind_support(profile, controls):
    p = profile
    sid = p['skill_id']
    applications, effects = [], {}
    for item in p['effects']:
        eid = 'le-source:'+item['effect_id']
        effects[eid] = dict(name=item['name'], kind='buff', owner_scope='actor', duration_s=item['duration_s'],
            instance_policy='replace', replacement_key='le-control:'+item['control'], refresh='reset', modifiers=[],
            le_control=item['control'], le_value=True, le_aux_effect=True)
        applications.append(dict(effect_id=eid, trigger='activation'))
        controls[item['control']].setdefault('timeline_skills', []).append(
            dict(skill_id=sid, name=p['name'], duration_s=item['duration_s']))
    if p.get('active_duration_s') and not applications:
        eid = 'le-active:'+sid
        effects[eid] = dict(name=p['name']+' · 激活', kind='buff', owner_scope='actor', duration_s=p['active_duration_s'],
            instance_policy='replace', refresh='reset', modifiers=[], le_aux_effect=True)
        applications.append(dict(effect_id=eid, trigger='activation'))
    speed=p.get('speed_stat','cast_speed')
    action_rate=p['base_rate_per_s']
    skill = dict(name=p['name'], instant=p['instant'], base_action_s=0 if p['instant'] or not action_rate else 1/action_rate,
        action_speed_stat='attack_speed_multiplier' if speed=='attack_speed' else 'cast_speed_multiplier',
        activation_delay_s=0, applications=applications, le_damage_supported=False)
    if p.get('timing_note'):
        skill['le_timing_note']=p['timing_note']
    if p.get('blocked_reason'):
        skill['le_timing_blocked']=True
    resource = None
    if p.get('max_charges', 0) > 0 and p.get('recharge_s'):
        resource = p['recharge_s']
        skill['charges'] = dict(max=p['max_charges'], initial=p['max_charges'], recovery_s=resource,
            recovery_start='start', recovery_mode='sequential')
    elif p.get('cooldown_s'):
        resource = p['cooldown_s']
        skill['cooldown'] = dict(base_s=resource, start='start')

    def evaluate(context):
        pool = context['pools']
        global_speed={'attack_speed':pool['attack'], 'cast_speed':pool['cast']}.get(speed,0)
        local_speed=p['local_cast_speed'] if speed=='cast_speed' else p.get('local_attack_speed',0)
        action = 0 if p['instant'] or not action_rate else 1/(action_rate*(1+global_speed+local_speed)*p['local_cast_more'])
        recovery = None if resource is None else resource*(1-pool['reduction']-p['local_cooldown_reduction'])/(1+pool['recovery']+p['local_cooldown_recovery'])
        return SkillSnapshot(action_s=action, recovery_s=recovery)

    return SkillBinding(skill_id=sid, definition=skill, effects=effects, evaluate=evaluate,
        source=dict(adapter_id='le-auxiliary-timing-v1', basis=deepcopy(p['basis']),
            evidence=deepcopy(p.get('evidence', [])), assumptions=deepcopy(p.get('assumptions', []))),
        damage_supported=False, control_effects=deepcopy(p['effects']),
        consumes_next_cast=p.get('consumes_next_cast', False), blocked_reason=p.get('blocked_reason', ''))


def prepare_support_triggers(document, requested, profiles):
    """Prepared Wards remains a game rule, separate from the binding interface."""
    passages = requested.get('le_pass_times_s', [])
    if not passages:
        return set()
    wall = profiles.get('fr4wl')
    if not wall or not wall.get('prepared_wards'):
        raise ValueError('当前构筑未投入 Prepared Wards')
    if 'fw3d' not in profiles:
        raise ValueError('当前构筑没有 Flame Ward 时序参数')
    wall_effect = document['skills']['fr4wl']['applications'][0]['effect_id']
    if not any(tr['skill_id'] == 'fw3d' for tr in document['tracks']):
        document['tracks'].append(dict(skill_id='fw3d', manual_times_s=[]))
    for t in passages:
        document.setdefault('triggered_casts', []).append(dict(skill_id='fw3d', start_s=t,
            require_buff_id=wall_effect, min_age_s=wall['prepared_wards_min_age_s']))
    return {'fw3d'}

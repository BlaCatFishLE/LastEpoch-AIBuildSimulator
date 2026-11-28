"""Fixed-state periodic body adapter; consumes evaluated units, not game formulas."""

from copy import deepcopy


def build_body_input(plan, result, *, stop_s, observe_s, manual_times=None):
    if plan.get('schema') != 'le-calculation-plan-v4' or result.get('schema') != 'le-dps-result-v6':
        raise ValueError('需要当前统一 plan-v4 / result-v6')
    if plan['plan_sha256'] != result['plan_sha256']:
        raise ValueError('计划与结果不属于同一次计算')
    details = result['report_details']
    primary = next(loop for loop in details['loops'] if loop['policy_id'] == result['primary_policy_id'])
    condition = next(p['cast_condition'] for p in plan['execution']['execution_v1']['frequency']['action_policies']
                     if p['policy_id'] == primary['policy_id'])
    if condition not in ('charge_available_and_cast_action_free','no_active_black_hole_and_charge_available','wait_for_all_instances_expired'):
        raise ValueError('当前充能策略尚未映射到时间轴')
    resource = primary['resource']
    maximum = resource['max_charges']
    if int(maximum) != maximum:
        raise ValueError('最大充能必须为整数')
    sid = result['subject']['main_ability_id']
    effects, bindings = {}, []
    loop_components = {c['component_id']: c for c in details['components']}
    for component in details['single_cast']['components']:
        eid = component['component_id']
        if component['kind'] != 'dot' or component['scope'] != 'body':
            raise ValueError('本切片仅处理明确的持续本体组件')
        if component['per_tick_damage'] != loop_components[eid]['per_tick_damage']:
            raise ValueError('单次与循环的伤害条件不同，需要先接入条件生命周期')
        effects[eid] = dict(name=f"{component['damage_type']} · 持续本体", kind='periodic', owner_scope='target',
                            duration_s=component['duration_s'], instance_policy='coexist',
                            ticks=[dict(offset_s=t['offset_s'], base=t['damage']) for t in component['ticks']])
        bindings.append(dict(effect_id=eid, component_id=eid, scope=component['scope'],
                             damage_type=component['damage_type'], amount_state='fully_evaluated',
                             tick_source=f'report_details.single_cast.components[{eid}].ticks'))
    action = resource['cast_time_s']
    skill = dict(name='Black Hole · 本体试接', instant=action == 0, base_action_s=action,
                 action_speed_stat='cast_speed_multiplier', activation_delay_s=0,
                 charges=dict(max=int(maximum), initial=int(resource['initial_charges']),
                              recovery_s=resource['effective_recharge_s'], recovery_start='start', recovery_mode='sequential'),
                 applications=[dict(effect_id=eid, trigger='activation') for eid in effects])
    track = dict(skill_id=sid, manual_times_s=list(manual_times or []))
    if manual_times is None:
        track['auto'] = dict(mode='fastest', start_s=0)
    document = dict(version='skilltimeline-input-v1', name='真实试接 · Black Hole 本体（不含点燃）',
                    settings=dict(stop_cast_s=stop_s, observe_until_s=observe_s, dps_window_s=1, sample_step_s=.1),
                    initial=dict(stats={}, buffs=[]), skills={sid: skill}, effects=effects,
                    tracks=[track], output_skill_ids=[sid])
    metadata = dict(schema='skilltimeline-le-bindings-v1', scope='periodic_body_only',
                    plan_sha256=result['plan_sha256'], scenario_sha256=result['scenario_sha256'],
                    subject=deepcopy(result['subject']), components=bindings,
                    timing_basis='evaluated seconds; unit speed and cooldown multipliers',
                    instance_policy_basis='existing charge driver allows concurrent body instances',
                    coverage=deepcopy(result['coverage']), assumptions=deepcopy(result.get('assumptions', [])),
                    exclusions=['application/ignite damage'], source_details_ref='result.json#report_details')
    return document, metadata


def build_full_input(plan, result, *, stop_s, observe_s, manual_times=None):
    document, metadata = build_body_input(plan, result, stop_s=stop_s, observe_s=observe_s, manual_times=manual_times)
    single = result['report_details']['single_cast']
    cohorts = single['ignition']['cohorts']
    if not cohorts:
        return document, metadata
    duration, total = cohorts[0]['duration_s'], cohorts[0]['damage_total']
    if any(c['duration_s'] != duration or c['damage_total'] != total for c in cohorts):
        raise ValueError('本切片只支持每批具有相同持续时间和期望伤害的独立 application')
    unit = next((u for u in result['application_units'] if u.get('scope') == 'ailment'), None)
    if unit is None:return document, metadata
    eid = unit['component_id']
    clock_id = 'application-clock:' + unit['application_id']
    document['effects'][eid] = dict(name='Ignite · 连续期望伤害', kind='periodic', owner_scope='target',
                                    duration_s=duration, instance_policy='coexist', ticks=[], rate_per_s=total/duration)
    document['effects'][clock_id] = dict(name='Ignite · 施加周期', kind='periodic', owner_scope='target',
        duration_s=single['cast']['black_hole_duration_s'], instance_policy='coexist', ticks=[],
        applications=[dict(effect_id=eid, offset_s=c['roll_offset_s']) for c in cohorts])
    sid=result['subject']['main_ability_id']
    document['skills'][sid]['applications'].append(dict(effect_id=clock_id, trigger='activation'))
    document['skills'][sid]['name']='Black Hole'
    document['name']='真实试接 · Black Hole（固定状态，本体＋连续点燃）'
    metadata.update(scope='body_and_continuous_application', exclusions=[])
    metadata['components'].append(dict(effect_id=eid,component_id=eid,application_id=unit['application_id'],
        scope=unit['scope'],amount_state='fully_evaluated_expected_cohort',
        expected_stacks_per_application=cohorts[0]['stacks'], continuous_source='report_details.single_cast.ignition.cohorts'))
    return document, metadata

"""Project the shared Flame Reave hit evaluator onto the time axis."""
from .bindings import SkillBinding, SkillSnapshot


def supports_flame_reave(result):
    details = result.get('report_details', {})
    return bool(details.get('hits_per_cast') and details.get('components') and not details.get('ailments'))


def bind_flame_reave(plan, result, timing):
    sid = result['subject']['main_ability_id']
    execution = plan['execution']['execution_v1']
    skill = execution['parameters']['skill']
    components = result['report_details']['components']
    weights = components[0]['damage_weights']
    if any(c['damage_weights'] != weights for c in components):
        raise ValueError('当前 Flame Reave 命中组件的段数不一致，尚未接入时间轴')
    if execution['frequency'].get('every_nth_hit') or execution.get('applications'):
        raise ValueError('当前 Flame Reave 变体包含尚未绑定的命中触发或异常')
    if not timing or timing['action']['kind'] != 'attack':
        raise ValueError('时序注册表没有匹配的 Flame Reave 攻击资料')
    if abs(timing['action']['base_rate_per_s'] - skill['base_attack_rate']) > 1e-9:
        raise ValueError('Flame Reave 的冻结计划与时序注册表基础攻速不同')
    base_cd = skill['cooldown_s']
    definition = dict(name='Flame Reave', instant=False, base_action_s=1/skill['base_attack_rate'],
        action_speed_stat='attack_speed_multiplier', activation_delay_s=0, applications=[],
        damage=dict(kind='hit', base=0, hits=[dict(offset_s=0, weight=w) for w in weights]))
    if base_cd:
        definition['cooldown'] = dict(base_s=base_cd, start='start')

    def evaluate(context):
        details = context['result']['report_details']
        evaluated_timing = details['hit_timing']
        return SkillSnapshot(action_s=evaluated_timing['action_s'], recovery_s=evaluated_timing['cooldown_s'],
            hit_amount=sum(c['damage'] for c in details['components']))

    assumptions = ['Flame Reave 各段暂在动作完成时同刻结算。',
        'Reflash 冷却从开始释放起算。',
        '未绑定的目标条件、Firebrand 与 Blade Weaving 层数沿用条件窗口。']
    binding = SkillBinding(sid, definition, {}, evaluate, damage_supported=True,
        source=dict(adapter_id='le-fr-hit-v1', plan_sha256=result['plan_sha256'],
            skill_ref=timing['stable_id'], component_ids=[c['component_id'] for c in components],
            assumptions=assumptions,
            evidence=['docs/evidence/timeline-flame-reave-20261125.zh-CN.md']))
    template = dict(version='skilltimeline-input-v1', name='BD 时间轴 · Flame Reave',
        settings=dict(stop_cast_s=30, observe_until_s=30, dps_window_s=1, sample_step_s=.1),
        initial=dict(stats={}, buffs=[]), tracks=[dict(skill_id=sid, manual_times_s=[], auto=dict(mode='fastest'))],
        output_skill_ids=[sid])
    return template, binding

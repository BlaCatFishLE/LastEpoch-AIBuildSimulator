"""Explicit current adapter selection; no data availability implies runtime support."""
from .bindings import BoundSkills
from .le_bh import bind_black_hole
from .le_fr import bind_flame_reave, supports_flame_reave
from .le_support import bind_support


def supports_result(result):
    if result.get('schema') != 'le-dps-result-v6':
        return False
    sid = result.get('subject', {}).get('main_ability_id')
    details = result.get('report_details', {})
    return (sid == 'bh2' and bool((details.get('single_cast') or {}).get('ignition'))
            or sid == 'fr11mv' and supports_flame_reave(result))


def bind_primary(plan, result, timing):
    sid = result['subject']['main_ability_id']
    if sid == 'bh2':
        return bind_black_hole(plan, result)
    if sid == 'fr11mv':
        return bind_flame_reave(plan, result, timing.get(sid))
    raise ValueError('当前主技能尚未接入时间轴：'+sid)


def bind_build(plan, result, controls, auxiliary_profiles, *, timing=None, secondary=()):
    timing = timing or {}
    template, primary = bind_primary(plan, result, timing)
    secondary_bindings = [bind_primary(other_plan, other_result, timing)[1] for other_plan, other_result in secondary]
    bound = BoundSkills(primary.skill_id, [primary, *secondary_bindings,
        *(bind_support(p, controls) for p in auxiliary_profiles)])
    for profile in auxiliary_profiles:
        if profile.get('auto_on_ready'):
            template['tracks'].append(dict(skill_id=profile['skill_id'], manual_times_s=[], auto=dict(mode='on_ready')))
    return bound.attach(template), bound

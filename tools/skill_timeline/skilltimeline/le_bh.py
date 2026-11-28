"""Current BH result projection; all BH-specific report fields stay here."""
from copy import deepcopy

from .bindings import SkillBinding, SkillSnapshot
from .le_periodic import build_full_input


def bind_black_hole(plan, result):
    template, source = build_full_input(plan, result, stop_s=30, observe_s=42)
    sid = result['subject']['main_ability_id']
    definitions = deepcopy(template['effects'])

    def evaluate(context):
        value = context['result']
        details = value['report_details']
        single = details['single_cast']
        effects = deepcopy(definitions)
        for component in single['components']:
            effects[component['component_id']].update(duration_s=component['duration_s'],
                ticks=[dict(offset_s=t['offset_s'], base=t['damage']) for t in component['ticks']])
        unit = next((u for u in value['application_units'] if u.get('scope') == 'ailment'), None)
        cohorts = single['ignition']['cohorts']
        if cohorts and unit:
            effects[unit['component_id']].update(duration_s=cohorts[0]['duration_s'],
                rate_per_s=cohorts[0]['damage_total']/cohorts[0]['duration_s'])
            effects['application-clock:'+unit['application_id']].update(
                duration_s=single['cast']['black_hole_duration_s'],
                applications=[dict(effect_id=unit['component_id'], offset_s=c['roll_offset_s']) for c in cohorts])
        for effect in effects.values():
            if effect['kind'] == 'periodic':
                effect['amount_state'] = 'fully_evaluated'
        return SkillSnapshot(action_s=details['cast']['cast_time_s'],
            recovery_s=details['cooldown']['effective_recharge_s'], effects=effects)

    binding = SkillBinding(skill_id=sid, definition=template['skills'][sid], effects=definitions,
        evaluate=evaluate, source=dict(adapter_id='le-bh-periodic-v1', binding=source),
        damage_supported=True, consumes_next_cast=True)
    return template, binding

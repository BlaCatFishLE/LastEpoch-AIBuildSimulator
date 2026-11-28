"""Boundary tests for normalized bindings; no new real skill is enabled."""
from copy import deepcopy
import json
import unittest

from skilltimeline import simulate
from skilltimeline.bindings import BoundSkills, SkillBinding, SkillSnapshot
from skilltimeline.le_bindings import bind_build
from test_stage1 import one
from test_stage2 import buff


class Provider:
    def __init__(self, bound): self.bound = bound
    def stats_at(self, stats, buffs):
        self.snapshots = self.bound.evaluate(stats)
        return stats
    def action_at(self, sid, skill, stats): return self.snapshots[sid].action_s
    def recovery_at(self, sid, base, stats):
        value = self.snapshots[sid].recovery_s
        return base if value is None else value
    def effect_at(self, eid, stats): return self.bound.effect_at(eid, self.snapshots)
    def hit_at(self, sid, stats): return self.snapshots[sid].hit_amount


def binding(document, evaluate, *, damage=True):
    return SkillBinding('main', deepcopy(document['skills']['main']), deepcopy(document.get('effects', {})),
        evaluate, source={'source_ref': 'synthetic:binding-boundary'}, damage_supported=damage)


class BindingTests(unittest.TestCase):
    def test_assembly_keeps_roles_and_sources_without_mutating_inputs(self):
        d = one()
        main = binding(d, lambda _: SkillSnapshot(0))
        aux = SkillBinding('support', {'name': '辅助'}, {}, lambda _: SkillSnapshot(.3),
            {'node_ref': 'synthetic:node'}, damage_supported=False,
            control_effects=[{'control': 'power'}])
        bound = BoundSkills('main', [main, aux])
        document = bound.attach(d)
        document['skills']['main']['damage']['base'] = 999
        self.assertEqual(main.definition['damage']['base'], 100)
        self.assertEqual(bound.controls_for({'support'}), {'power'})
        self.assertEqual(bound.evaluate({})['support'].action_s, .3)
        metadata = bound.metadata()
        self.assertEqual([s['damage_supported'] for s in metadata['skills']], [True, False])
        self.assertEqual(metadata['skills'][1]['source'], aux.source)
        json.dumps(metadata)

    def test_action_is_locked_but_resource_progress_uses_updated_snapshot(self):
        d = one(times=(), action=2, stop=9, observe=12)
        d['skills']['main']['charges'] = dict(max=1, initial=1, recovery_s=10,
            recovery_start='start', recovery_mode='sequential')
        d['tracks'][0]['auto'] = dict(mode='fastest')
        d['effects'] = {'speed': buff(duration=20, stat='cooldown_recovery', value=1)}
        d['state_windows'] = [dict(effect_id='speed', start_s=2)]
        bound = BoundSkills('main', [binding(d, lambda s: SkillSnapshot(
            2/(1+s['cooldown_recovery']), 10/(1+s['cooldown_recovery'])))])
        r = simulate(bound.attach(d), provider=Provider(bound))
        self.assertEqual([(c['start_s'], c['action_end_s']) for c in r['casts']], [(0, 2), (6, 7)])
        adjust = next(e for e in r['state_events'] if e['kind'] == 'charge_adjust')
        self.assertEqual((adjust['progress'], adjust['remaining_s']), (.2, 4))

    def test_periodic_effects_keep_their_own_activation_snapshot(self):
        d = one(times=(0, 2), stop=3, observe=6)
        d['skills']['main'].pop('damage')
        periodic = dict(name='实例', kind='periodic', owner_scope='target', duration_s=3,
            instance_policy='coexist', ticks=[dict(offset_s=0, base=10), dict(offset_s=2, base=10)])
        d['effects'] = {'body': periodic, 'power': buff(duration=4, stat='cooldown_recovery', value=1)}
        d['skills']['main']['applications'] = [dict(effect_id='body', trigger='activation')]
        d['state_windows'] = [dict(effect_id='power', start_s=1)]
        def evaluate(s):
            effect = deepcopy(periodic)
            effect['ticks'] = [dict(offset_s=t, base=10*(1+s['cooldown_recovery'])) for t in (0, 2)]
            return SkillSnapshot(0, effects={'body': effect})
        bound = BoundSkills('main', [binding(d, evaluate)])
        r = simulate(bound.attach(d), provider=Provider(bound))
        self.assertEqual([(e['t'], e['amount']) for e in r['damage_events']], [(0, 10), (2, 10), (2, 20), (4, 20)])
        json.dumps(r)  # Adapter objects and callbacks must stay out of result snapshots.

    def test_final_hit_amount_is_evaluated_at_hit_and_not_multiplied_again(self):
        d = one(times=(0, 2), stop=3, observe=4)
        d['skills']['main']['damage']['offset_s'] = .5
        d['effects'] = {'power': buff(duration=2, stat='damage_increased', value=2)}
        d['state_windows'] = [dict(effect_id='power', start_s=1)]
        bound = BoundSkills('main', [binding(d, lambda s: SkillSnapshot(0,
            hit_amount=250 if s['damage_increased'] else 100))])
        r = simulate(bound.attach(d), provider=Provider(bound))
        self.assertEqual([(e['t'], e['amount']) for e in r['damage_events']], [(.5, 100), (2.5, 250)])

    def test_auto_repeat_guard_uses_bound_resource_duration(self):
        d = one(times=(), stop=5, observe=6)
        d['skills']['main']['cooldown'] = dict(base_s=0, start='start')
        d['tracks'][0]['auto'] = dict(mode='fastest')
        bound = BoundSkills('main', [binding(d, lambda _: SkillSnapshot(0, recovery_s=2))])
        r = simulate(bound.attach(d), provider=Provider(bound))
        self.assertEqual([c['start_s'] for c in r['casts']], [0, 2, 4])

    def test_final_periodic_and_continuous_amounts_are_not_multiplied_again(self):
        for continuous in (False, True):
            with self.subTest(continuous=continuous):
                d = one(times=(0,), stop=1, observe=3)
                d['skills']['main'].pop('damage')
                effect = dict(name='已求值持续效果', kind='periodic', owner_scope='target', duration_s=2,
                    instance_policy='coexist', ticks=[], amount_state='fully_evaluated')
                if continuous: effect['rate_per_s'] = 7
                else: effect['ticks'] = [dict(offset_s=0, base=7), dict(offset_s=1, base=7)]
                d['effects'] = {'body': effect}
                d['skills']['main']['applications'] = [dict(effect_id='body', trigger='activation')]
                d['initial']['stats'] = {'damage_flat': 99, 'damage_increased': 2, 'damage_multiplier': 4}
                bound = BoundSkills('main', [binding(d, lambda _: SkillSnapshot(0, effects={'body': effect}))])
                r = simulate(bound.attach(d), provider=Provider(bound))
                self.assertEqual(r['summary']['observed_damage'], 14)

    def test_data_alone_does_not_enable_an_unregistered_main_skill(self):
        with self.assertRaisesRegex(ValueError, '尚未接入.*future-skill'):
            bind_build({}, {'subject': {'main_ability_id': 'future-skill'}}, {}, [])

    def test_unbound_synthetic_documents_keep_the_existing_damage_path(self):
        self.assertEqual(simulate(one())['summary']['observed_damage'], 100)

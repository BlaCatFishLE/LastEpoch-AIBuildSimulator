from copy import deepcopy
import json
import subprocess
import sys
import unittest

from skilltimeline import InputError, simulate
from test_stage1 import ROOT, fixture, one
from test_stage2 import buff


def periodic(duration=4, offsets=(0, 1, 2, 3), base=100, **options):
    d = dict(name='合成持续实例', kind='periodic', duration_s=duration, owner_scope='target',
             instance_policy='replace', ticks=[dict(offset_s=t, base=base) for t in offsets])
    d.update(options)
    return d


def scene(times=(0,), definition=None, stop=4, observe=10):
    d = one(times=times, stop=stop, observe=observe)
    d['skills']['main'].pop('damage')
    d['skills']['main']['applications'] = [dict(effect_id='field', trigger='activation')]
    d['effects'] = {'field': definition or periodic()}
    return d


def add_power(d, remaining=None, times=()):
    d['effects']['power'] = buff(10)
    if remaining is not None:
        d['initial']['buffs'] = [dict(effect_id='power', remaining_s=remaining, stacks=1)]
    support = deepcopy(one()['skills']['main'])
    support.pop('damage')
    support['applications'] = [dict(effect_id='power', trigger='activation')]
    d['skills']['support'] = support
    d['tracks'].append(dict(skill_id='support', manual_times_s=list(times)))
    return d


def field_hits(result, eid='field'):
    return [h for h in result['damage_events'] if h.get('effect_id') == eid]


class Stage3Tests(unittest.TestCase):
    def test_phase0_golden_snapshot_replacement(self):
        result = simulate(fixture('05-periodic-snapshot'))
        expected = json.loads((ROOT/'examples/phase0/05-periodic-snapshot.expected.json').read_text(encoding='utf-8'))
        self.assertEqual([[e['t'], e['amount']] for e in result['damage_events']], expected['damage'])
        self.assertEqual(result['summary']['observed_damage'], 1000)
        self.assertEqual(result['summary']['stop_window_damage'], 800)

    def test_snapshot_survives_buff_expiry(self):
        result = simulate(add_power(scene(), remaining=1))
        self.assertEqual([h['amount'] for h in field_hits(result)], [200]*4)

    def test_new_instances_snapshot_current_state(self):
        d = add_power(scene(times=(0, 2), definition=periodic(instance_policy='coexist')), remaining=1)
        result = simulate(d)
        for h in field_hits(result):
            self.assertEqual(h['amount'], 200 if h['cast_id'] == 'cast-1' else 100)
        self.assertEqual(result['summary']['observed_damage'], 1200)

    def test_snapshot_is_at_activation_not_cast_start(self):
        d = add_power(scene(stop=3), remaining=1)
        d['skills']['main'].update(instant=False, base_action_s=2)
        self.assertEqual([h['amount'] for h in field_hits(simulate(d))], [100]*4)

    def test_activation_on_buff_expiry_uses_old_buff(self):
        d = add_power(scene(), remaining=1)
        d['skills']['main']['activation_delay_s'] = 1
        self.assertEqual([h['amount'] for h in field_hits(simulate(d))], [200]*4)

    def test_same_time_new_buff_cannot_change_first_or_later_ticks(self):
        result = simulate(add_power(scene(), times=(0,)))
        self.assertEqual([h['amount'] for h in field_hits(result)], [100]*4)

    def test_replace_keeps_same_time_old_hit_cancels_future(self):
        result = simulate(scene(times=(0, 1)))
        self.assertEqual([h['t'] for h in field_hits(result)], [0, 1, 1, 2, 3, 4])
        self.assertEqual([h['t'] for h in field_hits(result) if h['cast_id'] == 'cast-1'], [0, 1])

    def test_replacement_waits_for_new_activation(self):
        d = scene(times=(0, 2))
        d['skills']['main']['activation_delay_s'] = 1
        result = simulate(d)
        self.assertEqual([h['t'] for h in field_hits(result) if h['cast_id'] == 'cast-1'], [1, 2, 3])
        self.assertEqual([h['t'] for h in field_hits(result) if h['cast_id'] == 'cast-2'], [3, 4, 5, 6])

    def test_coexistence_explicit(self):
        result = simulate(scene(times=(0, 1), definition=periodic(instance_policy='coexist')))
        self.assertEqual(result['summary']['observed_damage'], 800)
        self.assertEqual(len([e for e in result['effect_events'] if e['kind'] == 'expire']), 2)

    def test_two_same_time_replacements_both_hit_then_last_survives(self):
        result = simulate(scene(times=(0, 0)))
        self.assertEqual(result['summary']['observed_damage'], 500)
        self.assertEqual([h['t'] for h in field_hits(result) if h['cast_id'] == 'cast-1'], [0])

    def test_no_implicit_first_or_tail_tick(self):
        result = simulate(scene(definition=periodic(duration=4, offsets=(1, 2))))
        self.assertEqual([h['t'] for h in field_hits(result)], [1, 2])
        self.assertEqual(result['summary']['observed_damage'], 200)

    def test_tail_observation_and_remaining_instances(self):
        d = scene(stop=.5, observe=1)
        short = simulate(d)
        self.assertEqual(short['summary']['stop_window_damage'], 100)
        self.assertEqual(short['summary']['observed_damage'], 200)
        self.assertEqual(short['remaining_effects'][0]['remaining_s'], 3)
        d['settings']['observe_until_s'] = 5
        self.assertEqual(simulate(d)['summary']['observed_damage'], 400)
        self.assertEqual(simulate(d)['remaining_effects'], [])

    def test_tick_at_observation_endpoint_counts(self):
        result = simulate(scene(stop=2, observe=3))
        self.assertEqual(result['summary']['observed_damage'], 400)
        self.assertEqual(result['remaining_effects'][0]['remaining_s'], 1)

    def test_dot_snapshots_at_each_application_not_parent_snapshot(self):
        d = add_power(scene(definition=periodic(offsets=(0, 2), base=10)), remaining=1)
        d['effects']['field']['on_hit_applications'] = [dict(effect_id='ignite')]
        d['effects']['ignite'] = periodic(3, (1, 2), 5, instance_policy='coexist')
        result = simulate(d)
        self.assertEqual([h['amount'] for h in field_hits(result)], [20, 20])
        self.assertEqual([h['amount'] for h in field_hits(result, 'ignite')], [10, 10, 5, 5])
        self.assertEqual(result['summary']['by_effect'], {'field': 40, 'ignite': 30})

    def test_dot_survives_parent_replacement_unless_explicitly_linked(self):
        for linked, expected in [(False, 20), (True, 15)]:
            with self.subTest(linked=linked):
                d = scene(times=(0, 1), definition=periodic(offsets=(0,), base=10))
                d['effects']['field']['on_hit_applications'] = [dict(effect_id='ignite')]
                d['effects']['ignite'] = periodic(3, (1, 2), 5, instance_policy='coexist', remove_with_parent=linked)
                result = simulate(d)
                self.assertEqual(result['summary']['by_effect']['ignite'], expected)

    def test_dot_is_applied_from_direct_hit(self):
        d = one(times=(0,), observe=10)
        d['skills']['main']['applications'] = [dict(effect_id='ignite', trigger='hit')]
        d['effects'] = dict(ignite=periodic(3, (1, 2), 5))
        result = simulate(d)
        self.assertEqual(result['summary']['by_component'], dict(hit=100, periodic=10))
        self.assertEqual(result['summary']['by_cast']['cast-1']['damage'], 110)

    def test_dot_zero_offset_is_in_hit_phase_before_new_buff(self):
        d = add_power(scene(definition=periodic(offsets=(0,), base=10)), remaining=0)
        d['effects']['field']['on_hit_applications'] = [dict(effect_id='ignite')]
        d['effects']['ignite'] = periodic(2, (0, 1), 5)
        self.assertEqual([h['amount'] for h in field_hits(simulate(d), 'ignite')], [10, 10])

    def test_independent_dot_layers_expire_individually(self):
        d = scene(times=(0, 1), definition=periodic(3, (0, 1, 2), instance_policy='stack',
                  max_stacks=3, expiry='independent', at_cap='ignore'))
        result = simulate(d)
        self.assertEqual(result['summary']['observed_damage'], 600)
        self.assertEqual([e['t'] for e in result['effect_events'] if e['kind'] == 'expire'], [3, 4])

    def test_same_time_stack_cap_is_respected_before_commit(self):
        d = scene(times=(0, 0, 0), definition=periodic(instance_policy='stack', max_stacks=2,
                  expiry='independent', at_cap='ignore'))
        result = simulate(d)
        self.assertEqual(result['summary']['observed_damage'], 800)
        self.assertEqual(len([e for e in result['effect_events'] if e['kind'] == 'apply']), 2)

    def test_at_cap_refresh_keeps_old_snapshot_and_restarts_explicit_ticks(self):
        d = add_power(scene(times=(0, 2), definition=periodic(3, (0, 1), instance_policy='stack',
                  max_stacks=1, expiry='independent', at_cap='refresh_oldest')), remaining=1)
        result = simulate(d)
        self.assertEqual([h['amount'] for h in field_hits(result)], [200, 200, 200, 200])
        self.assertEqual([h['t'] for h in field_hits(result)], [0, 1, 2, 3])

    def test_shared_expiry_refreshes_existing_layers_without_resnapshot(self):
        d = add_power(scene(times=(0, 1), definition=periodic(3, (0, 1, 2), instance_policy='stack',
                  max_stacks=3, expiry='shared', at_cap='refresh_all')), remaining=.5)
        result = simulate(d)
        self.assertEqual(sorted(e['t'] for e in result['effect_events'] if e['kind'] == 'expire' and e['effect_id'] == 'field'), [4, 4])
        self.assertEqual(result['summary']['observed_damage'], 1300)

    def test_stack_refresh_none_leaves_old_schedule_unchanged(self):
        d = scene(times=(0, 1), definition=periodic(instance_policy='stack', max_stacks=1,
                  expiry='independent', at_cap='refresh_all', refresh='none'))
        self.assertEqual(simulate(d)['summary']['observed_damage'], 400)

    def test_linked_dot_capacity_is_freed_when_parent_is_replaced(self):
        for times, expected in [((0, 1), 15), ((0, 0), 10)]:
            with self.subTest(times=times):
                d = scene(times=times, definition=periodic(offsets=(0,), base=10))
                d['effects']['field']['on_hit_applications'] = [dict(effect_id='ignite')]
                d['effects']['ignite'] = periodic(3, (1, 2), 5, instance_policy='stack', max_stacks=1,
                    expiry='independent', at_cap='ignore', remove_with_parent=True)
                result = simulate(d)
                self.assertEqual(result['summary']['by_effect']['ignite'], expected)

    def test_every_damage_instance_has_lifecycle_record_even_when_cancelled_same_time(self):
        d = scene(times=(0, 0), definition=periodic(offsets=(0,), base=10))
        d['effects']['field']['on_hit_applications'] = [dict(effect_id='ignite')]
        d['effects']['ignite'] = periodic(3, (0, 1), 5, instance_policy='coexist', remove_with_parent=True)
        result = simulate(d)
        applied = {e['instance_id'] for e in result['effect_events'] if e['kind'] == 'apply'}
        self.assertTrue(all(h['instance_id'] in applied for h in result['damage_events']))
        self.assertEqual(result['summary']['by_effect']['ignite'], 15)

    def test_linked_dot_capacity_freed_at_parent_natural_expiry(self):
        d = scene(times=(0, 4), stop=5, definition=periodic(offsets=(0,), base=10))
        d['effects']['field']['on_hit_applications'] = [dict(effect_id='ignite')]
        d['effects']['ignite'] = periodic(6, (1, 5), 5, instance_policy='stack', max_stacks=1,
            expiry='independent', at_cap='ignore', remove_with_parent=True)
        result = simulate(d)
        self.assertEqual([h['t'] for h in field_hits(result, 'ignite')], [1, 5])
        self.assertEqual(result['summary']['observed_damage'], 30)

    def test_excluded_source_still_triggers_buff(self):
        d = add_power(scene(definition=periodic(offsets=(0,), base=10)))
        d['effects']['field']['on_hit_applications'] = [dict(effect_id='power')]
        d['output_skill_ids'] = ['support']
        result = simulate(d)
        self.assertEqual(result['summary']['observed_damage'], 0)
        self.assertTrue(any(e['effect_id'] == 'power' for e in result['effect_events']))

    def test_unsorted_offsets_are_chronological_and_sampling_independent(self):
        d = scene(definition=periodic(offsets=(2, 0, 1)))
        before = deepcopy(d)
        first = simulate(d)
        self.assertEqual([h['t'] for h in field_hits(first)], [0, 1, 2])
        self.assertEqual(d, before)
        d['settings'].update(sample_step_s=.17, dps_window_s=2)
        self.assertEqual(first['damage_events'], simulate(d)['damage_events'])
        self.assertEqual(first['effect_events'], simulate(d)['effect_events'])

    def test_invalid_periodic_data_and_cycle(self):
        for key, value in [('duration_s', 0), ('ticks', [dict(offset_s=4, base=100)]),
                           ('ticks', [dict(offset_s=-1, base=100)]), ('refresh', 'extend')]:
            with self.subTest(key=key), self.assertRaises(InputError):
                d = scene()
                d['effects']['field'][key] = value
                simulate(d)
        d = scene()
        d['effects']['field']['on_hit_applications'] = [dict(effect_id='field')]
        with self.assertRaisesRegex(InputError, 'on_hit_applications'):
            simulate(d)

    def test_cli_periodic_case(self):
        run = subprocess.run([sys.executable, '-m', 'skilltimeline', str(ROOT/'examples/phase0/05-periodic-snapshot.input.json')], cwd=ROOT, capture_output=True, encoding='utf-8')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)['summary']['observed_damage'], 1000)


if __name__ == '__main__':
    unittest.main()

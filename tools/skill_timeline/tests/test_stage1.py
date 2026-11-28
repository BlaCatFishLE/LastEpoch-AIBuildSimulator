from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from skilltimeline import InputError, simulate

ROOT = Path(__file__).resolve().parents[1]


def fixture(key):
    return json.loads((ROOT / 'examples/phase0' / (key + '.input.json')).read_text(encoding='utf-8'))


def one(times=(0,), action=0, stop=4, observe=10):
    d = fixture('01-manual-hit')
    d['settings'].update(stop_cast_s=stop, observe_until_s=observe)
    sk = d['skills']['main']
    sk.update(instant=action == 0, base_action_s=action)
    d['tracks'][0]['manual_times_s'] = list(times)
    return d


class Stage1Tests(unittest.TestCase):
    def test_phase0_golden_scenarios(self):
        for name in ('01-manual-hit', '02-manual-conflict', '08-charge-forced'):
            with self.subTest(name=name):
                actual = simulate(fixture(name))
                expected = json.loads((ROOT/'examples/phase0'/f'{name}.expected.json').read_text(encoding='utf-8'))
                self.assertEqual([[e['t'], e['amount']] for e in actual['damage_events']], expected['damage'])
                starts = {sid: [c['start_s'] for c in actual['casts'] if c['skill_id'] == sid]
                          for sid in expected['cast_starts_s']}
                self.assertEqual(starts, expected['cast_starts_s'])
                self.assertEqual(actual['summary']['observed_damage'], expected['observed_damage'])
                if 'curves' in expected:
                    self.assertEqual(actual['curves'], expected['curves'])
                for forced in expected.get('forced_casts', []):
                    cast = next(c for c in actual['casts'] if c['start_s'] == forced['start_s'])
                    self.assertTrue(cast['forced'])
                    self.assertEqual(cast['conflicts'], forced['conflicts'])
                for checkpoint in expected.get('charge_checkpoints', []):
                    events = [e for e in actual['state_events'] if e['t'] == checkpoint['t'] and 'charges' in e]
                    self.assertEqual(events[-1]['charges'], checkpoint['after'])

    def test_full_output_example(self):
        expected = json.loads((ROOT/'examples/phase0/01-manual-hit.result.example.json').read_text(encoding='utf-8'))
        self.assertEqual(simulate(fixture('01-manual-hit')), expected)

    def test_instant_is_parallel_and_does_not_shorten_busy_interval(self):
        d = one(times=(0, 1), action=2)
        d['skills']['instant'] = deepcopy(one()['skills']['main'])
        d['tracks'].append(dict(skill_id='instant', manual_times_s=[.5, 1]))
        result = simulate(d)
        instant = [c for c in result['casts'] if c['skill_id'] == 'instant']
        self.assertTrue(all(not c['forced'] for c in instant))
        self.assertEqual(result['casts'][2]['conflicts'], ['action_busy'])

    def test_overlapping_actions_use_union(self):
        d = one(times=(0,), action=5, stop=6)
        d['skills']['short'] = deepcopy(d['skills']['main'])
        d['skills']['short']['base_action_s'] = 1
        d['tracks'].append(dict(skill_id='short', manual_times_s=[1, 3, 5]))
        casts = simulate(d)['casts']
        self.assertEqual([c['forced'] for c in casts], [False, True, True, False])

    def test_stale_cooldown_timer_does_not_end_new_cooldown(self):
        d = one(times=(0, 1, 5, 6), stop=7, observe=12)
        d['skills']['main']['cooldown'] = dict(base_s=5, start='start')
        result = simulate(d)
        self.assertEqual([c['conflicts'] for c in result['casts']], [[], ['cooldown'], ['cooldown'], ['cooldown']])
        ready = [e['t'] for e in result['state_events'] if e['kind'] == 'cooldown_ready']
        self.assertEqual(ready, [11])

    def test_cooldown_activation_and_pending(self):
        d = one(times=(0, .5, 7.5), action=1, stop=8, observe=15)
        d['skills']['main'].update(activation_delay_s=1, cooldown=dict(base_s=5, start='activation'))
        casts = simulate(d)['casts']
        self.assertEqual(casts[1]['conflicts'], ['action_busy', 'cooldown'])
        self.assertEqual(casts[2]['conflicts'], [])
        self.assertEqual(casts[1]['activation_s'], 2.5)

    def test_cooldown_boundary_ready_before_start(self):
        d = one(times=(0, 1, 2))
        d['skills']['main']['cooldown'] = dict(base_s=1, start='start')
        self.assertTrue(all(not c['forced'] for c in simulate(d)['casts']))

    def test_parallel_charges_recover_independently(self):
        d = fixture('08-charge-forced')
        d['skills']['main']['charges']['recovery_mode'] = 'parallel'
        result = simulate(d)
        self.assertEqual([(e['t'], e['charges']) for e in result['state_events'] if e['kind'] == 'charge_ready'], [(5, 1), (6, 2)])

    def test_charge_activation_start_and_initial_deficit(self):
        d = fixture('08-charge-forced')
        d['skills']['main'].update(instant=False, base_action_s=2)
        d['skills']['main']['charges'].update(initial=1, recovery_start='activation')
        d['tracks'][0]['manual_times_s'] = [0, 1]
        result = simulate(d)
        self.assertEqual([(e['t'], e['charges']) for e in result['state_events'] if e['kind'] == 'charge_ready'], [(5, 1), (10, 2)])
        self.assertIn('no_charge', result['casts'][1]['conflicts'])

    def test_parallel_activation_start(self):
        d = fixture('08-charge-forced')
        d['skills']['main'].update(instant=False, base_action_s=2)
        d['skills']['main']['charges'].update(recovery_start='activation', recovery_mode='parallel')
        result = simulate(d)
        self.assertEqual([(e['t'], e['charges']) for e in result['state_events'] if e['kind'] == 'charge_ready'], [(7, 1), (8, 2)])

    def test_zero_recovery_and_zero_cooldown(self):
        d = fixture('08-charge-forced')
        d['skills']['main']['charges']['recovery_s'] = 0
        d['tracks'][0]['manual_times_s'] = [0, 0, 0]
        self.assertTrue(all(not c['forced'] for c in simulate(d)['casts']))
        d = one(times=(0, 0, 0))
        d['skills']['main']['cooldown'] = dict(base_s=0, start='start')
        self.assertTrue(all(not c['forced'] for c in simulate(d)['casts']))

    def test_same_time_order_preserves_track_and_array_order(self):
        d = one(times=(0, 0))
        d['skills']['other'] = deepcopy(d['skills']['main'])
        d['tracks'].append(dict(skill_id='other', manual_times_s=[0]))
        result = simulate(d)
        self.assertEqual([c['skill_id'] for c in result['casts']], ['main', 'main', 'other'])
        self.assertEqual([e['cast_id'] for e in result['damage_events']], ['cast-1', 'cast-2'])

    def test_static_damage_and_speed_modifiers(self):
        d = one(action=2)
        d['initial']['stats'] = dict(cast_speed_multiplier=2, damage_flat=20, damage_increased=.5, damage_multiplier=2)
        result = simulate(d)
        self.assertEqual(result['damage_events'][0]['t'], 1)
        self.assertEqual(result['damage_events'][0]['amount'], 360)

    def test_attack_speed_selected_explicitly(self):
        d = one(action=2)
        d['skills']['main']['action_speed_stat'] = 'attack_speed_multiplier'
        d['initial']['stats'] = dict(attack_speed_multiplier=4, cast_speed_multiplier=2)
        self.assertEqual(simulate(d)['casts'][0]['action_end_s'], .5)

    def test_static_cooldown_formula(self):
        d = one(times=(0, 2))
        d['skills']['main']['cooldown'] = dict(base_s=10, start='start')
        d['initial']['stats'] = dict(cooldown_reduction=.2, cooldown_recovery=3)
        self.assertFalse(simulate(d)['casts'][1]['forced'])

    def test_delays_do_not_extend_action_occupancy(self):
        d = one(times=(0, 1), action=1, observe=5)
        d['skills']['main']['activation_delay_s'] = 1
        d['skills']['main']['damage']['offset_s'] = .5
        result = simulate(d)
        self.assertFalse(result['casts'][1]['forced'])
        self.assertEqual([e['t'] for e in result['damage_events']], [2.5, 3.5])

    def test_observation_includes_endpoint_not_future_damage(self):
        d = one(times=(0, 1), action=2, stop=2, observe=2)
        result = simulate(d)
        self.assertEqual(result['summary']['observed_damage'], 100)
        self.assertEqual([c['activated'] for c in result['casts']], [True, False])

    def test_stop_boundary_rejected_with_field(self):
        d = one(times=(4,))
        with self.assertRaisesRegex(InputError, r'tracks\[0\].manual_times_s\[0\]'):
            simulate(d)

    def test_zero_duration_scene(self):
        d = one(times=(), stop=0, observe=0)
        result = simulate(d)
        self.assertIsNone(result['summary']['observed_average_dps'])
        self.assertEqual(result['curves']['sample_times_s'], [0])

    def test_damage_zero_exits_sliding_window(self):
        result = simulate(one(stop=2, observe=2))
        self.assertEqual(result['curves']['rolling_dps'], [100, 0, 0])

    def test_sampling_is_independent_and_appends_endpoint(self):
        d = one(times=(0, .35), observe=1.1, stop=1)
        coarse = simulate(d)
        d['settings'].update(sample_step_s=.2, dps_window_s=.3)
        fine = simulate(d)
        self.assertEqual(coarse['damage_events'], fine['damage_events'])
        self.assertEqual(coarse['summary'], fine['summary'])
        self.assertEqual(fine['curves']['sample_times_s'][-1], 1.1)

    def test_input_is_unchanged_and_results_repeat(self):
        d = fixture('08-charge-forced')
        saved = deepcopy(d)
        self.assertEqual(simulate(d), simulate(d))
        self.assertEqual(d, saved)

    def test_invalid_auto_mode_fails_explicitly(self):
        for key in ('06-fixed-interval', '07-maintain-buff'):
            with self.subTest(key=key), self.assertRaises(InputError):
                d = fixture(key)
                d['tracks'][0]['auto']['mode'] = 'unknown'
                simulate(d)

    def test_bad_fields_and_nonfinite_values(self):
        cases = [(('settings', 'sample_step_s'), 0), (('settings', 'observe_until_s'), -1),
                 (('initial', 'stats', 'cast_speed_multiplier'), 0),
                 (('initial', 'stats', 'damage_flat'), float('nan')),
                 (('skills', 'main', 'damage', 'base'), float('inf')),
                 (('skills', 'main', 'instant'), 1)]
        for path, value in cases:
            with self.subTest(path=path):
                d = one()
                node = d
                for part in path[:-1]:
                    node = node[part]
                node[path[-1]] = value
                with self.assertRaises(InputError) as ctx:
                    simulate(d)
                self.assertEqual(ctx.exception.field, '.'.join(path))

    def test_invalid_charge_definitions(self):
        for change in (dict(initial=3), dict(max=0), dict(initial=True), dict(recovery_mode='unknown')):
            with self.subTest(change=change):
                d = fixture('08-charge-forced')
                d['skills']['main']['charges'].update(change)
                with self.assertRaises(InputError):
                    simulate(d)

    def test_decimal_boundary_does_not_create_false_conflict(self):
        d = one(times=(.1, .3))
        d['skills']['main']['cooldown'] = dict(base_s=.2, start='start')
        self.assertFalse(simulate(d)['casts'][1]['forced'])

    def test_cli_success_and_error(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)/'result.json'
            success = subprocess.run([sys.executable, '-m', 'skilltimeline', str(ROOT/'examples/phase0/01-manual-hit.input.json'), '--out', str(output)], cwd=ROOT, capture_output=True, encoding='utf-8')
            self.assertEqual(success.returncode, 0, success.stderr)
            self.assertEqual(json.loads(output.read_text(encoding='utf-8'))['summary']['observed_damage'], 200)
            invalid = fixture('06-fixed-interval')
            invalid['tracks'][0]['auto']['interval_s'] = 0
            invalid_path = Path(temp)/'invalid.json'
            invalid_path.write_text(json.dumps(invalid), encoding='utf-8')
            error = subprocess.run([sys.executable, '-m', 'skilltimeline', str(invalid_path)], cwd=ROOT, capture_output=True, encoding='utf-8')
            self.assertEqual(error.returncode, 2)
            self.assertEqual(error.stdout, '')
            self.assertEqual(json.loads(error.stderr)['field'], 'tracks[0].auto.interval_s')


if __name__ == '__main__':
    unittest.main()

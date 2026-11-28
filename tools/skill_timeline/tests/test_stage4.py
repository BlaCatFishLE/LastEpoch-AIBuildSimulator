from copy import deepcopy
import json
import unittest

from skilltimeline import InputError, simulate
from test_stage1 import ROOT, fixture, one
from test_stage2 import scene, buff


def automatic(action=1, mode='fastest', stop=5, observe=8):
    d = one(times=(), action=action, stop=stop, observe=observe)
    d['tracks'][0]['auto'] = dict(mode=mode, start_s=0, end_s=stop)
    return d


def starts(result, sid='main'):
    return [c['start_s'] for c in result['casts'] if c['skill_id'] == sid]


class Stage4Tests(unittest.TestCase):
    def test_fixed_interval_golden(self):
        result = simulate(fixture('06-fixed-interval'))
        self.assertEqual(starts(result), [0, 2, 4])
        self.assertEqual(result['summary']['observed_damage'], 300)
        self.assertEqual([a['t'] for a in result['attempts'] if not a['executed']], [1, 3])

    def test_maintain_buff_golden(self):
        result = simulate(fixture('07-maintain-buff'))
        self.assertEqual(starts(result, 'support'), [0, 3, 6])
        self.assertEqual(result['summary']['observed_damage'], 600)
        self.assertEqual(max(e['end_s'] for e in result['remaining_effects']), 9.5)

    def test_fastest_and_ready_use_current_action_time(self):
        for mode in ('fastest', 'on_ready'):
            with self.subTest(mode=mode):
                result = simulate(automatic(mode=mode))
                self.assertEqual(starts(result), [0, 1, 2, 3, 4])
                self.assertTrue(all(c['source'] == 'auto' and not c['forced'] for c in result['casts']))

    def test_fastest_respects_cooldown(self):
        d = automatic(action=.5)
        d['skills']['main']['cooldown'] = dict(base_s=2, start='start')
        self.assertEqual(starts(simulate(d)), [0, 2, 4])

    def test_activation_cooldown(self):
        d = automatic(action=.5, stop=6)
        d['skills']['main']['cooldown'] = dict(base_s=2, start='activation')
        self.assertEqual(starts(simulate(d)), [0, 2.5, 5])

    def test_initial_charge_burst_and_recovery(self):
        d = automatic(action=0, stop=6)
        d['skills']['main']['charges'] = dict(max=2, initial=2, recovery_s=3, recovery_start='start', recovery_mode='sequential')
        self.assertEqual(starts(simulate(d)), [0, 0, 3])

    def test_parallel_charge_burst(self):
        d = automatic(action=0, stop=5)
        d['skills']['main']['charges'] = dict(max=2, initial=2, recovery_s=3, recovery_start='start', recovery_mode='parallel')
        self.assertEqual(starts(simulate(d)), [0, 0, 3, 3])

    def test_manual_same_track_has_priority(self):
        d = automatic()
        d['tracks'][0]['manual_times_s'] = [0, 2]
        result = simulate(d)
        self.assertEqual(starts(result), [0, 1, 2, 3, 4])
        self.assertEqual([c['source'] for c in result['casts']], ['manual', 'auto', 'manual', 'auto', 'auto'])

    def test_auto_does_not_cross_future_manual_action(self):
        d = automatic(action=2, stop=5)
        d['skills']['manual'] = deepcopy(one(action=1)['skills']['main'])
        d['tracks'].append(dict(skill_id='manual', manual_times_s=[1]))
        result = simulate(d)
        self.assertEqual(starts(result), [2, 4])
        self.assertEqual(starts(result, 'manual'), [1])
        self.assertFalse(any(c['forced'] for c in result['casts']))

    def test_manual_instant_does_not_reserve_action(self):
        d = automatic(action=2)
        d['skills']['instant'] = deepcopy(one()['skills']['main'])
        d['tracks'].append(dict(skill_id='instant', manual_times_s=[1]))
        self.assertEqual(starts(simulate(d)), [0, 2, 4])

    def test_track_priority_when_both_ready(self):
        d = automatic(action=1, stop=4)
        d['skills']['main']['cooldown'] = dict(base_s=2, start='start')
        d['skills']['other'] = deepcopy(d['skills']['main'])
        d['tracks'].append(dict(skill_id='other', manual_times_s=[], auto=dict(mode='fastest')))
        result = simulate(d)
        self.assertEqual(starts(result), [0, 2])
        self.assertEqual(starts(result, 'other'), [1, 3])

    def test_interval_not_shifted_by_manual_conflict(self):
        d = automatic(action=1, mode='interval', stop=5)
        d['tracks'][0]['auto']['interval_s'] = 1
        d['skills']['manual'] = deepcopy(one(action=1.5)['skills']['main'])
        d['tracks'].append(dict(skill_id='manual', manual_times_s=[1]))
        result = simulate(d)
        self.assertEqual(starts(result), [0, 3, 4])
        self.assertEqual([a['t'] for a in result['attempts'] if not a['executed']], [1, 2])

    def test_dynamic_cooldown_uses_new_ready_time(self):
        d = fixture('04-dynamic-cooldown')
        d['tracks'][1].update(manual_times_s=[], auto=dict(mode='on_ready', start_s=0, end_s=8))
        self.assertEqual(starts(simulate(d)), [0, 7.6])

    def test_speed_changes_affect_following_auto_cast(self):
        d = scene(times=(), support_times=(1,), definition=buff(2, 'cast_speed_multiplier', 1), action=2, stop=6, observe=8)
        d['tracks'][1]['auto'] = dict(mode='fastest')
        self.assertEqual(starts(simulate(d)), [0, 2, 3, 4])

    def test_external_buff_refresh_moves_renewal(self):
        d = fixture('07-maintain-buff')
        d['tracks'][1]['manual_times_s'] = []
        d['skills']['external'] = deepcopy(d['skills']['support'])
        d['skills']['external'].update(instant=True, base_action_s=0)
        d['tracks'].append(dict(skill_id='external', manual_times_s=[2]))
        self.assertEqual(starts(simulate(d), 'support'), [0, 4.5])

    def test_existing_initial_buff_delays_first_renewal(self):
        d = fixture('07-maintain-buff')
        d['initial']['buffs'] = [dict(effect_id='power', remaining_s=2, stacks=1)]
        d['tracks'][1]['manual_times_s'] = []
        self.assertEqual(starts(simulate(d), 'support'), [1.5, 4.5])

    def test_cooldown_can_cause_real_buff_gap(self):
        d = fixture('07-maintain-buff')
        d['skills']['support']['cooldown'] = dict(base_s=5, start='start')
        d['tracks'][1]['manual_times_s'] = []
        result = simulate(d)
        self.assertEqual(starts(result, 'support'), [0, 5])
        self.assertEqual([(i['start_s'], i['end_s']) for i in result['effect_intervals']], [(.5, 3.5), (5.5, 8)])

    def test_hit_triggered_maintenance_accounts_for_hit_delay(self):
        d = fixture('07-maintain-buff')
        d['skills']['support']['damage'] = dict(kind='hit', base=0, offset_s=.5)
        d['skills']['support']['applications'][0]['trigger'] = 'hit'
        d['tracks'][1]['manual_times_s'] = []
        self.assertEqual(starts(simulate(d), 'support'), [0, 3, 6])

    def test_auto_end_and_stop_are_exclusive(self):
        d = automatic(stop=5)
        d['tracks'][0]['auto'].update(start_s=1, end_s=3)
        self.assertEqual(starts(simulate(d)), [1, 2])

    def test_zero_repeating_period_is_rejected(self):
        with self.assertRaisesRegex(InputError, '重复周期'):
            simulate(automatic(action=0))

    def test_bad_maintenance_target_and_interval(self):
        for mode in ('interval', 'maintain_buff'):
            with self.subTest(mode=mode), self.assertRaises(InputError):
                simulate(automatic(mode=mode))

    def test_pure_manual_results_unchanged(self):
        for key in ('01-manual-hit', '03-buff-boundary', '05-periodic-snapshot'):
            with self.subTest(key=key):
                d = fixture(key)
                self.assertEqual(simulate(d), simulate(deepcopy(d)))


if __name__ == '__main__':
    unittest.main()

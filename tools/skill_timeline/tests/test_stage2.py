from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from skilltimeline import InputError, simulate
from test_stage1 import ROOT, fixture, one


def buff(duration=3, stat='damage_increased', value=1, **options):
    d = dict(name='验算Buff', kind='buff', owner_scope='actor', duration_s=duration,
             instance_policy='replace', refresh='reset', modifiers=[dict(stat=stat, op='add', value=value)])
    d.update(options)
    return d


def scene(times=(1, 2, 3, 4), support_times=(0,), definition=None, action=0, stop=10, observe=20):
    d = one(times=times, action=action, stop=stop, observe=observe)
    support = deepcopy(one()['skills']['main'])
    support.pop('damage')
    support['applications'] = [dict(effect_id='power', trigger='activation')]
    d['skills']['support'] = support
    d['tracks'].insert(0, dict(skill_id='support', manual_times_s=list(support_times)))
    d['effects'] = {'power': definition or buff()}
    return d


def amounts(result):
    return [h['amount'] for h in result['damage_events']]


class Stage2Tests(unittest.TestCase):
    def test_phase0_buff_boundary(self):
        result = simulate(fixture('03-buff-boundary'))
        expected = json.loads((ROOT/'examples/phase0/03-buff-boundary.expected.json').read_text(encoding='utf-8'))
        self.assertEqual([[h['t'], h['amount']] for h in result['damage_events']], expected['damage'])
        self.assertEqual(result['summary']['observed_damage'], 600)
        self.assertEqual([(e['t'], e['kind']) for e in result['effect_events']], [(0, 'apply'), (2, 'expire'), (2, 'apply'), (4, 'expire')])

    def test_phase0_dynamic_cooldown(self):
        result = simulate(fixture('04-dynamic-cooldown'))
        main = [c for c in result['casts'] if c['skill_id'] == 'main']
        self.assertEqual([c['start_s'] for c in main], [0, 7.6])
        self.assertTrue(all(not c['forced'] for c in main))
        change = next(e for e in result['state_events'] if e['kind'] == 'cooldown_adjust')
        self.assertAlmostEqual(change['progress'], .4)
        self.assertAlmostEqual(change['remaining_s'], 3.6)
        self.assertEqual(result['summary']['observed_damage'], 200)

    def test_same_time_new_buff_cannot_increase_same_time_hits(self):
        d = scene(times=(0, 0, 1))
        self.assertEqual(amounts(simulate(d)), [100, 100, 200])

    def test_hit_trigger_from_excluded_support_still_applies(self):
        d = scene(times=(0, 1))
        d['skills']['support']['damage'] = dict(kind='hit', base=10, offset_s=0)
        d['skills']['support']['applications'][0]['trigger'] = 'hit'
        self.assertEqual(amounts(simulate(d)), [100, 200])

    def test_refresh_invalidates_old_expiry(self):
        d = scene(times=(3, 4, 5), support_times=(0, 2), definition=buff(3))
        result = simulate(d)
        self.assertEqual(amounts(result), [200, 200, 200])
        self.assertEqual([e['t'] for e in result['effect_events'] if e['kind'] == 'expire'], [5])
        self.assertEqual([e['t'] for e in result['effect_events'] if e['kind'] == 'refresh'], [2])

    def test_extend_and_none(self):
        for refresh, expected in [('extend', [200, 200, 100]), ('none', [100, 100, 100])]:
            with self.subTest(refresh=refresh):
                d = scene(times=(4, 6, 7), support_times=(0, 2), definition=buff(3, refresh=refresh))
                self.assertEqual(amounts(simulate(d)), expected)

    def test_initial_buff_and_remaining_effects(self):
        d = scene(times=(0, 1), support_times=(), observe=10)
        d['initial']['buffs'] = [dict(effect_id='power', remaining_s=12, stacks=1)]
        result = simulate(d)
        self.assertEqual(amounts(result), [200, 200])
        self.assertEqual(result['remaining_effects'][0]['remaining_s'], 2)
        self.assertEqual(result['effect_intervals'][0]['end_reason'], 'observation_end')

    def test_initial_zero_remaining_still_affects_zero_time_hit(self):
        d = scene(times=(0, 1), support_times=())
        d['initial']['buffs'] = [dict(effect_id='power', remaining_s=0, stacks=1)]
        self.assertEqual(amounts(simulate(d)), [200, 100])

    def test_zero_duration_new_buff_cannot_leak_to_future_hits(self):
        self.assertEqual(amounts(simulate(scene(times=(0, 1), definition=buff(0)))), [100, 100])

    def test_action_speed_locked_and_restored_for_later_casts(self):
        d = scene(times=(0, 2, 4), support_times=(1,), definition=buff(2, 'cast_speed_multiplier', 1), action=2)
        result = simulate(d)
        main = [c for c in result['casts'] if c['skill_id'] == 'main']
        self.assertEqual([c['action_end_s'] for c in main], [2, 3, 6])
        self.assertTrue(all(not c['forced'] for c in main))

    def test_attack_speed_and_expiry_boundary(self):
        d = scene(times=(1, 3, 4), definition=buff(3, 'attack_speed_multiplier', 1), action=2)
        d['skills']['main']['action_speed_stat'] = 'attack_speed_multiplier'
        self.assertEqual([c['action_end_s'] for c in simulate(d)['casts'] if c['skill_id'] == 'main'], [2, 4, 6])

    def test_cooldown_gain_and_loss_preserve_progress(self):
        d = scene(times=(0, 8), support_times=(2,), definition=buff(2, 'cooldown_recovery', 1))
        d['skills']['main']['cooldown'] = dict(base_s=10, start='start')
        result = simulate(d)
        changes = [e for e in result['state_events'] if e['kind'] == 'cooldown_adjust']
        self.assertEqual([e['t'] for e in changes], [2, 4])
        self.assertAlmostEqual(changes[0]['progress'], .2)
        self.assertAlmostEqual(changes[1]['progress'], .6)
        self.assertEqual(changes[1]['ready_at_s'], 8)
        self.assertFalse(result['casts'][-1]['forced'])
        self.assertNotIn(10, [e['t'] for e in result['state_events'] if e['kind'] == 'cooldown_ready'])

    def test_dynamic_sequential_and_parallel_charge_recovery(self):
        for mode, expected in [('sequential', [8, 18]), ('parallel', [8, 9])]:
            with self.subTest(mode=mode):
                d = scene(times=(0, 1), support_times=(2,), definition=buff(2, 'cooldown_recovery', 1))
                d['skills']['main']['charges'] = dict(max=2, initial=2, recovery_s=10, recovery_start='start', recovery_mode=mode)
                result = simulate(d)
                self.assertEqual([e['t'] for e in result['state_events'] if e['kind'] == 'charge_ready'], expected)

    def test_initial_buff_applies_to_initial_charge_recovery(self):
        d = scene(times=(), support_times=(), definition=buff(10, 'cooldown_recovery', 1), observe=10)
        d['initial']['buffs'] = [dict(effect_id='power', remaining_s=10, stacks=1)]
        d['skills']['main']['charges'] = dict(max=1, initial=0, recovery_s=10, recovery_start='start', recovery_mode='sequential')
        self.assertEqual([e['t'] for e in simulate(d)['state_events'] if e['kind'] == 'charge_ready'], [5])

    def test_reduction_to_zero_completes_timer_once(self):
        d = scene(times=(0,), support_times=(2,), definition=buff(2, 'cooldown_reduction', 1))
        d['skills']['main']['cooldown'] = dict(base_s=10, start='start')
        self.assertEqual([e['t'] for e in simulate(d)['state_events'] if e['kind'] == 'cooldown_ready'], [2])

    def test_stack_independent_expiry_and_cap_ignore(self):
        d = scene(times=(.5, 1.5, 2.5, 3.5, 4.5), support_times=(0, 1, 2),
                  definition=buff(3, value=.5, instance_policy='stack', max_stacks=2, expiry='independent', at_cap='ignore'))
        self.assertEqual(amounts(simulate(d)), [150, 200, 200, 150, 100])

    def test_stack_shared_expiry_refreshes_all(self):
        d = scene(times=(3.5, 4, 4.5), support_times=(0, 1),
                  definition=buff(3, value=.5, instance_policy='stack', max_stacks=2, expiry='shared', at_cap='refresh_all'))
        self.assertEqual(amounts(simulate(d)), [200, 200, 100])

    def test_stack_at_cap_refresh_oldest_or_all(self):
        for mode, expected in [('refresh_oldest', [200, 150, 100]), ('refresh_all', [200, 200, 100])]:
            with self.subTest(mode=mode):
                d = scene(times=(3.5, 4.5, 5.5), support_times=(0, 1, 2),
                          definition=buff(3, value=.5, instance_policy='stack', max_stacks=2, expiry='independent', at_cap=mode))
                self.assertEqual(amounts(simulate(d)), expected)

    def test_coexisting_instances_expire_independently(self):
        d = scene(times=(1.5, 3.5, 4.5), support_times=(0, 1), definition=buff(3, value=.5, instance_policy='coexist'))
        self.assertEqual(amounts(simulate(d)), [200, 150, 100])

    def test_independent_extend_preserves_distinct_expiry(self):
        d = scene(times=(6.5, 7.5), support_times=(0, 1, 2),
                  definition=buff(3, value=.5, instance_policy='stack', max_stacks=2,
                                  expiry='independent', at_cap='refresh_all', refresh='extend'))
        self.assertEqual(amounts(simulate(d)), [150, 100])

    def test_activation_consumption_does_not_affect_other_same_time_hit(self):
        d = scene(times=(0, 1), support_times=(), definition=buff(10,
                  consume_on=dict(skill_id='main', event='activation', stacks=1)))
        d['initial']['buffs'] = [dict(effect_id='power', remaining_s=10, stacks=1)]
        self.assertEqual(amounts(simulate(d)), [200, 100])

    def test_replacement_key_removes_different_effect(self):
        d = scene(times=(1, 3), definition=buff(10, replacement_key='stance'))
        d['effects']['other'] = buff(10, value=2, replacement_key='stance')
        d['skills']['switch'] = deepcopy(d['skills']['support'])
        d['skills']['switch']['applications'][0]['effect_id'] = 'other'
        d['tracks'].append(dict(skill_id='switch', manual_times_s=[2]))
        result = simulate(d)
        self.assertEqual(amounts(result), [200, 300])
        self.assertEqual([e['t'] for e in result['effect_events'] if e['kind'] == 'replace'], [2])

    def test_hit_consumption_happens_after_all_same_time_hits(self):
        d = scene(times=(0, 0, 1), support_times=(), definition=buff(10, value=.5, instance_policy='stack',
                  max_stacks=2, expiry='independent', at_cap='ignore', consume_on=dict(skill_id='main', event='hit', stacks=1)))
        d['initial']['buffs'] = [dict(effect_id='power', remaining_s=10, stacks=2)]
        result = simulate(d)
        self.assertEqual(amounts(result), [200, 200, 100])
        self.assertEqual(len([e for e in result['effect_events'] if e['kind'] == 'consume']), 2)

    def test_start_consumption_uses_speed_then_removes_before_future_hit(self):
        d = scene(times=(0,), support_times=(), action=2, definition=buff(10, 'cast_speed_multiplier', 1,
                  consume_on=dict(skill_id='main', event='start', stacks=1)))
        d['initial']['buffs'] = [dict(effect_id='power', remaining_s=10, stacks=1)]
        self.assertEqual(simulate(d)['casts'][0]['action_end_s'], 1)

    def test_add_then_multiply_per_layer(self):
        d = scene(times=(1,), definition=buff(3, value=.5))
        d['effects']['power']['modifiers'].append(dict(stat='damage_multiplier', op='multiply', value=2))
        d['initial']['stats'] = dict(damage_increased=.5)
        self.assertEqual(amounts(simulate(d)), [400])

    def test_direct_hit_reads_state_at_actual_hit_not_activation(self):
        d = scene(times=(0,), support_times=(1,))
        d['skills']['main']['damage']['offset_s'] = 2
        self.assertEqual(amounts(simulate(d)), [200])

    def test_intervals_match_refresh_and_observation(self):
        d = scene(times=(), support_times=(0, 2), definition=buff(5), stop=4, observe=4)
        result = simulate(d)
        self.assertEqual([(i['start_s'], i['end_s'], i['end_reason']) for i in result['effect_intervals']], [(0, 2, 'refresh'), (2, 4, 'observation_end')])
        self.assertEqual(result['remaining_effects'][0]['end_s'], 7)

    def test_input_and_sampling_independence(self):
        d = scene()
        before = deepcopy(d)
        result = simulate(d)
        self.assertEqual(d, before)
        self.assertEqual(result, simulate(d))
        d['settings']['sample_step_s'] = .17
        self.assertEqual(result['damage_events'], simulate(d)['damage_events'])
        self.assertEqual(result['effect_events'], simulate(d)['effect_events'])

    def test_invalid_buff_fields_and_runtime_composition(self):
        for field, value in [('duration_s', -1), ('refresh', 'guess'), ('modifiers', [dict(stat='unknown', op='add', value=1)])]:
            with self.subTest(field=field):
                d = scene()
                d['effects']['power'][field] = value
                with self.assertRaises(InputError):
                    simulate(d)
        with self.assertRaisesRegex(InputError, 'cooldown_reduction'):
            simulate(scene(definition=buff(3, 'cooldown_reduction', 2)))

    def test_cli_runs_buff_scenario(self):
        run = subprocess.run([sys.executable, '-m', 'skilltimeline', str(ROOT/'examples/phase0/03-buff-boundary.input.json')], cwd=ROOT, capture_output=True, encoding='utf-8')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)['summary']['observed_damage'], 600)


if __name__ == '__main__':
    unittest.main()

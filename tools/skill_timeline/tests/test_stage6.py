"""Independent V1 acceptance: hand references and cross-entry consistency."""

from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import unittest
from urllib.request import Request, urlopen

from skilltimeline import simulate
from skilltimeline.server import make_server

ROOT = Path(__file__).resolve().parents[1]
CASES = ('22-direct-combined', '23-periodic-combined')


def read_case(key, suffix='input'):
    return json.loads((ROOT / 'examples' / 'phase6' / f'{key}.{suffix}.json').read_text(encoding='utf-8'))


class Stage6Tests(unittest.TestCase):
    def reference(self, key):
        d, expected = read_case(key), read_case(key, 'expected')
        r = simulate(d)
        for sid, starts in expected['cast_starts_by_skill'].items():
            self.assertEqual([c['start_s'] for c in r['casts'] if c['skill_id'] == sid], starts)
        forced = defaultdict(list)
        for c in r['casts']:
            if c['forced']:
                forced[c['skill_id']].append(c['start_s'])
        self.assertEqual(dict(forced), expected['forced_starts_by_skill'])
        self.assertEqual([a['t'] for a in r['attempts'] if not a['executed']], expected['skipped_interval_times_s'])
        amounts = defaultdict(float)
        for h in r['damage_events']:
            amounts[h['t']] += h['amount']
        self.assertEqual([[t, v] for t, v in sorted(amounts.items())], expected['damage_by_time'])
        for field in ('observed_damage', 'stop_window_damage'):
            self.assertEqual(r['summary'][field], expected[field])
        self.assertEqual(r['summary']['observed_damage'] - r['summary']['stop_window_damage'], expected['tail_damage'])
        self.assertEqual({k: v['damage'] for k, v in r['summary']['by_skill'].items()}, expected['damage_by_skill'])
        if 'damage_by_effect' in expected:
            self.assertEqual(r['summary']['by_effect'], expected['damage_by_effect'])
        for t, dps in expected['rolling_dps_samples']:
            i = r['curves']['sample_times_s'].index(t)
            self.assertEqual(r['curves']['rolling_dps'][i], dps)
        return r

    def test_direct_hand_reference(self):
        r = self.reference(CASES[0])
        forced = next(c for c in r['casts'] if c['forced'])
        self.assertEqual(forced['conflicts'], ['cooldown'])
        self.assertEqual(forced['action_end_s'], 3)
        self.assertEqual(r['summary']['observed_average_dps'], 1050 / 11)

    def test_periodic_hand_reference(self):
        r = self.reference(CASES[1])
        self.assertEqual(r['summary']['observed_average_dps'], 32)
        # Child applications survive both parent replacement and natural expiry.
        self.assertEqual([h['effect_id'] for h in r['damage_events'] if h['t'] == 10], ['ignite'])
        self.assertEqual([v['damage'] for v in r['summary']['by_cast'].values()], [110, 70, 0, 140])

    def test_dynamic_timers_keep_progress_and_charge_bounds(self):
        r = simulate(read_case(CASES[0]))
        changes = [e for e in r['state_events'] if e['skill_id'] == 'main' and e['kind'] == 'cooldown_adjust']
        self.assertEqual([(e['t'], e['progress'], e['ready_at_s']) for e in changes], [(2, .5, 3), (4, .75, 5)])
        values = [e['charges'] for e in r['state_events'] if 'charges' in e]
        self.assertTrue(values)
        self.assertTrue(all(0 <= v <= 1 for v in values))

    def test_repeatable_and_input_unchanged(self):
        for key in CASES:
            with self.subTest(case=key):
                d = read_case(key)
                before = deepcopy(d)
                first = simulate(d)
                self.assertEqual(d, before)
                self.assertEqual(simulate(json.loads(json.dumps(d))), first)

    def test_chart_settings_do_not_change_simulation(self):
        for key in CASES:
            with self.subTest(case=key):
                d = read_case(key)
                first = simulate(d)
                d['settings'].update(sample_step_s=.3, dps_window_s=3)
                second = simulate(d)
                for field in first.keys() - {'curves'}:
                    self.assertEqual(first[field], second[field], field)
                self.assertEqual(second['curves']['sample_times_s'][-1], d['settings']['observe_until_s'])

    def test_observation_extension_preserves_damage_prefix(self):
        for key in CASES:
            with self.subTest(case=key):
                d = read_case(key)
                full = simulate(d)
                horizon = d['settings']['stop_cast_s']
                d['settings']['observe_until_s'] = horizon
                shorter = simulate(d)
                # A cast may start within both runs but activate beyond the short horizon.
                projection = lambda rows: [{k: v for k, v in c.items() if k != 'activated'} for c in rows]
                self.assertEqual(projection(shorter['casts']), projection(full['casts']))
                self.assertTrue(all(c['activated'] == (c['activation_s'] <= horizon) for c in shorter['casts']))
                self.assertEqual(shorter['damage_events'], [e for e in full['damage_events'] if e['t'] <= horizon])
                self.assertEqual(shorter['summary']['observed_damage'], full['summary']['stop_window_damage'])

    def test_primary_skill_filter_keeps_support_and_schedule(self):
        d = read_case(CASES[0])
        both = simulate(d)
        d['output_skill_ids'] = ['main']
        primary = simulate(d)
        for field in ('casts', 'attempts', 'state_events', 'effect_events', 'effect_intervals'):
            self.assertEqual(primary[field], both[field])
        self.assertEqual(primary['summary']['observed_damage'], 800)
        # Event IDs number the emitted ledger, so filtering legitimately renumbers them.
        damage_projection = lambda rows: [{k: v for k, v in h.items() if k != 'event_id'} for h in rows]
        self.assertEqual(damage_projection(primary['damage_events']),
                         damage_projection([h for h in both['damage_events'] if h['owner_skill_id'] == 'main']))

    def test_event_ledger_and_curve_accounting(self):
        for key in CASES:
            with self.subTest(case=key):
                d = read_case(key)
                r = simulate(d)
                total = sum(h['amount'] for h in r['damage_events'])
                self.assertEqual(total, r['summary']['observed_damage'])
                for dimension in ('by_skill', 'by_cast'):
                    self.assertEqual(sum(v['damage'] for v in r['summary'][dimension].values()), total)
                if 'by_effect' in r['summary']:
                    self.assertEqual(sum(r['summary']['by_effect'].values()), total)
                window = d['settings']['dps_window_s']
                for i, t in enumerate(r['curves']['sample_times_s']):
                    cumulative = sum(h['amount'] for h in r['damage_events'] if h['t'] <= t)
                    rolling = sum(h['amount'] for h in r['damage_events'] if t-window < h['t'] <= t) / window
                    self.assertEqual(r['curves']['cumulative_damage'][i], cumulative)
                    self.assertEqual(r['curves']['rolling_dps'][i], rolling)
                self.assertTrue(all(c['start_s'] < d['settings']['stop_cast_s'] for c in r['casts']))
                self.assertFalse(any(c['forced'] for c in r['casts'] if c['source'] == 'auto'))

    def test_cli_matches_python(self):
        for key in CASES:
            with self.subTest(case=key):
                command = [sys.executable, '-m', 'skilltimeline', str(ROOT / 'examples' / 'phase6' / f'{key}.input.json')]
                response = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=20)
                self.assertEqual(response.returncode, 0, response.stderr)
                self.assertEqual(json.loads(response.stdout), simulate(read_case(key)))

    def test_http_matches_python_and_keeps_configuration(self):
        server = make_server(0)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for key in CASES:
                with self.subTest(case=key):
                    d = read_case(key)
                    for endpoint in ('validate', 'simulate'):
                        request = Request(f'http://127.0.0.1:{server.server_port}/api/{endpoint}',
                                          data=json.dumps(d).encode('utf-8'), headers={'Content-Type': 'application/json'})
                        with urlopen(request, timeout=10) as response:
                            actual = json.load(response)
                        self.assertEqual(actual, d if endpoint == 'validate' else simulate(d))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()

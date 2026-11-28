import unittest
from skilltimeline import simulate
from test_stage2 import scene


class StateWindowTests(unittest.TestCase):
    def test_direct_window_obeys_hit_expiry_order_and_does_not_create_casts(self):
        d=scene(times=(.5,1,2,3),support_times=())
        d['effects']['power']['duration_s']=2
        d['state_windows']=[dict(effect_id='power',start_s=1)]
        result=simulate(d)
        self.assertEqual([h['amount'] for h in result['damage_events']],[100,100,200,200])
        self.assertEqual(len(result['casts']),4)
        self.assertEqual(sum(c['casts'] for c in result['summary']['by_skill'].values()),4)
        self.assertEqual(result['summary']['observed_damage'],600)
        self.assertIsNone(next(e for e in result['effect_events'] if e['kind']=='apply')['cast_id'])

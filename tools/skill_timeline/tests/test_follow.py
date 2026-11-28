from copy import deepcopy
import unittest

from skilltimeline import simulate
from skilltimeline.validation import InputError
from test_stage1 import one
from test_stage2 import buff


def scene(times=(0,), *, action=1):
    doc = one(times=times, action=action, stop=7, observe=8)
    response = deepcopy(doc['skills']['main'])
    response.pop('damage')
    doc['skills']['reply'] = response
    doc['tracks'].append(dict(skill_id='reply', manual_times_s=[],
        auto=dict(mode='after_skill', after_skill_id='main')))
    return doc


class FollowTests(unittest.TestCase):
    def test_follows_after_buff_and_before_other_auto(self):
        doc = scene()
        doc['effects'] = {'speed': buff(duration=3, stat='cast_speed_multiplier', value=1)}
        doc['skills']['main']['applications'] = [dict(effect_id='speed', trigger='activation')]
        doc['skills']['rival'] = deepcopy(doc['skills']['reply'])
        doc['tracks'].append(dict(skill_id='rival', manual_times_s=[],
            auto=dict(mode='interval', start_s=1, end_s=1.1, interval_s=1)))
        result = simulate(doc)
        first, reply = result['casts']
        self.assertEqual((reply['start_s'],reply['action_end_s']), (1,1.5))
        self.assertEqual(reply['followed_cast_id'], first['cast_id'])
        self.assertEqual(result['attempts'][1]['reasons'], ['action_busy'])

    def test_instant_followers_respect_charges_and_manual_override(self):
        doc = scene((0,1,2), action=0)
        doc['skills']['reply']['charges'] = dict(max=1, initial=1, recovery_s=5,
            recovery_start='start', recovery_mode='sequential')
        doc['tracks'].append(dict(skill_id='reply', manual_times_s=[0]))
        result = simulate(doc)
        attempted = [a for a in result['attempts'] if a['rule']=='after_skill']
        self.assertEqual(len(attempted), 3)
        self.assertIn('manual_override', attempted[0]['reasons'])
        self.assertEqual([a['reasons'] for a in attempted[1:]], [['no_charge'],['no_charge']])
        self.assertEqual([c['source'] for c in result['casts'] if c['skill_id']=='reply'], ['manual'])

    def test_chain_completes_at_the_same_timestamp_and_cycle_is_rejected(self):
        doc = scene(action=0)
        doc['skills']['last'] = deepcopy(doc['skills']['reply'])
        doc['tracks'].append(dict(skill_id='last', manual_times_s=[],
            auto=dict(mode='after_skill', after_skill_id='reply')))
        self.assertEqual([(c['skill_id'],c['start_s']) for c in simulate(doc)['casts']],
                         [('main',0),('reply',0),('last',0)])
        doc['tracks'][0]['auto'] = dict(mode='after_skill', after_skill_id='last')
        with self.assertRaisesRegex(InputError, '不能循环'):
            simulate(doc)

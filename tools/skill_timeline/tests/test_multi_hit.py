import unittest

from skilltimeline import simulate
from test_stage1 import one


class HitGroupsTests(unittest.TestCase):
    def test_delayed_weighted_hits_and_other_skill_share_a_curve(self):
        doc = one(times=(0,), action=.5, stop=2, observe=3)
        doc['skills']['main']['damage']['hits'] = [dict(offset_s=0, weight=1), dict(offset_s=1, weight=.5)]
        doc['skills']['other'] = dict(name='Other', instant=True, base_action_s=0, action_speed_stat='cast_speed_multiplier',
            activation_delay_s=0,
            damage=dict(kind='hit', base=25))
        doc['tracks'].append(dict(skill_id='other', manual_times_s=[1]))
        doc['output_skill_ids'] = ['main', 'other']
        result = simulate(doc)
        self.assertEqual([(h['t'], h['amount']) for h in result['damage_events']], [(.5,100),(1,25),(1.5,50)])
        self.assertEqual([s['cumulative_damage'][-1] for s in result['curves']['by_skill'].values()], [150,25])
        self.assertEqual(result['summary']['observed_damage'],175)

    def test_effect_can_tick_during_an_occupied_action(self):
        doc = one(times=(0,), action=2, stop=3, observe=4)
        skill=doc['skills']['main']
        skill.pop('damage')
        skill['applications']=[dict(trigger='start',effect_id='pulse')]
        doc['effects']['pulse']=dict(kind='periodic', owner_scope='target', instance_policy='replace', duration_s=2,
            ticks=[dict(offset_s=0,base=10),dict(offset_s=1,base=12)])
        result=simulate(doc)
        self.assertEqual(result['casts'][0]['activation_s'],2)
        self.assertEqual([(h['t'], h['amount']) for h in result['damage_events']], [(0,10),(1,12)])

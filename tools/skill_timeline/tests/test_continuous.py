from copy import deepcopy
import unittest

from skilltimeline import InputError, simulate
from test_stage1 import one
from test_stage2 import buff


def scene(times=(0,), policy='replace', observe=4):
    d=one(times=times, stop=3.5, observe=observe)
    del d['skills']['main']['damage']
    d['skills']['main']['applications']=[dict(effect_id='dot',trigger='activation')]
    d['effects']={'dot':dict(name='连续验算',kind='periodic',owner_scope='target',duration_s=4,
                            instance_policy=policy,ticks=[],rate_per_s=10)}
    d['settings'].update(sample_step_s=.5,dps_window_s=2)
    return d


class ContinuousTests(unittest.TestCase):
    def test_exact_integration_and_window_with_discrete_hit(self):
        d=scene(observe=3.5)
        d['effects']['dot']['ticks']=[dict(offset_s=1,base=100)]
        r=simulate(d)
        self.assertEqual(r['summary']['observed_damage'],135)
        self.assertEqual(r['summary']['by_component'],dict(hit=0,periodic=100,continuous=35))
        i=r['curves']['sample_times_s'].index(2)
        self.assertEqual(r['curves']['rolling_dps'][i],60)
        self.assertEqual(r['summary']['by_cast']['cast-1']['damage'],135)

    def test_snapshot_replacement_and_coexist(self):
        for policy,total in [('replace',60),('coexist',100)]:
            d=scene((0,2),policy)
            d['effects']['power']=buff(duration=1)
            d['initial']['buffs']=[dict(effect_id='power',remaining_s=1,stacks=1)]
            r=simulate(d)
            self.assertEqual(r['summary']['observed_damage'],total)
            self.assertEqual(r['damage_events'],[])
            self.assertEqual([s['rate_per_s'] for s in r['continuous_damage']],[20,10])

    def test_scheduled_applications_cancel_with_parent_but_children_survive(self):
        d=scene((0,1),observe=7)
        d['effects']['dot'].update(duration_s=4,rate_per_s=2,instance_policy='coexist')
        d['effects']['clock']=dict(name='施加时钟',kind='periodic',owner_scope='target',duration_s=3,
                                  instance_policy='replace',ticks=[],applications=[dict(effect_id='dot',offset_s=t) for t in [0,2]])
        d['skills']['main']['applications'][0]['effect_id']='clock'
        r=simulate(d)
        self.assertEqual(sorted(s['start_s'] for s in r['continuous_damage']),[0,1,3])
        self.assertEqual(r['summary']['observed_damage'],24)
        self.assertEqual(r['damage_events'],[])

    def test_sampling_window_and_horizon_are_independent(self):
        d=scene()
        original=deepcopy(d)
        first=simulate(d)
        self.assertEqual(d,original)
        d['settings'].update(sample_step_s=.37,dps_window_s=.7)
        second=simulate(d)
        self.assertEqual(first['continuous_damage'],second['continuous_damage'])
        self.assertEqual(first['summary'],second['summary'])
        d['settings']['observe_until_s']=5
        self.assertEqual(simulate(d)['summary']['observed_damage'],40)

    def test_linked_child_rate_stops_at_parent_replacement(self):
        d=scene((0,1),observe=7)
        d['effects']['dot'].update(remove_with_parent=True,instance_policy='coexist')
        d['effects']['clock']=dict(name='父实例',kind='periodic',owner_scope='target',duration_s=2,
                                  instance_policy='replace',ticks=[],applications=[dict(effect_id='dot',offset_s=0)])
        d['skills']['main']['applications'][0]['effect_id']='clock'
        self.assertEqual(simulate(d)['summary']['observed_damage'],30)

    def test_negative_rate_and_cyclic_application_are_rejected(self):
        d=scene();d['effects']['dot']['rate_per_s']=-1
        with self.assertRaises(InputError):simulate(d)
        d=scene();d['effects']['dot']['applications']=[dict(effect_id='dot',offset_s=0)]
        with self.assertRaises(InputError):simulate(d)


if __name__=='__main__':unittest.main()

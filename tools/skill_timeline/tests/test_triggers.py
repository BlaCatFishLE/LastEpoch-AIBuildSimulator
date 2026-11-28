from copy import deepcopy
import unittest
from skilltimeline import simulate
from test_stage2 import scene


class TriggerTests(unittest.TestCase):
    def document(self):
        d=scene(times=(),support_times=(),stop=8,observe=8)
        d['effects']['power']['duration_s']=6
        d['state_windows']=[dict(effect_id='power',start_s=0)]
        d['skills']['main']['charges']=dict(max=2,initial=2,recovery_s=10,recovery_start='start',recovery_mode='sequential')
        return d

    def test_trigger_respects_age_and_spends_only_available_charges(self):
        d=self.document()
        d['triggered_casts']=[dict(skill_id='main',start_s=t,require_buff_id='power',min_age_s=.2) for t in [.1,.2,.3,.4]]
        r=simulate(d)
        self.assertEqual([c['start_s'] for c in r['casts']],[.2,.3])
        self.assertEqual([a['reasons'] for a in r['attempts']],[['trigger_condition'],[],[],['no_charge']])
        self.assertFalse(any(c['forced'] for c in r['casts']))

    def test_direct_manual_cast_keeps_priority_over_trigger(self):
        d=self.document();d['tracks'][-1]['manual_times_s']=[.2]
        d['triggered_casts']=[dict(skill_id='main',start_s=.2)]
        r=simulate(d)
        self.assertEqual([c['source'] for c in r['casts']],['manual'])
        self.assertFalse(r['attempts'][0]['executed'])

    def test_callbacks_are_used_for_both_actions_and_resource_timers(self):
        d=self.document();d['state_windows']=[];d['effects']={};d['skills']['support']['applications']=[]
        d['skills']['aux']=deepcopy(d['skills']['main'])
        d['skills']['aux']['name']='Aux'
        d['tracks']=[dict(skill_id=s,manual_times_s=[],auto=dict(mode='fastest')) for s in ['aux','main']]
        for sk in [d['skills']['main'],d['skills']['aux']]:
            sk['instant']=False;sk['base_action_s']=1;sk['charges']['recovery_s']=2
        class Provider:
            def stats_at(self,stats,buffs):return stats
            def action_at(self,sid,sk,stats):return .25 if sid=='aux' else .5
            def recovery_at(self,sid,base,stats):return base/(4 if sid=='aux' else 2)
        r=simulate(d,provider=Provider())
        for c in r['casts']:self.assertAlmostEqual(c['action_end_s']-c['start_s'],.25 if c['skill_id']=='aux' else .5)
        ready={sid:next(e['t'] for e in r['state_events'] if e['skill_id']==sid and e['kind']=='charge_ready') for sid in ['main','aux']}
        first={sid:next(c['start_s'] for c in r['casts'] if c['skill_id']==sid) for sid in ['main','aux']}
        self.assertEqual(ready['aux']-first['aux'],.5)
        self.assertEqual(ready['main']-first['main'],1)

"""Event-driven automatic rules; manual appointments stay authoritative."""

import math

from .validation import InputError, clock


def next_time(t):
    return max(clock(t + 1e-12), math.nextafter(t, math.inf))


class Automation:
    def __init__(self, document, states, casts, buffs, schedule, context, *, action_duration=None, recovery_duration=None):
        self.action_duration = action_duration
        self.recovery_duration = recovery_duration
        self.d, self.states, self.casts, self.buffs = document, states, casts, buffs
        self.schedule, self.context = schedule, context
        self.rules, self.followers = [], {}
        self.follow_times = set()
        for index, track in enumerate(document['tracks']):
            rule = track.get('auto')
            if rule is None:
                continue
            if rule['mode'] == 'after_skill':
                self.followers.setdefault(rule['after_skill_id'], []).append((index,track,rule))
            else:
                self.rules.append((index,track,rule))
        self.wakes, self.plans, self.interval_done = set(), set(), set()
        self.attempts = []
        self.manual = [(t, i, tr['skill_id']) for i, tr in enumerate(document['tracks']) for t in tr['manual_times_s']]

    def wake_at(self, t, *, phase=1.5):
        t = clock(t)
        if t not in self.wakes and t < self.d['settings']['stop_cast_s']:
            self.wakes.add(t)
            self.schedule(t, phase, 'auto_wake', None)

    def queue_followers(self, cast):
        t = cast['activation_s']
        for index, track, rule in self.followers.get(cast['skill_id'], ()):
            if rule['start_s'] <= t < rule['end_s']:
                self.follow_times.add(t)
                self.schedule(t, 6.5, 'auto_follow', (index, track, rule, cast))

    def follow(self, t, payload):
        index, track, rule, previous = payload
        sid = track['skill_id']
        target, reasons, _ = self.candidate(index, track, rule, t, t)
        if any(mt == t and manual_sid == sid for mt, _, manual_sid in self.manual):
            if 'manual_override' not in reasons:
                reasons.append('manual_override')
        execute = target <= t and not reasons
        self.attempts.append(dict(skill_id=sid, track_index=index, t=t, rule='after_skill',
            followed_cast_id=previous['cast_id'], executed=execute, reasons=reasons or ([] if execute else ['not_due'])))
        if execute:
            self.schedule(t, 1, 'start', (sid, 'after_skill', index, previous['cast_id']))

    def initialize(self):
        for _, _, rule in self.rules:
            if rule['mode'] == 'interval':
                count = math.ceil((rule['end_s'] - rule['start_s']) / rule['interval_s'])
                for n in range(max(0, count)):
                    t = clock(rule['start_s'] + n * rule['interval_s'])
                    if t < rule['end_s']:
                        self.wake_at(t)
            elif rule['start_s'] < rule['end_s']:
                self.wake_at(rule['start_s'])

    def notify(self, t, phase):
        if not self.rules:
            return
        if phase <= 1.5:
            self.wake_at(t)
        elif t not in self.plans:
            self.plans.add(t)
            self.schedule(t, 7, 'auto_plan', None)

    def lead(self, sid, rule, stats):
        sk = self.d['skills'][sid]
        duration = clock(self.action_duration(sid, sk, stats)) if self.action_duration else (0 if sk['instant'] else clock(sk['base_action_s']/stats[sk['action_speed_stat']]))
        delay = duration + sk['activation_delay_s']
        if rule.get('mode') == 'maintain_buff':
            delays = [0 if a['trigger'] == 'start' else delay + (sk.get('damage', {}).get('offset_s', 0) if a['trigger'] == 'hit' else 0)
                      for a in sk['applications'] if a['effect_id'] == rule['buff_id']]
            delay = min(delays)
        return duration, clock(delay)

    def candidate(self, index, tr, rule, t, floor):
        stats, busy_until, timers = self.context()
        sid, sk, st = tr['skill_id'], self.d['skills'][tr['skill_id']], self.states[tr['skill_id']]
        duration, lead = self.lead(sid, rule, stats)
        target = max(floor, rule['start_s'])
        if rule['mode'] == 'maintain_buff':
            # Wait for any already-started cast of this skill to deliver its Buff.
            in_flight = []
            for cast in self.casts:
                if cast['skill_id'] == sid:
                    for ap in sk['applications']:
                        if ap['effect_id'] == rule['buff_id'] and ap['trigger'] != 'start':
                            activation = cast['activation_s'] + (sk.get('damage', {}).get('offset_s', 0) if ap['trigger'] == 'hit' else 0)
                            if activation >= t:
                                in_flight.append(next_time(clock(activation)))
            layers = self.buffs.active(rule['buff_id'])
            if layers:
                end = max(layer.end_s for layer in layers)
                refresh = self.d['effects'][rule['buff_id']]['refresh']
                target = max(target, clock(end - lead) if refresh != 'none' else end)
            if in_flight:
                target = max(target, min(in_flight))
        reasons = []
        if not sk['instant'] and busy_until > t:
            reasons.append('action_busy')
            target = max(target, busy_until)
        if 'cooldown' in sk:
            if st.ready_at > t or st.pending_activations:
                reasons.append('cooldown')
                target = max(target, st.ready_at)
                if st.pending_activations:
                    pending = [next_time(c['activation_s']) for c in self.casts if c['skill_id'] == sid and not c['activated']]
                    if pending:
                        target = max(target, min(pending))
        if 'charges' in sk and st.charges == 0:
            reasons.append('no_charge')
            ready = [clock(timer.anchor_s+(1-timer.progress)*timer.duration_s)
                     for timer in timers if timer.active and timer.kind == 'charge' and timer.skill_id == sid]
            pending = [next_time(c['activation_s']) for c in self.casts if c['skill_id'] == sid and not c['activated']]
            if ready or pending:
                target = max(target, min(ready + pending))
            else:
                target = math.inf
        if any(mt == t and mi == index for mt, mi, _ in self.manual):
            reasons.append('manual_override')
            target = max(target, next_time(t))
        # Use actual manual occupancy after it starts; no speed prediction of future manual casts.
        reserved = [mt for mt, _, ms in self.manual if not self.d['skills'][ms]['instant'] and t < mt < clock(t+duration)]
        if duration > 0 and reserved:
            reasons.append('reserved_manual_action')
            target = max(target, min(reserved))
        return target, reasons, duration

    def wake(self, t, phase):
        self.wakes.discard(t)
        if phase < 6.5 and t in self.follow_times:
            self.wake_at(t, phase=6.75)
            return
        for index, tr, rule in self.rules:
            if not rule['start_s'] <= t < rule['end_s']:
                continue
            interval = rule['mode'] == 'interval'
            key = (index, t)
            if interval:
                n = round((t-rule['start_s'])/rule['interval_s'])
                if key in self.interval_done or n < 0 or clock(rule['start_s']+n*rule['interval_s']) != t:
                    continue
            target, reasons, duration = self.candidate(index, tr, rule, t, t)
            if target > t or reasons:
                if interval:
                    self.interval_done.add(key)
                    self.attempts.append(dict(skill_id=tr['skill_id'], track_index=index, t=t, rule='interval',
                                              executed=False, reasons=reasons or ['not_due']))
                continue
            sk, sid = self.d['skills'][tr['skill_id']], tr['skill_id']
            stats, _, _ = self.context()
            if rule['mode'] in ('fastest', 'on_ready'):
                resource = sk.get('cooldown', sk.get('charges', {}))
                base = resource.get('base_s', resource.get('recovery_s', 0))
                recovery = self.recovery_duration(sid,base,stats) if self.recovery_duration else base*(1-stats['cooldown_reduction'])/(1+stats['cooldown_recovery'])
                delayed = resource.get('start', resource.get('recovery_start')) == 'activation' and sk['activation_delay_s'] > 0
                if duration == 0 and clock(recovery) == 0 and not delayed:
                    raise InputError(f'tracks[{index}].auto', '当前状态没有正的重复周期，无法最速释放')
            self.interval_done.add(key) if interval else None
            self.attempts.append(dict(skill_id=sid, track_index=index, t=t, rule=rule['mode'], executed=True, reasons=[]))
            self.schedule(t, 1, 'start', (sid, 'auto', index))
            if phase > 1.5:
                self.wake_at(t, phase=phase)
            return  # Next decision runs after this start changes occupancy/resources.
        self.plan(t)

    def plan(self, t):
        self.plans.discard(t)
        for index, tr, rule in self.rules:
            if rule['mode'] == 'interval' or t >= rule['end_s']:
                continue
            target, _, _ = self.candidate(index, tr, rule, t, next_time(t))
            if math.isfinite(target) and target < rule['end_s']:
                self.wake_at(target)

"""Manual casts, Buffs, periodic snapshots and DoT simulation (stage 3)."""

from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, field
import heapq
import math

from .buffs import Buffs
from .periodics import Periodics
from .automation import Automation
from .bindings import RuntimeProvider
from .validation import InputError, clock, validate


@dataclass
class Timer:
    skill_id: str
    kind: str
    base_s: float
    duration_s: float
    anchor_s: float
    cast_id: str | None
    progress: float = 0
    generation: int = 0
    active: bool = True


@dataclass
class SkillState:
    ready_at: float = 0
    cooldown_timer: Timer | None = None
    pending_activations: int = 0
    charges: int = 0
    recovery_queue: deque = field(default_factory=deque)


def simulate(document, *, provider: RuntimeProvider | None = None):
    """Return a deterministic JSON-compatible result without mutating input."""
    d = validate(document)
    settings, skills = d['settings'], d['skills']
    horizon = settings['observe_until_s']
    states = {sid: SkillState(charges=sk.get('charges', {}).get('initial', 0))
              for sid, sk in skills.items()}
    events, sequence = [], 0
    casts, damage, state_events, timers = [], [], [], []
    rescale_times = set()
    busy_until = 0

    def schedule(t, phase, kind, payload):
        nonlocal sequence
        t = clock(t)
        if not math.isfinite(t):
            raise InputError('calculation.time', '计算结果必须为有限数值')
        if t <= horizon:
            sequence += 1
            heapq.heappush(events, (t, phase, sequence, kind, payload))

    buffs = Buffs({eid: ef for eid, ef in d['effects'].items() if ef['kind'] == 'buff'},
                  d['initial']['stats'], schedule)
    periodics = Periodics({eid: ef for eid, ef in d['effects'].items() if ef['kind'] == 'periodic'},
                         schedule, buffs.events, buffs.intervals)
    for seed in d['initial']['buffs']:
        for _ in range(seed['stacks']):
            buffs.add_layer(seed['effect_id'], 0, seed['remaining_s'], None)
    stats = provider.stats_at(buffs.stats(), buffs) if provider else buffs.stats()

    def effective(base, sid=None):
        if provider and hasattr(provider, 'recovery_at'):
            return clock(provider.recovery_at(sid, base, stats))
        return clock(base * (1 - stats['cooldown_reduction']) / (1 + stats['cooldown_recovery']))

    def arm_timer(timer, t):
        timer.generation += 1
        remaining = clock(max(0, (1-timer.progress) * timer.duration_s))
        end = clock(t + remaining)
        if not math.isfinite(end):
            raise InputError('calculation.time', '计时结果必须有限')
        if timer.kind == 'cooldown':
            states[timer.skill_id].ready_at = end
        schedule(end, 0, 'timer_ready', (timer, timer.generation))
        return remaining, end

    def new_timer(t, sid, kind, base, cast_id):
        timer = Timer(sid, kind, base, effective(base, sid), t, cast_id)
        timers.append(timer)
        arm_timer(timer, t)
        return timer

    def mark_rescale(t):
        if t not in rescale_times:
            rescale_times.add(t)
            schedule(t, 6, 'rescale', None)

    def log_charge(t, sid, kind, cast_id=None):
        state_events.append(dict(t=t, skill_id=sid, kind=kind,
                                 charges=states[sid].charges, cast_id=cast_id))

    def begin_recovery(t, sid, cast_id=None):
        st, cfg = states[sid], skills[sid]['charges']
        if cfg['recovery_mode'] == 'parallel':
            new_timer(t, sid, 'charge', cfg['recovery_s'], cast_id)
        else:
            st.recovery_queue.append(cast_id)
            if len(st.recovery_queue) == 1:
                new_timer(t, sid, 'charge', cfg['recovery_s'], cast_id)

    def start_cooldown(t, sid, cast_id):
        st = states[sid]
        if st.cooldown_timer:
            st.cooldown_timer.active = False
        timer = new_timer(t, sid, 'cooldown', skills[sid]['cooldown']['base_s'], cast_id)
        st.cooldown_timer = timer
        state_events.append(dict(t=t, skill_id=sid, kind='cooldown_start',
                                 progress=0 if timer.duration_s else 1, remaining_s=timer.duration_s,
                                 ready_at_s=st.ready_at, cast_id=cast_id))

    def apply_effect(eid, t, sid, cast_id, parent=None):
        if d['effects'][eid]['kind'] == 'buff':
            schedule(t, 5, 'buff_apply', (eid, cast_id))
        else:
            definition = provider.effect_at(eid, stats) if provider else None
            periodics.plan(eid, t, sid, cast_id, stats, parent, definition=definition)

    def trigger(t, sid, event, cast_id):
        for eid, cfg in d['effects'].items():
            consume = cfg.get('consume_on')
            if consume and (consume['skill_id'] == sid or sid in consume.get('additional_skill_ids', [])) and consume['event'] == event:
                schedule(t, 4, 'buff_consume', (eid, consume['stacks'], cast_id))
        for ap in skills[sid]['applications']:
            if ap['trigger'] == event:
                apply_effect(ap['effect_id'], t, sid, cast_id)

    def record_damage(t, base, snapshot, sid, cast_id, instance=None, *, evaluated_amount=None, hit_index=None, weight=1):
        if sid not in d['output_skill_ids']:
            return
        amount = evaluated_amount if evaluated_amount is not None else max(0, base + snapshot['damage_flat']) * (1 + snapshot['damage_increased']) * snapshot['damage_multiplier']
        amount *= weight
        if not math.isfinite(amount) or amount < 0:
            raise InputError('calculation.damage', '计算结果必须为有限数值')
        row = dict(event_id=f'damage-{len(damage) + 1}', t=t, amount=amount,
                   owner_skill_id=sid, cast_id=cast_id, instance_id=instance.instance_id if instance else None,
                   component='periodic' if instance else 'hit')
        if instance:
            row['effect_id'] = instance.effect_id
        if hit_index is not None:
            row['hit_index'] = hit_index
        damage.append(row)

    for sid, sk in skills.items():
        if 'charges' in sk:
            log_charge(0, sid, 'charge_initial')
            for _ in range(sk['charges']['max'] - states[sid].charges):
                begin_recovery(0, sid)
    automation = Automation(d, states, casts, buffs, schedule, lambda: (stats, busy_until, timers), action_duration=(provider.action_at if provider and hasattr(provider, 'action_at') else None),
                            recovery_duration=(provider.recovery_at if provider and hasattr(provider, 'recovery_at') else None))
    for index, tr in enumerate(d['tracks']):
        for t in tr['manual_times_s']:
            schedule(t, 1, 'start', (tr['skill_id'], 'manual', index))
    for request in d.get('triggered_casts', []):
        schedule(request['start_s'], 1.5, 'triggered_cast', request)
    automation.initialize()

    current_t, high_phase = None, 0
    for window in d.get('state_windows', []):
        schedule(window['start_s'], 5, 'buff_apply', (window['effect_id'], None))

    while events:
        t, phase, _, kind, payload = heapq.heappop(events)
        if current_t != t:
            automation.follow_times.discard(current_t)
            current_t, high_phase = t, phase
        else:
            high_phase = max(high_phase, phase)
        if kind == 'auto_wake':
            automation.wake(t, phase)
            continue
        if kind == 'auto_follow':
            automation.follow(t, payload)
            continue
        if kind == 'auto_plan':
            automation.plan(t)
            continue
        if kind == 'timer_ready':
            timer, generation = payload
            if not timer.active or generation != timer.generation:
                continue
            timer.active = False
            sid, st = timer.skill_id, states[timer.skill_id]
            if timer.kind == 'cooldown':
                state_events.append(dict(t=t, skill_id=sid, kind='cooldown_ready', progress=1, remaining_s=0))
            else:
                st.charges += 1
                log_charge(t, sid, 'charge_ready', timer.cast_id)
                cfg = skills[sid]['charges']
                if cfg['recovery_mode'] == 'sequential':
                    st.recovery_queue.popleft()
                    if st.recovery_queue:
                        new_timer(t, sid, 'charge', cfg['recovery_s'], st.recovery_queue[0])
        elif kind == 'triggered_cast':
            request = payload
            sid = request['skill_id']
            index = next((i for i,tr in enumerate(d['tracks']) if tr['skill_id'] == sid), -1)
            tr = dict(skill_id=sid, manual_times_s=[])
            target, reasons, _ = automation.candidate(index, tr, dict(mode='interval', start_s=t, end_s=t+1), t, t)
            effect = request.get('require_buff_id')
            if effect and not any(clock(layer.segment_s+request.get('min_age_s', 0)) <= t for layer in buffs.active(effect)):
                reasons.append('trigger_condition')
            execute = target <= t and not reasons
            automation.attempts.append(dict(skill_id=sid, track_index=index, t=t, rule='triggered', executed=execute, reasons=reasons or ([] if execute else ['not_due'])))
            if execute:schedule(t, 1, 'start', (sid, 'triggered', index))
        elif kind == 'start':
            sid, source, track_index, *followed = payload
            sk, st = skills[sid], states[sid]
            conflicts = []
            if not sk['instant'] and t < busy_until:
                conflicts.append('action_busy')
            if 'cooldown' in sk and (t < st.ready_at or st.pending_activations):
                conflicts.append('cooldown')
            if 'charges' in sk and st.charges == 0:
                conflicts.append('no_charge')
            duration = provider.action_at(sid, sk, stats) if provider and hasattr(provider, 'action_at') else (0 if sk['instant'] else sk['base_action_s'] / stats[sk['action_speed_stat']])
            end = clock(t + duration)
            activation = clock(end + sk['activation_delay_s'])
            cast_id = f'cast-{len(casts) + 1}'
            cast = dict(cast_id=cast_id, skill_id=sid, source=source, requested_start_s=t,
                        start_s=t, action_end_s=end, activation_s=activation,
                        activated=False, forced=bool(conflicts), conflicts=conflicts)
            casts.append(cast)
            if provider and hasattr(provider, 'cast_started'):
                provider.cast_started(cast, stats)
            if automation.rules or automation.followers or source == 'triggered':
                cast['track_index'] = track_index
            if followed:
                cast['followed_cast_id'] = followed[0]
            if not sk['instant']:
                busy_until = max(busy_until, end)
            trigger(t, sid, 'start', cast_id)
            if 'cooldown' in sk:
                if sk['cooldown']['start'] == 'start':
                    start_cooldown(t, sid, cast_id)
                else:
                    st.pending_activations += 1
            if 'charges' in sk and st.charges:
                st.charges -= 1
                log_charge(t, sid, 'charge_spend', cast_id)
                if sk['charges']['recovery_start'] == 'start':
                    begin_recovery(t, sid, cast_id)
                else:
                    schedule(activation, 2, 'recovery_start', (sid, cast_id))
            elif 'charges' in sk:
                log_charge(t, sid, 'charge_forced', cast_id)
            schedule(activation, 2, 'activate', cast)
            automation.queue_followers(cast)
        elif kind == 'recovery_start':
            begin_recovery(t, *payload)
        elif kind == 'activate':
            cast = payload
            sid = cast['skill_id']
            sk, st = skills[sid], states[sid]
            cast['activated'] = True
            if 'cooldown' in sk and sk['cooldown']['start'] == 'activation':
                st.pending_activations -= 1
                start_cooldown(t, sid, cast['cast_id'])
            trigger(t, sid, 'activation', cast['cast_id'])
            if 'damage' in sk:
                hit = sk['damage']
                if 'hits' in hit:
                    for index, part in enumerate(hit['hits'], 1):
                        schedule(t + part['offset_s'], 3, 'hit', (cast, index, part['weight']))
                else:
                    schedule(t + hit['offset_s'], 3, 'hit', (cast, None, 1))
        elif kind == 'hit':
            cast, index, weight = payload
            sid = cast['skill_id']
            trigger(t, sid, 'hit', cast['cast_id'])
            if provider and hasattr(provider, 'hit_for_cast'):
                evaluated = provider.hit_for_cast(cast, stats)
            else:
                evaluated = provider.hit_at(sid, stats) if provider and hasattr(provider, 'hit_at') else None
            record_damage(t, skills[sid]['damage']['base'], stats, sid, cast['cast_id'],
                          evaluated_amount=evaluated, hit_index=index, weight=weight)
        elif kind == 'periodic_application':
            instance, eid = payload
            if instance.active or instance.pending:
                apply_effect(eid, t, instance.owner_skill_id, instance.cast_id, instance)
        elif kind == 'periodic_tick':
            instance, base = payload
            if not (instance.active or instance.pending):
                continue
            evaluated = base if instance.definition.get('amount_state') == 'fully_evaluated' else None
            record_damage(t, base, instance.snapshot, instance.owner_skill_id, instance.cast_id, instance, evaluated_amount=evaluated)
            for ap in d['effects'][instance.effect_id]['on_hit_applications']:
                apply_effect(ap['effect_id'], t, instance.owner_skill_id, instance.cast_id, instance)
        elif kind == 'periodic_commit':
            periodics.commit(*payload, t)
        elif kind == 'periodic_expire':
            periodics.remove(payload, t, 'expire')
        elif kind == 'buff_expire':
            buffs.expire(*payload, t)
            mark_rescale(t)
        elif kind == 'buff_consume':
            eid, count, cast_id = payload
            buffs.consume(eid, count, t, cast_id)
            mark_rescale(t)
        elif kind == 'buff_apply':
            eid, cast_id = payload
            buffs.apply(eid, t, cast_id)
            mark_rescale(t)
        elif kind == 'rescale':
            rescale_times.discard(t)
            stats = provider.stats_at(buffs.stats(), buffs) if provider else buffs.stats()
            for timer in timers:
                if not timer.active:
                    continue
                duration = effective(timer.base_s, timer.skill_id)
                if duration == timer.duration_s:
                    continue
                elapsed_progress = (t-timer.anchor_s)/timer.duration_s if timer.duration_s else 1
                timer.progress = min(1, max(0, timer.progress+elapsed_progress))
                timer.anchor_s, timer.duration_s = t, duration
                remaining, end = arm_timer(timer, t)
                state_events.append(dict(t=t, skill_id=timer.skill_id, kind=timer.kind+'_adjust',
                                         progress=timer.progress, remaining_s=remaining,
                                         ready_at_s=end, cast_id=timer.cast_id))
        automation.notify(t, high_phase)

    remaining = buffs.finish(horizon) + periodics.finish(horizon)
    continuous = []
    instances = {i.instance_id: i for i in periodics.instances}
    for span in buffs.intervals:
        instance = instances.get(span.get('instance_id'))
        if instance is None or instance.owner_skill_id not in d['output_skill_ids']:
            continue
        cfg = instance.definition
        if 'rate_per_s' not in cfg or span['end_s'] <= span['start_s']:
            continue
        snap = instance.snapshot
        rate = cfg['rate_per_s'] if cfg.get('amount_state') == 'fully_evaluated' else max(0, cfg['rate_per_s'] + snap['damage_flat']) * (1 + snap['damage_increased']) * snap['damage_multiplier']
        amount = rate * (span['end_s']-span['start_s'])
        if not math.isfinite(amount) or amount < 0:
            raise InputError('calculation.damage', '连续伤害必须为有限数值')
        continuous.append(dict(start_s=span['start_s'], end_s=span['end_s'], rate_per_s=rate, amount=amount,
                               owner_skill_id=instance.owner_skill_id, cast_id=instance.cast_id,
                               effect_id=instance.effect_id, instance_id=instance.instance_id))
    curves, summary = _aggregate(d, casts, damage, continuous)
    if periodics.definitions:
        summary['by_component'] = {kind: sum(h['amount'] for h in damage if h['component'] == kind)
                                   for kind in ('hit', 'periodic')}
        if any('rate_per_s' in cfg for cfg in periodics.definitions.values()):
            summary['by_component']['continuous'] = sum(h['amount'] for h in continuous)
        summary['by_effect'] = {eid: sum(h['amount'] for h in damage + continuous if h.get('effect_id') == eid)
                                for eid in periodics.definitions}
    output = dict(version='skilltimeline-result-v1', name=d['name'], casts=casts, attempts=automation.attempts,
                effect_events=buffs.events, effect_intervals=buffs.intervals, damage_events=damage, state_events=state_events,
                curves=curves, summary=summary, remaining_effects=remaining)
    if any('rate_per_s' in cfg for cfg in periodics.definitions.values()):
        output['continuous_damage'] = continuous
    return output


def _aggregate(d, casts, damage, continuous=()):
    settings = d['settings']
    times, prefix = [], [0]
    for hit in damage:
        times.append(hit['t'])
        prefix.append(prefix[-1] + hit['amount'])
        if not math.isfinite(prefix[-1]):
            raise InputError('calculation.total_damage', '累计伤害必须为有限数值')

    def cumulative(t):
        if t < 0:
            return 0
        t = clock(t)
        value = prefix[bisect_right(times, t)] + sum(s['rate_per_s'] * max(0, min(t, s['end_s'])-s['start_s']) for s in continuous)
        if not math.isfinite(value):
            raise InputError('calculation.total_damage', '累计伤害必须为有限数值')
        return value

    horizon, step = settings['observe_until_s'], settings['sample_step_s']
    samples = [clock(i * step) for i in range(math.floor(horizon / step) + 1)]
    if samples[-1] != horizon:
        samples.append(horizon)
    window = settings['dps_window_s']
    curves = dict(sample_times_s=samples, cumulative_damage=[cumulative(t) for t in samples],
                  rolling_dps=[(cumulative(t)-cumulative(clock(t-window)))/window for t in samples])
    if len(d['output_skill_ids']) > 1:
        curves['by_skill'] = {}
        for sid in d['output_skill_ids']:
            skill_curves, _ = _aggregate(dict(d, output_skill_ids=[sid]), casts,
                [h for h in damage if h['owner_skill_id']==sid],
                [h for h in continuous if h['owner_skill_id']==sid])
            curves['by_skill'][sid] = {key: skill_curves[key] for key in ('cumulative_damage','rolling_dps')}
    stop = settings['stop_cast_s']
    by_skill = {sid: dict(casts=0, damage=0) for sid in d['skills']}
    by_cast = {c['cast_id']: dict(damage=0) for c in casts}
    for c in casts:
        by_skill[c['skill_id']]['casts'] += 1
    for h in list(damage) + list(continuous):
        by_skill[h['owner_skill_id']]['damage'] += h['amount']
        by_cast[h['cast_id']]['damage'] += h['amount']
    summary = dict(stop_window_damage=cumulative(stop), observed_damage=cumulative(horizon),
                   stop_window_average_dps=cumulative(stop)/stop if stop else None,
                   observed_average_dps=cumulative(horizon)/horizon if horizon else None,
                   by_skill=by_skill, by_cast=by_cast)
    return curves, summary

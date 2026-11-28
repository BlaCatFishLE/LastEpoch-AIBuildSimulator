"""Finite periodic instances with immutable per-application snapshots."""

from dataclasses import dataclass
from copy import deepcopy

from .validation import clock


@dataclass
class Instance:
    effect_id: str
    instance_id: str
    owner_skill_id: str
    cast_id: str
    start_s: float
    end_s: float
    snapshot: dict
    parent: object = None
    active: bool = False
    pending: bool = True
    definition: dict = None


class Periodics:
    def __init__(self, definitions, schedule, events, intervals):
        self.definitions, self.schedule = definitions, schedule
        self.events, self.intervals = events, intervals
        self.instances = []
        self.shadow_time, self.shadow = None, []

    def projected(self, t):
        if self.shadow_time != t:
            self.shadow_time = t
            self.shadow = [i for i in self.instances if i.active and i.end_s > t]
            # Linked children of parents expiring now do not reserve future capacity.
            changed = True
            while changed:
                changed = False
                for instance in list(self.shadow):
                    if instance.parent and self.definitions[instance.effect_id]['remove_with_parent'] and instance.parent not in self.shadow:
                        self.shadow.remove(instance)
                        changed = True
        return self.shadow

    def record(self, instance, t, kind):
        row = dict(t=t, effect_id=instance.effect_id, instance_id=instance.instance_id,
                   kind=kind, stacks=sum(i.active and i.effect_id == instance.effect_id for i in self.instances),
                   cast_id=instance.cast_id, end_s=instance.end_s)
        if kind == 'apply':
            row.update(owner_skill_id=instance.owner_skill_id, snapshot=dict(instance.snapshot),
                       parent_instance_id=instance.parent.instance_id if instance.parent else None)
        self.events.append(row)

    def remove(self, instance, t, reason):
        if not instance.active and not instance.pending:
            return
        was_active = instance.active
        if instance.pending:
            instance.active, instance.pending = True, False
            self.record(instance, t, 'apply')
            was_active = True
        instance.active = instance.pending = False
        if was_active:
            self.intervals.append(dict(effect_id=instance.effect_id, instance_id=instance.instance_id,
                                       start_s=instance.start_s, end_s=t, stacks=1, end_reason=reason,
                                       planned_end_s=instance.end_s, owner_skill_id=instance.owner_skill_id,
                                       cast_id=instance.cast_id))
            self.record(instance, t, reason)
        for child in self.instances:
            if child.parent is instance and self.definitions[child.effect_id]['remove_with_parent']:
                self.remove(child, t, 'replace' if reason != 'expire' else 'expire')

    def plan(self, eid, t, sid, cast_id, snapshot, parent=None, *, definition=None):
        """Reserve capacity now, settle old/new same-time hits, commit lifetime later."""
        cfg = dict(self.definitions[eid])
        if definition is not None:cfg.update(definition)
        shadow = self.projected(t)
        same = [i for i in shadow if i.effect_id == eid]
        removals, new_specs = [], []
        reserve = not (cfg['remove_with_parent'] and parent and parent not in shadow)
        policy = cfg['instance_policy'] if reserve else 'coexist'
        end = clock(t + cfg['duration_s'])
        if policy == 'replace':
            removals = [(i, 'replace') for i in shadow if self.definitions[i.effect_id]['replacement_key'] == cfg['replacement_key']]
        elif policy == 'stack':
            if len(same) >= cfg['max_stacks']:
                if cfg['at_cap'] == 'ignore' or cfg['refresh'] == 'none':
                    return
                selected = same if cfg['at_cap'] == 'refresh_all' else same[:1]
                removals = [(i, 'refresh') for i in selected]
                new_specs = [(i.owner_skill_id, i.cast_id, i.snapshot, i.parent, end) for i in selected]
            elif same and cfg['expiry'] == 'shared':
                if cfg['refresh'] == 'reset':
                    removals = [(i, 'refresh') for i in same]
                    new_specs = [(i.owner_skill_id, i.cast_id, i.snapshot, i.parent, end) for i in same]
                else:
                    end = same[0].end_s
        capped = policy == 'stack' and len(same) >= cfg['max_stacks']
        if not capped:
            new_specs.append((sid, cast_id, snapshot, parent, end))
        for old, _ in removals:
            shadow.remove(old)
        dropped = [old for old, _ in removals]
        for old in dropped:
            for child in list(shadow):
                if child.parent is old and self.definitions[child.effect_id]['remove_with_parent']:
                    shadow.remove(child)
                    dropped.append(child)
        created = []
        for owner, origin_cast, snap, origin_parent, planned_end in new_specs:
            instance = Instance(eid, f'periodic-{len(self.instances)+1}', owner, origin_cast,
                                t, planned_end, dict(snap), origin_parent)
            instance.definition = deepcopy(cfg)
            self.instances.append(instance)
            if reserve:
                shadow.append(instance)
            created.append(instance)
            for ap in cfg.get('applications', []):
                if ap['offset_s'] == 0:
                    self.schedule(t, 2, 'periodic_application', (instance, ap['effect_id']))
            # A first tick at activation belongs to the hit phase, before expiry/refresh.
            for tick in cfg['ticks']:
                if tick['offset_s'] == 0 and t < instance.end_s:
                    self.schedule(t, 3, 'periodic_tick', (instance, tick['base']))
        self.schedule(t, 5, 'periodic_commit', (removals, created))

    def commit(self, removals, created, t):
        for old, reason in removals:
            self.remove(old, t, reason)
        for instance in created:
            if not instance.pending:
                continue
            instance.pending, instance.active = False, True
            self.record(instance, t, 'apply')
            parent = instance.parent
            if parent and not (parent.active or parent.pending) and self.definitions[instance.effect_id]['remove_with_parent']:
                self.remove(instance, t, 'replace')
                continue
            self.schedule(instance.end_s, 4, 'periodic_expire', instance)
            for ap in instance.definition.get('applications', []):
                when = clock(t + ap['offset_s'])
                if ap['offset_s'] > 0 and when < instance.end_s:
                    self.schedule(when, 2, 'periodic_application', (instance, ap['effect_id']))
            for tick in instance.definition['ticks']:
                when = clock(t + tick['offset_s'])
                if tick['offset_s'] > 0 and when < instance.end_s:
                    self.schedule(when, 3, 'periodic_tick', (instance, tick['base']))

    def finish(self, horizon):
        remaining = []
        for instance in self.instances:
            if instance.active:
                self.intervals.append(dict(effect_id=instance.effect_id, instance_id=instance.instance_id,
                                           start_s=instance.start_s, end_s=horizon, stacks=1,
                                           end_reason='observation_end', planned_end_s=instance.end_s,
                                           owner_skill_id=instance.owner_skill_id, cast_id=instance.cast_id))
                remaining.append(dict(effect_id=instance.effect_id, instance_id=instance.instance_id,
                                      stacks=1, end_s=instance.end_s, remaining_s=clock(instance.end_s-horizon),
                                      owner_skill_id=instance.owner_skill_id, cast_id=instance.cast_id,
                                      snapshot=dict(instance.snapshot)))
        return remaining

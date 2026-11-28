"""Normalized skill bindings. Adapters own game data; the engine owns time."""
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Callable, Protocol


@dataclass
class SkillSnapshot:
    """Effective seconds and fully evaluated damage at one state.

    Periodic definitions are copied by Periodics when an instance begins.
    hit_amount is a final amount, so the engine must not multiply it again.
    """
    action_s: float
    recovery_s: float | None = None
    effects: dict = field(default_factory=dict)
    hit_amount: float | None = None


@dataclass
class SkillBinding:
    skill_id: str
    definition: dict
    effects: dict
    evaluate: Callable[[dict], SkillSnapshot]
    source: dict
    damage_supported: bool
    control_effects: list = field(default_factory=list)
    consumes_next_cast: bool = False
    blocked_reason: str = ''


class BoundSkills:
    """Assemble all roles through one definition and evaluation path."""
    def __init__(self, primary_skill_id, bindings):
        self.primary_skill_id = primary_skill_id
        self.skills, self.effect_owners = {}, {}
        for binding in bindings:
            if binding.skill_id in self.skills:
                raise ValueError('重复技能绑定：' + binding.skill_id)
            self.skills[binding.skill_id] = binding
            for eid in binding.effects:
                if eid in self.effect_owners:
                    raise ValueError('效果需要唯一来源身份：' + eid)
                self.effect_owners[eid] = binding.skill_id

    def attach(self, template):
        document = deepcopy(template)
        document['skills'], document['effects'] = {}, {}
        for sid, binding in self.skills.items():
            document['skills'][sid] = deepcopy(binding.definition)
            document['effects'].update(deepcopy(binding.effects))
        return document

    def evaluate(self, context):
        return {sid: binding.evaluate(context) for sid, binding in self.skills.items()}

    def effect_at(self, eid, snapshots):
        owner = self.effect_owners.get(eid)
        return snapshots[owner].effects.get(eid) if owner else None

    def controls_for(self, skill_ids):
        return {effect['control'] for sid in skill_ids for effect in self.skills[sid].control_effects}

    def require_available(self, skill_ids):
        for sid in skill_ids:
            if self.skills[sid].blocked_reason:
                raise ValueError(self.skills[sid].blocked_reason)

    def metadata(self):
        return dict(schema='skilltimeline-skill-bindings-v1', primary_skill_id=self.primary_skill_id,
            skills=[dict(skill_id=sid, role='primary' if sid == self.primary_skill_id else 'auxiliary',
                damage_supported=b.damage_supported, effect_ids=list(b.effects),
                control_effects=deepcopy(b.control_effects), source=deepcopy(b.source))
                for sid, b in self.skills.items()])


class RuntimeProvider(Protocol):
    """Engine boundary; synthetic documents may omit a provider entirely."""
    def stats_at(self, stats: dict, buffs) -> dict: ...
    def action_at(self, sid: str, skill: dict, stats: dict) -> float: ...
    def recovery_at(self, sid: str, base_s: float, stats: dict) -> float: ...
    def effect_at(self, eid: str, stats: dict) -> dict | None: ...
    def hit_at(self, sid: str, stats: dict) -> float | None: ...

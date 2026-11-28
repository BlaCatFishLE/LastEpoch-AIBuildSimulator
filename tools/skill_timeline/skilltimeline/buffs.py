"""Small Buff store: layer lifetimes, modifiers and chart intervals."""

from dataclasses import dataclass
import math

from .validation import InputError, clock


@dataclass
class Layer:
    effect_id: str
    instance_id: str
    end_s: float
    segment_s: float
    cast_id: str | None
    generation: int = 0
    active: bool = True


class Buffs:
    def __init__(self, definitions, base_stats, schedule):
        self.definitions, self.base, self.schedule = definitions, base_stats, schedule
        self.layers = []
        self.events, self.intervals = [], []

    def active(self, eid):
        return [layer for layer in self.layers if layer.active and layer.effect_id == eid]

    def stats(self):
        adds = {key: 0 for key in self.base}
        multipliers = {key: 1 for key in self.base}
        for layer in self.layers:
            if not layer.active:
                continue
            for mod in self.definitions[layer.effect_id]['modifiers']:
                if mod['op'] == 'add':
                    adds[mod['stat']] += mod['value']
                else:
                    multipliers[mod['stat']] *= mod['value']
        result = {key: (base + adds[key]) * multipliers[key] for key, base in self.base.items()}
        for key, value in result.items():
            if not math.isfinite(value):
                raise InputError('effects.modifiers.' + key, '组合属性必须有限')
            if key.endswith('speed_multiplier') and value <= 0:
                raise InputError('effects.modifiers.' + key, '速度倍率必须为正')
            if key == 'cooldown_reduction' and not 0 <= value <= 1:
                raise InputError('effects.modifiers.' + key, '冷却缩减应在0到1之间')
            if key == 'cooldown_recovery' and value < 0:
                raise InputError('effects.modifiers.' + key, '冷却恢复不能为负')
            if (key == 'damage_increased' and value < -1) or (key == 'damage_multiplier' and value < 0):
                raise InputError('effects.modifiers.' + key, '伤害修正超出范围')
        return result

    def record(self, layer, t, kind, cast_id=None):
        self.events.append(dict(t=t, effect_id=layer.effect_id, instance_id=layer.instance_id,
                                kind=kind, stacks=len(self.active(layer.effect_id)),
                                cast_id=cast_id, end_s=layer.end_s))

    def segment(self, layer, t, reason):
        self.intervals.append(dict(effect_id=layer.effect_id, instance_id=layer.instance_id,
                                   start_s=layer.segment_s, end_s=t, stacks=1,
                                   end_reason=reason, planned_end_s=layer.end_s))
        layer.segment_s = t

    def remove(self, layer, t, reason, cast_id=None):
        if layer.active:
            self.segment(layer, t, reason)
            layer.active = False
            self.record(layer, t, reason, cast_id)

    def expire(self, layer, generation, t):
        if layer.active and layer.generation == generation:
            self.remove(layer, t, 'expire')

    def arm(self, layer):
        layer.generation += 1
        self.schedule(layer.end_s, 4, 'buff_expire', (layer, layer.generation))

    def add_layer(self, eid, t, end, cast_id):
        layer = Layer(eid, f'buff-{len(self.layers)+1}', clock(end), t, cast_id)
        self.layers.append(layer)
        self.arm(layer)
        self.record(layer, t, 'apply', cast_id)
        return layer

    def refresh_layers(self, layers, t, cfg, cast_id):
        if not layers or cfg['refresh'] == 'none':
            return
        for layer in layers:
            self.segment(layer, t, 'refresh')
            layer.end_s = clock(t + cfg['duration_s']) if cfg['refresh'] == 'reset' else clock(layer.end_s + cfg['duration_s'])
            self.arm(layer)
            self.record(layer, t, 'refresh', cast_id)

    def apply(self, eid, t, cast_id):
        cfg = self.definitions[eid]
        layers = self.active(eid)
        policy = cfg['instance_policy']
        if policy == 'replace':
            for other in self.layers:
                if other.active and other.effect_id != eid and self.definitions[other.effect_id]['replacement_key'] == cfg['replacement_key']:
                    self.remove(other, t, 'replace', cast_id)
            if layers:
                self.refresh_layers(layers, t, cfg, cast_id)
                return
        if policy == 'stack':
            if len(layers) >= cfg['max_stacks']:
                if cfg['at_cap'] == 'refresh_all':
                    self.refresh_layers(layers, t, cfg, cast_id)
                elif cfg['at_cap'] == 'refresh_oldest':
                    self.refresh_layers(layers[:1], t, cfg, cast_id)
                return
            if cfg['expiry'] == 'shared' and layers:
                self.refresh_layers(layers, t, cfg, cast_id)
                self.add_layer(eid, t, layers[0].end_s, cast_id)
                return
        self.add_layer(eid, t, t + cfg['duration_s'], cast_id)

    def consume(self, eid, count, t, cast_id):
        for layer in self.active(eid)[:count]:
            self.remove(layer, t, 'consume', cast_id)

    def finish(self, horizon):
        remaining = []
        for layer in self.layers:
            if layer.active:
                self.segment(layer, horizon, 'observation_end')
                remaining.append(dict(effect_id=layer.effect_id, instance_id=layer.instance_id,
                                      stacks=1, end_s=layer.end_s, remaining_s=clock(layer.end_s-horizon)))
        return remaining

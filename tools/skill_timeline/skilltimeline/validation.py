"""Validate manual casts, Buffs, periodic effects and DoT (stage 3)."""

from copy import deepcopy
import math


class InputError(ValueError):
    def __init__(self, field, message):
        self.field = field
        super().__init__(f'{field}: {message}')


def clock(t):
    """One picosecond normalization, independent of chart sampling."""
    return round(t, 12)


def validate(document):
    def fail(path, message):
        raise InputError(path, message)

    def obj(value, path):
        if not isinstance(value, dict):
            fail(path, '应为对象')
        return value

    def array(value, path):
        if not isinstance(value, list):
            fail(path, '应为数组')
        return value

    def num(value, path, low=0, positive=False):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            fail(path, '应为有限数值')
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite or value < low or (positive and clock(value) <= 0):
            fail(path, '数值超出范围或不是有限数值')
        return value

    d = deepcopy(obj(document, '$'))
    if d.get('version') != 'skilltimeline-input-v1':
        fail('version', '需要 skilltimeline-input-v1')
    if not isinstance(d.get('name'), str):
        fail('name', '应为字符串')
    settings = obj(d.get('settings'), 'settings')
    for key in ('stop_cast_s', 'observe_until_s'):
        settings[key] = clock(num(settings.get(key), 'settings.' + key))
    if settings['observe_until_s'] < settings['stop_cast_s']:
        fail('settings.observe_until_s', '不能早于停止施法时间')
    for key, default in [('dps_window_s', 1), ('sample_step_s', .5)]:
        settings[key] = clock(num(settings.get(key, default), 'settings.' + key, positive=True))
    initial = obj(d.setdefault('initial', {}), 'initial')
    initial_buffs = array(initial.setdefault('buffs', []), 'initial.buffs')
    stats = obj(initial.setdefault('stats', {}), 'initial.stats')
    defaults = dict(cast_speed_multiplier=1, attack_speed_multiplier=1,
                    cooldown_reduction=0, cooldown_recovery=0, damage_flat=0,
                    damage_increased=0, damage_multiplier=1)
    for key in stats:
        if key not in defaults:
            fail('initial.stats.' + key, '未知属性')
    for key, default in defaults.items():
        low = -1 if key == 'damage_increased' else (-math.inf if key == 'damage_flat' else 0)
        stats[key] = num(stats.get(key, default), 'initial.stats.' + key, low=low,
                         positive=key.endswith('speed_multiplier'))
    if stats['cooldown_reduction'] > 1:
        fail('initial.stats.cooldown_reduction', '应在0到1之间')
    effects = obj(d.setdefault('effects', {}), 'effects')
    for eid, ef in effects.items():
        p = 'effects.' + eid
        obj(ef, p)
        if ef.get('kind') not in ('buff', 'periodic'):
            fail(p + '.kind', '需要buff或periodic')
        ef['duration_s'] = clock(num(ef.get('duration_s'), p + '.duration_s'))
        if ef.get('owner_scope') not in ('actor', 'target'):
            fail(p + '.owner_scope', '需要actor或target')
        if ef.get('instance_policy') not in ('replace', 'coexist', 'stack'):
            fail(p + '.instance_policy', '需要replace/coexist/stack')
        if ef['kind'] == 'periodic':
            ef.setdefault('refresh', 'reset')
        if ef.get('refresh') not in ('reset', 'extend', 'none'):
            fail(p + '.refresh', '需要reset/extend/none')
        if ef['kind'] == 'periodic':
            if ef.get('amount_state', 'base') not in ('base', 'fully_evaluated'):
                fail(p + '.amount_state', '需要base或fully_evaluated')
            if ef['refresh'] == 'extend':
                fail(p + '.refresh', '本版持续伤害刷新支持reset或none，extend需额外定义延长后的跳伤安排')
            if ef['duration_s'] <= 0:
                fail(p + '.duration_s', '持续伤害时长必须为正')
            if not isinstance(ef.setdefault('remove_with_parent', False), bool):
                fail(p + '.remove_with_parent', '应为布尔值')
            if ef.get('modifiers') or 'consume_on' in ef:
                fail(p, '持续伤害使用ticks和快照；属性修正/消耗请定义为Buff')
            if 'rate_per_s' in ef:
                ef['rate_per_s'] = num(ef['rate_per_s'], p + '.rate_per_s')
            for i, ap in enumerate(array(ef.get('applications', []), p + '.applications')):
                q = f'{p}.applications[{i}]'
                obj(ap, q)
                if not isinstance(ap.get('effect_id'), str) or ap['effect_id'] not in effects:
                    fail(q + '.effect_id', '找不到效果定义')
                ap['offset_s'] = clock(num(ap.get('offset_s'), q + '.offset_s'))
                if ap['offset_s'] >= ef['duration_s']:
                    fail(q + '.offset_s', '施加时点必须早于实例结束')
            for i, tick in enumerate(array(ef.get('ticks'), p + '.ticks')):
                q = f'{p}.ticks[{i}]'
                obj(tick, q)
                tick['offset_s'] = clock(num(tick.get('offset_s'), q + '.offset_s'))
                if tick['offset_s'] >= ef['duration_s']:
                    fail(q + '.offset_s', '必须早于实例结束；不自动补尾跳')
                tick['base'] = num(tick.get('base'), q + '.base')
            for i, ap in enumerate(array(ef.setdefault('on_hit_applications', []), p + '.on_hit_applications')):
                q = f'{p}.on_hit_applications[{i}]'
                obj(ap, q)
                if not isinstance(ap.get('effect_id'), str) or ap['effect_id'] not in effects:
                    fail(q + '.effect_id', '找不到效果定义')
        if not isinstance(ef.setdefault('replacement_key', eid), str):
            fail(p + '.replacement_key', '应为字符串')
        if ef['instance_policy'] == 'stack':
            cap = ef.get('max_stacks')
            if isinstance(cap, bool) or not isinstance(cap, int) or cap < 1:
                fail(p + '.max_stacks', '应为正整数')
            if ef.get('expiry') not in ('independent', 'shared'):
                fail(p + '.expiry', '需要independent或shared')
            if ef.get('at_cap') not in ('ignore', 'refresh_oldest', 'refresh_all'):
                fail(p + '.at_cap', '需要ignore/refresh_oldest/refresh_all')
            if ef['expiry'] == 'shared' and ef['at_cap'] == 'refresh_oldest':
                fail(p + '.at_cap', '共享到期请使用refresh_all或ignore')
        for i, mod in enumerate(array(ef.setdefault('modifiers', []), p + '.modifiers')):
            q = f'{p}.modifiers[{i}]'
            obj(mod, q)
            if mod.get('stat') not in defaults:
                fail(q + '.stat', '未知属性')
            if ef['owner_scope'] == 'target' and not mod['stat'].startswith('damage_'):
                fail(q + '.stat', '本版目标Buff仅支持伤害修正')
            if mod.get('op') not in ('add', 'multiply'):
                fail(q + '.op', '需要add或multiply')
            num(mod.get('value'), q + '.value', low=0 if mod['op'] == 'multiply' else -math.inf)
    for i, seed in enumerate(initial_buffs):
        p = f'initial.buffs[{i}]'
        obj(seed, p)
        eid = seed.get('effect_id')
        if not isinstance(eid, str) or eid not in effects or effects[eid]['kind'] != 'buff':
            fail(p + '.effect_id', '找不到Buff定义')
        seed['remaining_s'] = clock(num(seed.get('remaining_s'), p + '.remaining_s'))
        count = seed.setdefault('stacks', 1)
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            fail(p + '.stacks', '应为正整数')
        cap = effects[eid].get('max_stacks', 1) if effects[eid]['instance_policy'] != 'coexist' else count
        if count > cap:
            fail(p + '.stacks', '超过允许层数')
    skills = obj(d.get('skills'), 'skills')
    for sid, raw in skills.items():
        p = 'skills.' + sid
        sk = obj(raw, p)
        if not isinstance(sk.get('instant'), bool):
            fail(p + '.instant', '应为布尔值')
        for key in ('base_action_s', 'activation_delay_s'):
            sk[key] = clock(num(sk.get(key), p + '.' + key))
        if sk['instant'] and sk['base_action_s'] != 0:
            fail(p + '.base_action_s', '瞬发动作时间必须为0')
        if sk.get('action_speed_stat') not in ('cast_speed_multiplier', 'attack_speed_multiplier'):
            fail(p + '.action_speed_stat', '需要指定攻击速度或施法速度倍率')
        for i, ap in enumerate(array(sk.setdefault('applications', []), p + '.applications')):
            q = f'{p}.applications[{i}]'
            obj(ap, q)
            if not isinstance(ap.get('effect_id'), str) or ap['effect_id'] not in effects:
                fail(q + '.effect_id', '找不到效果定义')
            if ap.get('trigger') not in ('start', 'activation', 'hit'):
                fail(q + '.trigger', '需要start、activation或hit')
            if ap['trigger'] == 'hit' and 'damage' not in sk:
                fail(q + '.trigger', '没有命中定义，无法触发hit效果')
        if 'cooldown' in sk and 'charges' in sk:
            fail(p, 'cooldown和charges不能同时配置')
        if 'cooldown' in sk:
            cd = obj(sk['cooldown'], p + '.cooldown')
            cd['base_s'] = num(cd.get('base_s'), p + '.cooldown.base_s')
            if cd.get('start') not in ('start', 'activation'):
                fail(p + '.cooldown.start', '需要start或activation')
        if 'charges' in sk:
            ch = obj(sk['charges'], p + '.charges')
            for key, default in [('max', None), ('initial', ch.get('max'))]:
                value = ch.get(key, default)
                if isinstance(value, bool) or not isinstance(value, int) or value < (1 if key == 'max' else 0):
                    fail(p + '.charges.' + key, '充能数量应为合法整数')
                ch[key] = value
            if ch['initial'] > ch['max']:
                fail(p + '.charges.initial', '不能超过最大充能')
            ch['recovery_s'] = num(ch.get('recovery_s'), p + '.charges.recovery_s')
            if ch.get('recovery_start') not in ('start', 'activation'):
                fail(p + '.charges.recovery_start', '需要start或activation')
            if ch.get('recovery_mode') not in ('sequential', 'parallel'):
                fail(p + '.charges.recovery_mode', '需要sequential或parallel')
        if 'damage' in sk:
            hit = obj(sk['damage'], p + '.damage')
            if hit.get('kind') != 'hit':
                fail(p + '.damage.kind', '技能直接伤害请使用hit，持续伤害由periodic效果定义')
            hit['base'] = num(hit.get('base'), p + '.damage.base')
            hit['offset_s'] = clock(num(hit.get('offset_s', 0), p + '.damage.offset_s'))
            if 'hits' in hit:
                path = p + '.damage.hits'
                parts = array(hit['hits'], path)
                if not parts:
                    fail(path, '至少需要一段命中')
                for i, part in enumerate(parts):
                    q = f'{path}[{i}]'
                    obj(part, q)
                    part['offset_s'] = clock(num(part.get('offset_s'), q + '.offset_s'))
                    part['weight'] = num(part.get('weight'), q + '.weight')
                hit['offset_s'] = min(part['offset_s'] for part in parts)
    for eid, ef in effects.items():
        if 'consume_on' in ef:
            p = 'effects.' + eid + '.consume_on'
            con = obj(ef['consume_on'], p)
            if not isinstance(con.get('skill_id'), str) or con['skill_id'] not in skills:
                fail(p + '.skill_id', '找不到技能定义')
            if con.get('event') not in ('start', 'activation', 'hit'):
                fail(p + '.event', '需要start/activation/hit')
            for i, sid in enumerate(array(con.get('additional_skill_ids', []), p + '.additional_skill_ids')):
                if not isinstance(sid, str) or sid not in skills:
                    fail(p + f'.additional_skill_ids[{i}]', '找不到技能定义')
            count = con.get('stacks')
            if isinstance(count, bool) or not isinstance(count, int) or count < 1:
                fail(p + '.stacks', '应为正整数')
    follow_edges = {}
    for i, tr in enumerate(array(d.get('tracks'), 'tracks')):
        p = f'tracks[{i}]'
        obj(tr, p)
        if not isinstance(tr.get('skill_id'), str) or tr['skill_id'] not in skills:
            fail(p + '.skill_id', '找不到技能定义')
        if 'auto' in tr:
            rule = obj(tr['auto'], p + '.auto')
            if rule.get('mode') not in ('fastest', 'on_ready', 'interval', 'maintain_buff', 'after_skill'):
                fail(p + '.auto.mode', '未知自动释放规则')
            for key, default in [('start_s', 0), ('end_s', settings['stop_cast_s'])]:
                rule[key] = clock(num(rule.get(key, default), p + '.auto.' + key))
            rule['end_s'] = min(rule['end_s'], settings['stop_cast_s'])
            if rule['end_s'] < rule['start_s']:
                fail(p + '.auto.end_s', '不能早于启用时间')
            if rule['mode'] == 'interval':
                rule['interval_s'] = clock(num(rule.get('interval_s'), p + '.auto.interval_s', positive=True))
            if rule['mode'] == 'after_skill':
                previous = rule.get('after_skill_id')
                if not isinstance(previous, str) or previous not in skills or previous == tr['skill_id']:
                    fail(p + '.auto.after_skill_id', '请选择另一个已定义的前置技能')
                if rule['start_s'] < rule['end_s']:
                    follow_edges.setdefault(previous, set()).add(tr['skill_id'])
            if rule['mode'] == 'maintain_buff':
                eid = rule.get('buff_id')
                if not isinstance(eid, str) or eid not in effects or effects[eid]['kind'] != 'buff':
                    fail(p + '.auto.buff_id', '请选择一个已定义的Buff')
                sk = skills[tr['skill_id']]
                if not any(ap['effect_id'] == eid for ap in sk['applications']):
                    fail(p + '.auto.buff_id', '该技能无法直接建立或刷新此Buff')
                if effects[eid]['duration_s'] <= 0:
                    fail(p + '.auto.buff_id', '维护的Buff必须有正持续时间')
        for j, t in enumerate(array(tr.get('manual_times_s'), p + '.manual_times_s')):
            t = clock(num(t, f'{p}.manual_times_s[{j}]'))
            if t >= settings['stop_cast_s']:
                fail(f'{p}.manual_times_s[{j}]', '开始释放时间必须早于stop_cast_s')
            tr['manual_times_s'][j] = t
    if follow_edges:
        # A skill must never cause its own activation again through a chain.
        pending = {sid: 0 for sid in skills}
        for followers in follow_edges.values():
            for sid in followers:
                pending[sid] += 1
        ready = [sid for sid in pending if pending[sid] == 0]
        visited = 0
        while ready:
            sid = ready.pop()
            visited += 1
            for follower in follow_edges.get(sid, ()):
                pending[follower] -= 1
                if pending[follower] == 0:
                    ready.append(follower)
        if visited != len(skills):
            fail('tracks.auto.after_skill_id', '紧接技能的规则不能循环')
    for i, sid in enumerate(array(d.get('output_skill_ids'), 'output_skill_ids')):
        if not isinstance(sid, str) or sid not in skills:
            fail(f'output_skill_ids[{i}]', '找不到技能定义')
    for i, window in enumerate(array(d.get('state_windows', []), 'state_windows')):
        path = f'state_windows[{i}]'
        obj(window, path)
        eid = window.get('effect_id')
        if not isinstance(eid, str) or eid not in effects or effects[eid]['kind'] != 'buff':
            fail(path + '.effect_id', '状态窗口需要已定义的 Buff')
        window['start_s'] = clock(num(window.get('start_s'), path + '.start_s'))
        if window['start_s'] >= settings['stop_cast_s']:
            fail(path + '.start_s', '窗口开始必须早于停止施法时间')
    for i, request in enumerate(array(d.get('triggered_casts', []), 'triggered_casts')):
        path = f'triggered_casts[{i}]'
        obj(request, path)
        if request.get('skill_id') not in skills:
            fail(path + '.skill_id', '找不到触发技能')
        request['start_s'] = clock(num(request.get('start_s'), path + '.start_s'))
        if request['start_s'] >= settings['stop_cast_s']:
            fail(path + '.start_s', '触发必须早于停止施法时间')
        eid = request.get('require_buff_id')
        if eid is not None and (eid not in effects or effects[eid]['kind'] != 'buff'):
            fail(path + '.require_buff_id', '找不到前置状态')
        request['min_age_s'] = clock(num(request.get('min_age_s', 0), path + '.min_age_s'))
    # Explicit periodic application chains must be finite; no recursive damage DSL.
    visiting, visited = set(), set()
    def visit(eid):
        if eid in visiting:
            fail('effects.' + eid + '.on_hit_applications', '持续效果施加链不能循环')
        if eid in visited:
            return
        visiting.add(eid)
        for ap in effects[eid].get('on_hit_applications', []) + effects[eid].get('applications', []):
            if effects[ap['effect_id']]['kind'] == 'periodic':
                visit(ap['effect_id'])
        visiting.remove(eid)
        visited.add(eid)
    for eid, ef in effects.items():
        if ef['kind'] == 'periodic':
            visit(eid)
    return d

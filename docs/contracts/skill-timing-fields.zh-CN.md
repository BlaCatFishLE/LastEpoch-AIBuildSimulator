# 技能时序字段口径（skill-timing field contract）

日期：2026-11-15。状态：资料层字段契约（**不是**运行时生效规则）。
数据基线：`phase1-dataset-003` / 游戏 1.5.2 / Season 5，来源快照 `letools-v152-20261101`、`tunklab-v152-20261101`。
唯一机器可读注册表：[`tools/phase3/rules/skill-timing-v1.json`](../../../tools/phase3/rules/skill-timing-v1.json)。
本轮提取运行：[`reports/research/skill-timing/skill-timing-20261115-full/`](../../../reports/research/skill-timing/skill-timing-20261115-full/run.json)。
任务背景：[docs/tasks/all-skills-timing-execution-20261115.zh-CN.md](../../tasks/all-skills-timing-execution-20261115.zh-CN.md)。

本文只解释字段含义、单位、缺值规则与计算关系。游戏机制证据、用户裁决与实现进度的关系见
[coverage](coverage.zh-CN.md)、[questions](questions.zh-CN.md)、[integration-handoff](integration-handoff.zh-CN.md)。
外部机制证据：[docs/evidence/skill-timing/timing-mechanics-public-20261115.zh-CN.md](../../evidence/skill-timing/timing-mechanics-public-20261115.zh-CN.md)。

## 1. 生成与复现

```powershell
$py = "<bundled python>"
& $py tools/research/skill_timing/extract.py          # 生成 run 目录（只读数据基线）
& $py tools/research/skill_timing/build_registry.py   # 装配 skill-timing-v1.json
& $py tools/research/skill_timing/validate.py         # 资料完整性校验（非伤害回归）
```

- 工具只读打开 `data/releases/phase1-dataset-003/data.sqlite`（`mode=ro`）；不写回数据集。
- `extract.py` 输出 `catalog / player-skill-timing / associations / effects / timing-modifiers / derivations / coverage-summary / run` 八个文件到 `reports/research/skill-timing/<run-id>/`。
- `build_registry.py` 把 run 目录 + `tools/research/skill_timing/data/`（属性语义映射、人工 curation）装配为注册表；不复制大体积明细，按路径引用。
- `validate.py` 的 23 项检查覆盖稳定 ID 引用、重复项、单位、null 纪律、覆盖总数、8 样本、4 推导、运行时注册表关联与 locator 格式。结果写入 run 目录 `validation-report.json`。

## 2. 状态词表与 null 规则

每个可判定字段带 `status`，取值只有五个：

| 状态 | 含义 | 本任务的典型对象 |
|---|---|---|
| `confirmed` | 数据字段或用户裁决直接支持 | 用户确认的产品规则；目录中明确的布尔/数值字段（`flags.instantCastForPlayer` 等） |
| `derived` | 由已确认事实按文档公式算出，不是独立证据 | `base_rate_per_s`、`implied_recovery_s`、节点修正数值的解析 |
| `assumed` | 已按此建模、口径未验证 | 速度缩放适用性；Prepared Wards 无充能跳过（产品规则） |
| `unresolved` | 未确认、不进入最终值 | `cooldown.base_ms`（全空）、其余 CD 起算事件、装备绑定、召唤物绑定 |
| `not_applicable` | 该技能/效果确实没有该字段 | 被动树全局修正的“目标技能”字段（`target_scope=player_global`） |

**null 规则**：未知写 `null`，并用问题 ID（`Q-01`…`Q-16`）关联到 [questions](questions.zh-CN.md)；
不允许用 `0`、`1`、`""` 代替未知。有证据的无 CD 可以写 `0`，但必须同时给出依据字段。

**字段存在 ≠ 语义确认**：例如 182 条玩家技能都有 `cast_time_ms`，但“它是否等于受速度缩放的动作占用”仍是
`unresolved`；`cooldown_ms` 对全部 1,228 条技能为 `NULL`，**不能**解释为无 CD。

## 3. 单位约定

| 单位键 | 含义 |
|---|---|
| `*_ms` | 毫秒（`skills.cast_time_ms`、`skills.channel_time_ms`、`buffs.duration_ms` 等目录原值） |
| `*_s` | 秒（推导值、产品规则输入、组件 config 中的 `duration`/`interval`/`delay`） |
| `percent_increased` | **分数**：`effect_values.value_numeric=1.0` 表示 +100%；显示文本 `value.display="+100%"` 另存，不丢弃 |
| `charges` | 次数（`maxCharges`、`Charges` 节点修正） |
| `implied_recovery_s` | 秒；= 1 / `chargesGainedPerSecond`，是**候选 CD 周期**，不是已验证 CD |

## 4. `skills[]`（182 个玩家技能）

| 字段 | 含义 | 来源 | 状态 |
|---|---|---|---|
| `stable_id` | 稳定 ID（`skill:letools:LEAbilities.abilityList:<id>`） | `skills.entity_id` | confirmed |
| `source_skill_id` | 原始 ID（如 `me27`） | `skills.source_skill_id` | confirmed |
| `class` / `mastery` | 职业/专精（含 `branch_kind`、`is_base_branch`） | `skills.class_entity_id` / 关系表补全 | derived |
| `skill_type` | 目录分类：active/movement/channelled/summon/transform/internal | `skills.skill_type` | confirmed |
| `action.kind` | 动作种类：cast / attack / attack_or_spell / channel / movement / summon / transform / action | 标签（Melee/Throwing/Bow/Spell）+ `skill_type_basis` 标志 | derived |
| `action.cast_time_ms` | 目录动作时长（导入器映射自 `useDuration`） | `skills.cast_time_ms` | derived 原始字段；**不是动作时间**（外部已确认） |
| `action.instant_cast` | `instantCastForPlayer` | `skills.extensions.flags` | confirmed（与官方 “Can be cast instantly” 一致） |
| `action.use_delay` | 原始 `useDelay`（秒级小数） | `skills.extensions.useDelay` | derived 字段；语义 unresolved（Q-18） |
| `action.channel_time_ms` | 引导时长 | `skills.channel_time_ms` | 182/182 为 null → unresolved（Q-06） |
| `action.action_rate_as` / `speed_multiplier` / `speed_scaler` | 原始动作率相关字段 | `skills.extensions` | confirmed；`speedScaler` 2=AttackSpeed、3=CastSpeed（逆向证据） |
| `action.base_rate_per_s` | `as × speedMultiplier` | 推导（参考公式） | derived；与官方 Base Speed 27/27 相符 |
| `action.combo` | 连招标志、窗口、连招段 | `extensions.flags.comboAbility` / `comboAbilities` | derived；窗口单位 unresolved |
| `action.shared_cooldowns` | 共享冷却候选 | `extensions.sharedCooldownAbilities` | derived（只是线索，不能一律加互锁） |
| `cooldown.base_ms` | 基础冷却目录字段 | `skills.cooldown_ms` | 全 null → 字段 unresolved；冷却模型见 `cooldown.resolved_model`（=1/`chargesGainedPerSecond`，外部 29/29 相符） |
| `cooldown.resolved_model` | 冷却语义模型（charge_recovery / no_cooldown_candidate） | 充能字段推导 | derived；起算事件 unresolved（Q-01） |
| `charges.max_charges` / `regen_per_s` / `implied_recovery_s` | 充能与恢复 | `extensions.maxCharges` / `chargesGainedPerSecond` | derived；起算事件 unresolved；Q-05 |
| `duration` | 技能本体持续 | 目录无字段 | unresolved（实例/衍生效果见 effects） |
| `consumption.timeline_adapter` | 是否已被现有运行时注册表绑定 | `timeline-support-v1.json` | 当前绑定 4 个技能 |
| `consumption.single_cast_formula` | 单次公式支持状态 | 未逐一核实 | unresolved |
| `consumption.engine_capabilities_needed` | 排程所需引擎能力 | 由动作种类推导 | derived |

## 5. 计算关系（参考公式，口径来源注明）

```text
base_rate_per_s = as × speedMultiplier                     # 官方 Base Speed（27/27 适用技能相符）
cast_time_s     = 1 / (base_rate_per_s × (1 + Σincreased 速度修正))   # 速度聚合口径 derived
cooldown_s      = 1 / chargesGainedPerSecond               # maxCharges>0；官方 Cooldown 29/29 相符
有效冷却        = 基础冷却 / (1 + ΣICR)                     # ICR 公式：官方指南可算例（confirmed）
有效冷却(CDR)   = (base + Σflat) × (1 − CDR) / (1 + ICR)    # CDR 与 ICR 不同；仅本地逆向+用户实测（derived）
```

- **动作率/动作时间**：`base_rate_per_s` 与官方技能页 `Base Speed: N per second` 在 27/27 适用技能相符；
  且 `as × useDuration` 恒为 1.1（172/172 原始记录），因此 `as×speedMultiplier` 与 `1.1×speedMultiplier/useDuration`
  是同一口径的两种写法；`cast_time_ms = useDuration×1000` 只是原始字段。
  例外是引导技能（Base Speed 是引导跳率，如 Disintegrate 16.5/s）与无速度缩放的位移技能（Q-06）。
- **冷却**：`skills.cooldown_ms` 全 NULL 不代表无 CD；`maxCharges>0` 时冷却 = `1/chargesGainedPerSecond`，
  `maxCharges=0` 且速率为 0 才是无冷却候选。起算事件（开始释放/生效/结束）仍未确认（Q-01）。
- **CDR/ICR**：ICR 公式有官方游戏内指南可算例（Evade 4 s、每级 +0.5% ICR、100 级 ≈2.7 s）；
  CDR 的 `(1−CDR)` 乘算目前只有 BH 的本地逆向与用户实测支撑（Q-04）。
- 以上公式中 `status` 为 derived/confirmed 的部分依据外部证据文件；仍属“资料层推导”，不是游戏内实测。
- BH（`bh2`）另有历史 planner 参考式 `0.75/useDuration × speedMultiplier × 1.46667`，只适用于 BH 兼容逻辑，**不得推广到全技能**。
- `cast_time_ms`（来自 `useDuration`）与 `1/(as×speedMultiplier)` 对同一技能给出不同数值（例：`me27` 为 700 ms 与 ≈795 ms），
  并列记录；外部证据已确认 `cast_time_ms` 是原始 useDuration，不作为动作时间（Q-02）。
- 攻速/施法速度在**开始释放时**取值、CDR 变化立即调整剩余恢复并保持已完成百分比，属产品规则 PR-04。

## 6. `effects[]`

一个独立生命周期一条，分四类：

| kind | 记录来源 | 关键字段 |
|---|---|---|
| `buff` | `buffs` 264 条 | `duration{value_ms,basis,no_fixed_duration,status}`、`base_duration`、`stacks{max_stacks,basis,ui_max_instances}`、`lifecycle{no_fixed_duration,new_stacks_refresh_duration,raw_max_instances,interpretation}`、`source_links`、`associated_skills` |
| `ailment` | `ailments` 148 条 | `duration{value_ms,status}`（148/148 有值）、`stack_rule`、`deals_damage`、`all_damage_at_end`、`base_damage`、`associated_skills` |
| `minion` | `minions` 96 条 | `minion_type`、`abilities`、`base_stats_summary`、`binding.status`（无技能引用 → unresolved） |
| `skill_component` | `skill_components` 中带时间字段的 1,617 条 | `component_type`、`timing[]`（`config.duration`/`interval`/`delay`/`durationBetweenHits` 等，单位秒）、`start_flags`（`castOnStartAsWell`/`damageAtStart`/`applyOnStart`/`hitImmediately` 等） |

- 目录 Buff 的 `duration_ms` 只有 12 条有值；`noFixedDuration` 与空时长分开统计（固定 12 / 明确无固定 80 / 未决 172）。
- UI 显示值（`ui_max_instances`、最大图标数）**不能**当作实际叠层上限或刷新规则。
- 组件时间字段只由 config 键名推导（`status=derived`）；逐跳边界、首跳是否立即等语义仍 unresolved（Q-14）。

## 7. `modifiers[]`（1,104 条节点时序修正）

| 字段 | 含义 / 限制 |
|---|---|
| `modifier_id` | 节点 stat 效果 ID（`node:<tree>:<idx>#stat#<n>`） |
| `source` | 节点 ID、节点显示名、节点序号、所属树、`tree_kind` |
| `attribute.display_name` | **分类与身份主键**：effects 的 stat 显示名（如 `Cooldown (seconds)`、`Increased Cast Speed`） |
| `attribute.property` | 仅作原始字段保留。**property 号不是全局唯一身份**：同一号在不同技能树表示不同属性（Q-16） |
| `timing_category` | duration/cooldown/charge/rate/speed/interval/lifetime/delay（分类来自 `data/timing-property-map.json` 的人工语义映射） |
| `operation` / `value` | increased/reduced/added/more 与显示值、数值、单位；点数缩放由当前 BD 绑定 |
| `targets` / `target_scope` / `target_status` | 目标技能列表；作用域 `skill_tree_skill` / `player_global` / `weaver_global`；全局作用域的目标为 `not_applicable` |
| `activation` | 需要节点投入点数，基础/每点值；最终值由当前 BD 绑定 |

装备侧：`item_mod_key_*` 关系 `from_entity_id` 全空且 key 未解码，**无法**把装备触发/修正绑定到物品实例（Q-09），因此 `modifiers` 只收录节点侧。
另有 2,529 条节点 effect 无 `stat` 载荷（`passive_bonus` 形，只有 property/tags/conditions），未进入 `modifiers`，计入 `source_scopes.skipped_no_stat_payload`。

## 8. `associations`

完整 8,948 条边保留在 run 目录 `associations.json`（含来源快照 evidence URL）；
注册表只给每个玩家技能的投影（`triggers_out`、`triggered_by`、`applies_ailments`、`modified_by_nodes`、
`buffs_from_tree`、`ailments_from_tree`、`item_mod_candidates`）与全局类型计数。
tunklab 第二来源的 `ability↔ability` 触发噪声未复制，只在 `coverage` 中记录数量口径。

## 9. `derivations` 与 8 技能样本

四个必需推导（阶段 A 验收）：

| ID | 内容 | 状态 |
|---|---|---|
| `D-ACTION-TIME` | `as × speedMultiplier` 动作时间推导（Meteor） | derived |
| `D-RESOURCE-RECOVERY` | 充能恢复 1/regen（Flame Ward，≈15 s） | derived |
| `D-BUFF-CONTINUATION` | Frost Wall 6 s + 节点 15 每点 6% + 重复激活重置 | derived |
| `D-COND-NEGATIVE` | Prepared Wards 无充能跳过（产品规则 PR-09） | assumed |

8 个样本：Black Hole、Meteor、Flame Ward、Enchant Weapon、Frost Wall、Flame Reave + Focus（引导）+ Summon Wolf（召唤）。
样本只用于检验格式，不导入或更换用户 BD。

## 10. 消费状态（三态分开记录）

`consumption` 三字段不互相替代：

1. `single_cast_formula`：统一执行链是否支持该技能单次伤害（本轮未逐一核实，默认 `unresolved`）。
2. `timeline_adapter`：是否已被现有运行时注册表 `timeline-support-v1.json` 绑定（当前 `bound`=4：`me27`/`fw3d`/`sb44eQ`/`fr4wl`）。
3. `engine_capabilities_needed`：排程需要的引擎能力（引导逐跳、召唤物动作、充能并发等）。

资料齐备、时间轴已适配、伤害已支持是三个独立状态，最终报告按三项分别计数，不用一个“ready”掩盖差异。

## 11. 校验与已知偏差

- `validate.py`：23 项通过；1 项 `review`（非失败）：`sb44eQ`（Enchant Weapon）目录 `instantCastForPlayer=true`，
  而现有运行时注册表未标 `instant`。外部官方 Spellblade 页同为 “Can be cast instantly”，因此**数据侧已确认**（Q-15 resolved），
  差异属运行时接入缺口，记录在 [integration-handoff](integration-handoff.zh-CN.md)，本轮不改运行时规则。
- 外部证据：57 条 fact（confirmed 24 / derived 27 / assumed 2 / unresolved 4）、3 项数值冲突（BH/Meteor/Flame Reave 基础伤害）、
  6 项未解决项；冲突按任务约定以本地数据为数值权威，不改数据（见 `docs/evidence/skill-timing/`）。
- 覆盖总数一致性：目录 1,228 = 玩家 182 + 可达子技能 159 + 内部/未用 887。
- 本口径不运行全仓测试、不做伤害回归、不做网页验收（任务书 §8）。

## 12. 变更规则

- 新增/修正数据 → 新 `run-id`，旧 run 不覆盖；注册表由 build_registry 重生成，不手改。
- 运行时消费入口未来由接入阶段切换；本轮保留 `timeline-support-v1.json` 为唯一当前生效规则，不制造两份竞争注册表。
- 新增机制知识按 [AGENTS.md](../../../AGENTS.md) 的知识收尾要求登记到 `knowledge/mechanisms/` 并更新索引。

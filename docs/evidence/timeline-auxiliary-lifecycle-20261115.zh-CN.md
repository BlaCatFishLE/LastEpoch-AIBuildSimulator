# BH 时间轴辅助技能：参数与 Prepared Wards 证据

记录日期：2026-11-15。数据基线：`phase1-dataset-003`，游戏目录版本 1.5.2；官方网页更新时间与目录版本分开记录。

## 数据来源

`data/releases/phase1-dataset-003/data.sqlite` 的 `skills.extensions` 提供 `as`、`speedMultiplier`、`maxCharges`、`chargesGainedPerSecond`；当前动作率采用 `as × speedMultiplier`，与既有编译器口径一致。分配点数来自当前求值的冻结 `build-spec.json`，不复制某个构筑的最终参数。

| 技能 | 基础动作率 | 充能/恢复基础 | 关联节点与持续时间 |
|---|---|---|---|
| Meteor `me27` | 1.5714321 × 0.8 | 无基础 CD/充能 | Celestial Celerity 节点3：每点20%局部施法速度；Craterborn 节点25：6秒 |
| Flame Ward `fw3d` | 本轮按用户确认瞬发 | 基础1层，恢复率0.06667/s | Dual Aegis 节点30增加充能；Fuel The Flames 节点29每点+1秒恢复基础；Dilation 节点11每点+12%持续时间，基础3秒；Infusion 节点2 |
| Enchant Weapon `sb44eQ` | 1.46667 × 2 | 基础1层，恢复率0.06667/s | 基础5秒；Concentration 节点14每点+1秒 |
| Frost Wall `fr4wl` | 1.3750031 × 1.3 | 无基础 CD/充能 | 基础6秒；Marching Winter 节点15每点+6%持续时间；Chilled Touch 节点16 |

节点数值由 `effects` 中节点对应的显示统计读取；不重复叠加镜像原始统计。基础恢复时间按目录恢复率倒数计算，因此0.06667对应约14.99925秒，未另行四舍五入成15秒。全局施法速度、冷却恢复和冷却缩减复用公共求值贡献；主技能局部加成不会传递到辅助技能。

## 用户确认的建模口径

- Frost Wall 基础持续6秒；Enchant Weapon 基础激活5秒。
- Flame Ward 瞬发，仅模拟排入时间轴的施放；不自动模拟 Astonish 受击触发。
- 重复辅助技能生效时重置关联 Buff 时长。这是本次模型约定，**不证明游戏内 Craterborn 刷新语义**。
- Prepared Wards 触发时，Flame Ward 有充能则释放一次并消耗一层，无充能就跳过；不强制释放。
- 辅助技能只参与动作、资源和关联 Buff；输出仍只统计 Black Hole。目标冰缓/冻结仍由独立条件管理。

## Prepared Wards 与目录 sharedCooldownAbilities

官方 [Runemaster Skill Tree](https://support.lastepoch.com/hc/en-us/articles/46362196459675-Runemaster-Skill-Tree) 的 Prepared Wards 条目（网页标注更新于2026-03-26，2026-11-15读取）描述：穿过已存在至少0.2秒的 Frost Wall 会触发 Flame Ward，节点使 Frost Wall 获得12秒冷却及关联冷却关系。此处只作转述。

目录 `sharedCooldownAbilities` 没有表达节点条件，不能据此认定两个基础技能无条件互锁。当前两份 beta33 构筑均未分配 Prepared Wards。实现仅在当前冻结树已分配该节点时增加 Frost Wall 的12秒基础冷却、显示“穿墙时刻”，并按用户确认的 Flame Ward 可用充能规则触发。无充能时记录跳过；不额外给另一技能设置一条共享锁。

## 实现与验证入口

> 路径说明（2026-12-01）：SkillTimeline 已并入本仓库 `tools/skill_timeline/`；本节只更新路径表述，原始观察与数值不变。

- `tools/phase3/rules/timeline-support-v1.json`：共享时序绑定和假设。
- `tools/bd_editor/timeline_support.py`：当前冻结节点、动作与资源解析。
- `tools/skill_timeline/skilltimeline/le_dynamic.py` 与 `engine.py`：事件调度与动态公共求值。
- 合并前独立 SkillTimeline 的 `scripts/check_le_supports.py`（该脚本未随公开仓库分发）：两份指定当前求值的真实链检查；Prepared Wards 部分为显式合成节点能力测试，不宣称当前构筑分配了该节点。

旧详情入口修复只在请求时通过共享渲染器投影，不回写历史报告。正式知识登记 `knowledge/mechanisms/timeline-auxiliary-lifecycle.json`，Craterborn 复用既有 `bh-cond-craterborn`。

# 全技能时序外部机制证据（6 个点名技能核实）

记录日期：2026-11-15。数据基线：`data/releases/phase1-dataset-003/data.sqlite`（目标游戏版本 1.5.2，来源 letools-v152-20261101 + tunklab-v152-20261101，只读访问）。机器可读版：[timing-mechanics-public-20261115.json](timing-mechanics-public-20261115.json)；待用户拍板问题：`.scratch/skill-timing/evidence/questions-draft.json`。

本文是**公开资料研究记录**，不是游戏内实测，也不改写任务书已确定的产品规则。外部数值与本地数据冲突时，按任务约定以本地数据为数值权威，冲突单独列出。

## 1. 方法与抓取范围

- 外部：`web_search` 定位高可信来源，`web_fetch` 抓取。共 **10 次 web_fetch**：4 个官方 support 技能列表页 + 1 个开发者答复记录 + 1 个社区论坛答复可用；3 次失败（fandom wiki 域名不可达）、1 次无正文（tunklab 客户端渲染）。完整清单见 JSON `fetch_log`。
- 本地：只读查询 `skills`、`skill_components`、`effects`、`nodes`、`buffs`、`translations`；派生计算脚本在 `.scratch/skill-timing/evidence/`（`q15_verify.py` 核对、`derived-6skills.json` 派生表）。
- 交叉验证：官方页的 “Base Speed” 与 “Cooldown” 对本地 `extensions.as × speedMultiplier` 与 `1 / chargesGainedPerSecond` 逐技能比对：**冷却 29/29 相符**；Base Speed 在适用的普通技能 **27/27 相符**（仅两个口径例外，见 §2 第 2 条）。

## 2. 通用机制结论

| 结论 | 状态 | 依据 |
|---|---|---|
| 官方以 `Base Speed: N per second` 表示基础动作速度（次/秒），并注明 `Scales with Attack Speed` 或 `Scales with Cast Speed`；无缩放写 `Does not have any speed scaling` | confirmed | 4 个官方 support 技能页（Mage / Sorcerer / Spellblade / Runemaster） |
| **基础动作率 = `as × speedMultiplier`**；动作时间 = 1 / 基础动作率 | derived | 官方 Base Speed 与本地数据 27/27 相符；例外为引导技能与无速度缩放位移技能（见下条） |
| 引导技能（Disintegrate）官方 Base Speed 是引导跳率（16.5/s），位移技能 Surge 的 Base Speed 是位移速度（8.25/s）；二者不能用 `as×sm` 当动作率 | derived | 官方 Mage / Spellblade 页 vs 本地 `as×sm`（5.5 / 2.2） |
| 速度聚合：`动作率 = Base Speed × (1 + Σincreased) × Π(1+more)`，increased 加算、more 各自乘算 | derived | 仓库 1.5.3 游戏代码逆向（`docs/evidence/ballista/ballista-gamecode-mechanics-20261113.zh-CN.md` §10）＋第三方 planner 参考实现（`docs/history/reference-le-tools-planner-model.zh-CN.md` Q4）；官方页不公开该公式 |
| 攻击速度/施法速度**不作用于冷却**；对带冷却技能只缩短“按键→造成伤害”的延迟 | assumed | 社区论坛答复（2026-03-17），非官方 |
| 基础动作时间的全局 1.1 系数：EHG 开发者 2021 年说明“多数技能 0.68s/次，先从 0.75s 设计、后整体加快 10%”（0.75/1.1≈0.6818） | confirmed | 开发者答复（devtrackers 记录）；与 `as = 1.1 / useDuration` 及官方 Base Speed 相互一致 |
| **冷却 = 1 / `chargesGainedPerSecond`**（`maxCharges>0` 时）；`maxCharges=0` 且速率 0 表示无冷却 | derived | 官方 Cooldown 与本地充能速率 29/29 相符（BH 14s、FW/EW 15s、Evade 4s、Flame Rush 3.5s 等） |
| `maxCharges` = 可储存施放次数；普通有冷却技能基础为 1（冷却即单层恢复），节点可 +1 | derived | 本地数据分布 + 节点效果（Pocket Dimension / Dual Aegis / Kindling） |
| **冷却恢复速度（ICR）公式**：`有效冷却 = 基础冷却 / (1 + Σ increased cooldown recovery speed)` | confirmed | 游戏内指南 Evade 条目原文（4s 冷却、每级 +0.5% ICR、100 级 → 2.7s；4/(1+0.5)=2.67≈2.7，可核算） |
| 冷却缩减（CDR，节点 “Cooldown Reduction +N%”）与 ICR 不同：`有效冷却 = (base + flat) × (1 − CDR) / (1 + ICR)` | derived | 仓库 1.5.3 逆向 + 用户 2026-11-05 游戏内实测（`docs/evidence/reverse-engineering/README.zh-CN.md` §10、`knowledge/mechanisms/bh-cooldown-cdr-icr.json`）；公开页只给节点文本 |
| `instantCastForPlayer=true` ↔ 官方 “Can be cast instantly”（本地 22 条玩家技能记录，抽查 Flame Ward / Enchant Weapon / Static / Arcane Ascendance 均一致） | confirmed | 官方页 + 本地数据双向核对 |
| 瞬发技能是否完全零动作占用、能否与其它动作同刻、内部是否有再使用间隔 | unresolved | 官方只有 “Can be cast instantly”；本地产品规则按“不占动作”处理，属用户模型约定 |
| `useDelay` 未公开语义；本地游戏代码 `effUseDelay = useDelay / useSpeedMultiplier` 且 `effUseDuration < effUseDelay` 时 duration 取 delay+0.01，而第三方 planner 参考实现称其仅用于技能卡显示 | unresolved | 两说冲突，不能直接当命中延迟 |
| 动作后摇 / 动画锁定 / 可取消性（移动或其它技能能否打断） | unresolved | 官方只给动作率；社区只讨论攻速与冷却；本地数据无对应字段 |
| 多充能恢复调度（顺序 vs 并行、满层是否停止、连续施放是否重置） | unresolved | 无公开官方说明；本地代码只确认单层速率与 CDR 改速率 |

## 3. 6 个点名技能核查表

官方值取自 support 技能页；本地值取自 1.5.2 数据集（`as`、`speedMultiplier`、`chargesGainedPerSecond`、组件 `DestroyAfterDuration` 等）。

| 技能 | 官方 Base Speed | 本地 `as×sm` | 官方冷却 | 本地 `1/cgps` | 官方持续/激活 | 本地组件时长 | 结论 |
|---|---|---|---|---|---|---|---|
| Black Hole `bh2` | 1.467/s（Cast Speed） | 1.46667（1.8333375×0.8） | 14s | 13.9997s（1/0.07143） | 2.75s | `DestroyAfterDuration` 2.75 | 一致 |
| Meteor `me27` | 1.257/s（Cast Speed） | 1.257146（1.5714321×0.8） | 0s | 无（maxCharges=0） | — | 父坠落物 `DestroyAfterDuration` 9s（**非**落点延迟） | 一致，落点延迟缺失 |
| Flame Ward `fw3d` | 2.933/s（Cast Speed，可瞬发） | 2.93334（1.46667×2） | 15s | 14.9993s（1/0.06667） | 3s | `DestroyAfterDuration` 3 | 一致，瞬发 flag 一致 |
| Enchant Weapon `sb44eQ` | 2.933/s（Cast Speed，可瞬发） | 2.93334（1.46667×2） | 15s | 14.9993s（1/0.06667） | 5s | `DestroyAfterDuration` 5 | 一致，瞬发 flag 一致 |
| Frost Wall `fr4wl` | 1.788/s（Cast Speed） | 1.787504（1.3750031×1.3） | 0s | 无（maxCharges=0） | 6s | `DestroyAfterDuration` 6 | 一致 |
| Flame Reave `fr11mv` | 1.375/s（**Attack Speed**） | 1.375003（1.3750031×1） | 0s | 无（maxCharges=0） | — | 波对象 `DestroyAfterDuration` 0.5s | 一致，蓝耗/基础伤害冲突见 §4 |

派生动作时间（0 速度修正，`1/(as×sm)`）：BH **0.6818s**、Meteor **0.7955s**、Flame Ward 0.3409s（瞬发，不用于排程）、Enchant Weapon 0.3409s（瞬发，不用于排程）、Frost Wall **0.5594s**、Flame Reave **0.7273s**。注意与 `cast_time_ms`（=useDuration）不同：BH 600ms、Meteor 700ms、FW/EW 750ms、Frost Wall/Flame Reave 800ms。

### 3.1 特殊时序（已确认/已派生）

- **Black Hole**：伤害按跳结算——`damageInterval=0.3s`、`damageAtStart=true`、`delay=0`（生成即首跳，2.75s 约 10 跳；官方 600%/s ÷ 180% = 3.33 跳/秒，与 0.3s 一致）；拉怪脉冲 0.025s / 0.02s。基础 1 层充能（Pocket Dimension +1）。
- **Meteor**：无冷却；落点延迟存在但**基础值未知**——本地只有坠落物寿命 9s 与子技能 `me27_1`（落地伤害）在坠落物死亡时生成；数据中存在 Fall Speed（property 5076）与 Fall Frequency 属性，节点 Celestial Celerity +20%/点 fall speed、Rapid Descent +25%/点、Rapid Impacts +35%/点 fall frequency，官方 Meteor 页未给延迟数值。Craterborn Buff 6s（节点增益）。
- **Flame Ward**：瞬发；3s 持续、400 ward、15s 冷却、基础 1 层（Dual Aegis +1）。仅当分配 Frost Wall 的 **Prepared Wards** 节点时，Frost Wall 获得 12s 冷却并与 Flame Ward 共享冷却——`sharedCooldownAbilities` 不能解释为基础技能无条件互锁。时序修正：Dilation +12%/点持续、Concentrated Shielding −10%/点持续、Fuel The Flames +1s 冷却/点。
- **Enchant Weapon**：瞬发；激活 5s、15s 冷却、基础 1 层。时序修正：Concentration +1s/点；Unstable Enchantment 冷却 −25%、持续 −25%。
- **Frost Wall**：6s 存续、同时最多 1 面墙；冷伤与冰缓每 0.25s 一次；敌人穿墙冻结时长为墙已存在时间的 2 倍、上限 2s、Boss 不适用（官方规则）。无冷却；Marching Winter +6%/点持续；Howling Rift 允许移动已存在墙。
- **Flame Reave**：近战攻击、按**攻击速度**缩放、无冷却；0.5s 只是火焰波对象寿命。所谓“连招”在本地是技能树层数机制：Rhythm of Fire（每次 +4 层、12 层消耗并 +65% 宽度/+130% 范围/+130% 增伤，约每 3 次触发一次强化）、Reflash（+3s 冷却并回返第二段）、Kindling（+1 充能、+15% 冷却恢复速度）；官方技能页未描述层数/连招。

## 4. 本地字段 ↔ 外部语义对应

| 本地字段 | 语义（本轮结论） | 状态/依据 |
|---|---|---|
| `skills.extensions.as` | 预计算基础动作率（=1.1/useDuration；配合 speedMultiplier 得到官方 Base Speed） | derived（27/27 交叉验证） |
| `skills.extensions.speedMultiplier` | 基础速度乘数，乘在 `as` 上 | derived（同上） |
| `skills.extensions.speedScaler` | 速度池选择：2=AttackSpeed、3=CastSpeed（其它不选池） | derived（仓库 1.5.3 逆向 `docs/evidence/flame-reave/FR-MECHANICS.zh-CN.md` §3） |
| `skills.cast_time_ms` | 原始 `useDuration×1000`，**不是**动作时间 | derived（`mapping_letools.py` 映射） |
| `skills.extensions.useDelay` | 语义未确认；RE 骨架为 `useDelay/useSpeedMultiplier`，planner 参考实现称仅显示 | unresolved |
| `skills.extensions.maxCharges` | 可储存施放层数；1=普通单层冷却、0=无冷却 | derived |
| `skills.extensions.chargesGainedPerSecond` | 单层恢复速率；`冷却 = 1/速率` | derived（29/29 与官方冷却一致） |
| `skills.extensions.flags.instantCastForPlayer` | 官方 “Can be cast instantly” | confirmed |
| `skills.cooldown_ms` | 全 NULL，冷却信息实际在充能字段中 | derived |
| `skill_components.DestroyAfterDuration` | 技能/实体存续时长（BH 2.75、FW 3、EW 5、Frost Wall 6）；Meteor 的 9s 是坠落物寿命 | derived |
| `RepeatedlyDamageEnemiesWithinRadius` / `DamageEnemiesWithBeam` 的 `damageInterval`/`damageAtStart` | 周期伤害跳间隔与是否生成即首跳 | derived |
| `effects` 中节点 `property 5093 / 5026 / 5066 / 5076` | 持续时间 / 冷却秒数 / 充能层数 / 坠落速度修正 | derived（本地 effects 表） |

## 5. 外部与本地数值冲突（按任务约定：本地为数值权威，不覆盖）

| 项 | 外部值（页面更新日期） | 本地 1.5.2 值 |
|---|---|---|
| Black Hole 基础伤害 | 36 Cold、180% added（600%/s），Can't Crit（Sorcerer 页 2026-07-15） | 48 Cold、`addedDamageScaling=2.4`（240%）、critChance=0 |
| Meteor 基础伤害 | 190 Fire、950% added（Sorcerer 页 2026-07-15） | 240 Fire、`addedDamageScaling=12`（1200%） |
| Flame Reave 蓝耗/伤害 | Mana 26、16 additional base fire、200% added（Spellblade 页 2026-02-19） | Mana 20、2 Fire、`addedDamageScaling=4`（400%） |

三处官方页更新日期均早于数据集快照（2026-11-01），页面未声明对应补丁，**可能是版本漂移或字段口径差异，未能确证**；本次不据此改动任何本地数据。其余对比项（BH/FW/EW/Frost Wall 的 Base Speed、冷却、Mana，FW 的 400 ward/3s，EW 的 5s，Frost Wall 的 6s/0.25s 周期）均一致。

## 6. 未解决项与待用户问题

对应 `.scratch/skill-timing/evidence/questions-draft.json`：

1. `q-meteor-impact-delay` — Meteor 基础落点延迟（需要数值）。
2. `q-use-delay-semantics` — `useDelay` 是否为“开始释放→命中/生效”延迟（需要行为规则）。
3. `q-action-lock` — 动作后摇/动画锁定/可取消性、瞬发技能再使用间隔（需要行为规则）。
4. `q-charge-recovery-model` — 多充能恢复调度（需要行为规则）。
5. `q-flame-reave-rhythm` — Flame Reave 层数/连招是否进入频率模型（需要行为规则）。

尝试过但无结果的公开 URL 已逐条记在 JSON 对应 fact 的 `attempted_urls` / `fetch_log`（fandom wiki 三次均 fetch failed；tunklab 技能页无正文；官方 support 站内搜索无充能/后摇条目）。

## 7. 来源列表

| # | 来源 | 类型 | 页面更新/日期 | 本轮用途 |
|---|---|---|---|---|
| 1 | [Mage Skills – Last Epoch Support](https://support.lastepoch.com/hc/en-us/articles/46363062648987-Mage-Skills) | 官方 support | Updated 2026-02-19 | Flame Ward 基础值；多技能 Base Speed 交叉样本 |
| 2 | [Sorcerer Skill – Last Epoch Support](https://support.lastepoch.com/hc/en-us/articles/46363086153499-Sorcerer-Skill) | 官方 support | Updated 2026-07-15 | Black Hole / Meteor 基础值、持续、拉怪间隔 |
| 3 | [Spellblade Skills – Last Epoch Support](https://support.lastepoch.com/hc/en-us/articles/46363087335835-Spellblade-Skills) | 官方 support | Updated 2026-02-19 | Flame Reave / Enchant Weapon 基础值 |
| 4 | [Runemaster Skills – Last Epoch Support](https://support.lastepoch.com/hc/en-us/articles/46363095981723-Runemaster-Skills) | 官方 support | Updated 2026-02-19 | Frost Wall 基础值、6s、0.25s、冻结规则 |
| 5 | [[2021] I timed my attack speed… – Last Epoch Dev Tracker](https://devtrackers.gg/last-epoch/p/daf52e8b-i-timed-my-attack-speed-and-it-is-way-off-my-expectation) | 开发者答复记录 | 2021 | 0.68s 基础动作时间、0.75s 加快 10% |
| 6 | [More dumb questions… – Last Epoch Forums](https://forum.lastepoch.com/t/more-dumb-questions-scales-with-attack-speed-but-has-cool-down/80567/3) | 社区论坛 | 2026-03-17 | 攻速作用于基础动作速度、不改冷却（assumed） |

本地证据（非网页）：`data/releases/phase1-dataset-003/data.sqlite`；`tools/ingest/src/le_data/normalize/mapping_letools.py`；`docs/evidence/reverse-engineering/README.zh-CN.md`（§7/§8/§10）；`docs/evidence/reverse-engineering/cooldown-charge-1.5.3.json`；`docs/evidence/ballista/ballista-gamecode-mechanics-20261113.zh-CN.md`（§10）；`docs/history/reference-le-tools-planner-model.zh-CN.md`（Q4/Q5）；`docs/evidence/flame-reave/FR-MECHANICS.zh-CN.md`（§3）；`knowledge/mechanisms/bh-cast-time.json`、`bh-cooldown-cdr-icr.json`、`bh-cooldown-charges.json`；`docs/evidence/timeline-auxiliary-lifecycle-20261115.zh-CN.md`。

## 8. 对后续统一时序口径的建议（不改现有规则，仅证据层提示）

1. 普通可施放技能用 **`base_speed = as × speedMultiplier`** 作为动作率基数，动作时间 = `1/(base_speed × 速度修正)`；`cast_time_ms/useDuration` 只作原始字段保留。
2. 冷却统一用 **`1/chargesGainedPerSecond`** 取得；`maxCharges=0` 才表示无冷却，不能把 `cooldown_ms=NULL` 当无冷却。
3. ICR 用 `/(1+ΣICR)`（官方指南可算例已确认）；CDR 的 `(1−CDR)` 乘算目前只有本地逆向 + 用户实测支撑，公开页无公式。
4. 引导技能、无速度缩放位移技能的 Base Speed 语义不同，不能套用同一条动作率公式。
5. Meteor 落点延迟、`useDelay`、后摇/取消、多充能调度、FR 层数节奏在建模前需要用户拍板（见 §6 问题清单）。

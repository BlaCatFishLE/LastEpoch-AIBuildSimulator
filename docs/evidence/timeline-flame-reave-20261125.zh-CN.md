# Flame Reave 时间轴口径与证据

以 `phase1-dataset-003` 和同版本时序注册表为基线。现有 `fr-flame-reave-v4` 冻结计划给出 Reflash/Flame Caller 当前组合的命中权重。当前示例为 `1 / 0.5 / 0.5 / 0.5`。普通 DPS 和时间轴均沿用公共单段伤害公式。时间轴将各段的伤害各自归入同一次释放，并按事件累计。

- 用户确认的近似是各段都在动作完成时结算。段间延迟保持待确认。支持独立的分段延迟字段，以便获得依据后直接更新。现用 `useDelay` 不参与该推导。起手计算动作时长，Reflash 冷却按开始释放起算。这些口径列入时间轴结果的假设。
- 攻速与有效冷却从公共统一结果读取。基础动作率和攻击类型用 `tools/phase3/rules/skill-timing-v1.json` 核对。原固定窗口仍使用原循环频率与加权汇总。
- Rhythm of Fire 默认从当前配置层数开始。通常每次使用 +4，已有 12 层则下一次 Flame Reave 消耗，消耗次不重新加层。已分配 Versatility 的排程中，直接使用 Surge +6 或 Firebrand +3，最多叠至阈值。每次释放锁定自己的消耗标记，公共求值器只对该次伤害应用乘区。手动指定消耗开关或独立层数窗口时，以该设置为准。含 Accelerando 的变体保留现有条件窗口，等待独立暴击效果绑定。
- Enchant Weapon 使用注册表已确认的瞬发与基础恢复。使用者排入技能后，其激活窗口可接管 `enchant_weapon_active`。已分配 Kindling Blade 的 Flame Reave 构筑，初始安排添加可编辑的就绪释放规则。激活时间复用用户给出的基础 5 秒及 Concentration 节点修正。
- Surge 和 Firebrand 在当前切片提供动作与资源时序，以及上述已绑定的补层。位移动作按登记的动作率近似。它们自身伤害、自动触发的衍生 Flame Reave 和未绑定的异常仍待补充。

机制来源：`docs/evidence/flame-reave/FR-MECHANICS.zh-CN.md` §4.5、`docs/evidence/skill-timing/timing-mechanics-public-20261115.zh-CN.md`、`knowledge/definitions/fr-flame-reave-v4.json`。官方说明见 [Spellblade Skills](https://support.lastepoch.com/hc/en-us/articles/46363087335835-Spellblade-Skills) 与 [Spellblade Skill Tree](https://support.lastepoch.com/hc/en-us/articles/46362177652891-Spellblade-Skill-Tree)。

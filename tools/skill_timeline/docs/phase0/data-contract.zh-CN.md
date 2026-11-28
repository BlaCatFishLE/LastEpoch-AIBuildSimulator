# 输入输出数据约定

版本：skilltimeline-input-v1 / skilltimeline-result-v1。阶段 0 为文档约定，无运行时解析器。examples/phase0/*.input.json 是完整合成输入；*.expected.json 是验收投影，省略字段不等于要求输出缺少该字段，也不是完整引擎输出样本。01-manual-hit.result.example.json 另给出一份完整输出结构示例，由手算编写，尚非引擎实测输出。

## 输入顶层

| 字段 | 含义 |
|---|---|
| version / name | 结构版本、场景名称 |
| settings | stop_cast_s、observe_until_s、dps_window_s（默认1）、sample_step_s（默认0.5） |
| initial | stats、buffs；显式场景状态 |
| skills | 以稳定技能 ID 为键的技能定义 |
| effects | 以稳定效果 ID 为键的效果定义 |
| tracks | 有序轨道；skill_id、manual_times_s、auto（可选） |
| output_skill_ids | 计入输出的技能 ID；衍生伤害沿实例归属继承 |

## 属性与技能

initial.stats 在合成模式使用：cast_speed_multiplier=1、attack_speed_multiplier=1、cooldown_reduction=0、cooldown_recovery=0、damage_flat=0、damage_increased=0。缺少时采用这些明确数学恒等值，不作为游戏数据补全。

技能字段：name、instant、base_action_s、action_speed_stat、activation_delay_s；以及 cooldown 或 charges（二者最多一个）、damage、applications。instant=true 时 base_action_s=0；缺 CD/charges 明确表示无此约束，不等于参数未知。未知必要数据应在输入前报告。

cooldown={base_s,start}；charges={max,initial,recovery_s,recovery_start,recovery_mode}；起点 start|activation。

damage={kind:'hit',base,offset_s} 描述生效后的一次直接命中；无直接伤害可省略。

applications=[{effect_id,trigger:'activation'|'hit'}]；hit 指该技能已定义的实际命中。持续实例造成的命中也可由该实例的 on_hit_applications 施加 DoT。第一版无通用递归伤害触发脚本。

## 效果

通用字段：name、kind=buff|periodic、duration_s、owner_scope=actor|target、instance_policy=replace|coexist|stack、replacement_key（默认效果 ID）。

Buff 可含 modifiers=[{stat,op,value}]，op=add|multiply；多项 add 求和，multiply 相乘。倍率属性先加后乘。普通增伤用 damage_increased add；独立 more 用 damage_multiplier multiply。生命周期字段 refresh=reset|extend|none；stack 时必须额外指定 max_stacks、expiry=independent|shared、at_cap=ignore|refresh_oldest|refresh_all，修正项按实际层数累计。consumption 可指定 consume_on={skill_id,event:'start'|'activation'|'hit',stacks}，在事件使用原状态后消耗。

Periodic 含 ticks=[{offset_s,base}]，表示生效后明确的结算安排，offset>=0 且小于 duration_s；不默认补首跳、尾跳或部分跳。真实计算器自行生成正确安排。on_hit_applications 可关联施加的 DoT。Periodic 的 stack 同样必须明确 max_stacks、expiry、at_cap；ticks 对应单层安排。

本版合成伤害计算：amount=max(0,base+damage_flat)*(1+damage_increased)*damage_multiplier；damage_multiplier 默认为1。此公式用于独立验算，真实游戏抗性、标签乘区由未来外部伤害函数处理。Buff 在 hit 生效时取当前属性，在 periodic 生效时锁定实例属性。周期层本体不重复继承父实例快照；新 DoT 按实际施加时当前属性独立取值。

initial.buffs=[{effect_id,remaining_s,stacks}]，相应定义必须存在。省略则无临时 Buff。初始充能由技能 charges.initial 指定，默认 max。

## 自动规则

auto={mode,start_s,end_s,...}；start 默认0，end 默认 stop_cast_s。mode 为 fastest、on_ready、interval、maintain_buff。interval 增加 interval_s>0；maintain_buff 增加 buff_id，且该技能必须确实能够建立/刷新该 Buff。不增加第二份优先级字段，使用轨道顺序。

## 输出顶层（后续阶段实现）

| 字段 | 内容 |
|---|---|
| version / name | 输出结构版本、场景名称 |
| casts | cast_id、skill_id、source=manual|auto、requested_start_s、start_s、action_end_s、activation_s、activated（观察内是否生效）、forced、conflicts |
| attempts | 自动间隔失败等尝试：skill_id、t、rule、executed、reasons；不记录每毫秒轮询 |
| effect_events | t、effect_id、instance_id、kind=apply|refresh|expire|consume|replace、stacks、关联 cast_id |
| effect_intervals | 生效起止、层数区段、结束原因；供状态轨道绘制 |
| damage_events | t、amount、owner_skill_id、cast_id、instance_id（命中可为空）、component=hit|periodic、稳定记录 ID |
| state_events | 冷却变化的 t、skill_id、progress、remaining_s，以及充能变更等必要记录 |
| curves | sample_times_s、cumulative_damage、rolling_dps；数组长度相同 |
| summary | stop_window_damage、observed_damage、stop_window_average_dps、observed_average_dps、按技能与释放的汇总 |
| remaining_effects | 观察结束时尚存效果及计划到期时间；不预支伤害 |

conflicts/reasons 使用稳定短码：action_busy、cooldown、no_charge、reserved_manual_action。页面另配中文文本。forced 只有存在冲突而仍执行的手动动作才为 true。

## 数值与引用检查

所有时间/数值必须有限；禁止负时间、负时长和无效 ID；manual_times_s 中重复时间允许作为两次明确手动释放。周期和阶段参数采用秒，不使用帧数。相同输入与轨道顺序产生相同结果，序号不含随机 UUID 或运行时间戳。

伤害记录是统计单一来源。示例 expected 的 cast_starts_s 按技能聚合 casts.start_s；damage 为 [t,amount] 投影；各统计值与曲线按名称比较，事件时间允许后续统一容差。

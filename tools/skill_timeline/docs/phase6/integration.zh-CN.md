# 阶段 6：与现有工具接入的具体方案

日期：2026-11-14。本文是已核查现有代码后的设计；尚未修改或接入 LastEpoch-BuildSimulator。下文“拟新增”接口均未实现。

## 1. 接入位置与职责

现有工具位置：构筑模拟器仓库根目录。本轮只读检查以下入口和当前契约，没有运行该项目全套历史测试或修改已有数据/报告：

| 现有位置 | 已确认职责 | 接入时的用途 |
|---|---|---|
| `tools/bd_editor/calculation.py` | 等待草稿保存，冻结配置/BuildSpec/场景，解析知识、选择定义，A/B/C 路径调度 | 增加“时间轴”计算模式入口，并保存本次时间轴配置 |
| `tools/phase3/src/le_calc/workflow/unified.py` 的 `compile_stage / simulate_stage / validate_stage / render_stage` | 统一编译、执行、校验和报告链 | 时间轴成为其中一种执行调度，继续使用真实绑定和报告资料 |
| `tools/phase3/src/le_calc/plan_compiler.py` 的 `FrozenContext / prepare_context` | 编译输入闭包、构筑身份和来源上下文 | 继续由原工具负责，不让时间轴自行读取当前编辑器草稿 |
| `tools/phase3/src/le_calc/plan_v4.py` | plan-v4 编译与 `execute_plan_v4`，result-v6 校验 | 新模式所依赖的计划与结果契约从这里明确扩展 |
| `plan.execution.execution_v1` | 原生通用执行数据的权威对象 | 绑定 components/applications/effects/sources/conditions/ownership |
| `tools/phase3/src/le_calc/mechanics/execution.py` 及公共 handlers | 标签/作用域、命中/异常伤害、条件、来源投影等公共计算 | 复用或抽出事件级求值入口，避免复制游戏公式 |

生产链当前为有限真实切片的 plan-v4 / result-v6，不代表任意 BD 已可计算。历史文档中部分旧阶段描述已被后续完成记录覆盖；本方案按当前代码、BD 工作台说明与契约后续章节判断。

推荐结构：

```text
BD 工作台冻结配置、场景与时间轴
             ↓
原统一知识绑定/编译 → plan-v4 / execution_v1
             ↓
小型适配层：真实 ID、动作/CD/充能、Buff 生命周期、组件绑定
             ↓
SkillTimeline：决定何时释放、命中、到期、刷新、替换
             ↔ 原工具事件级求值：计算当刻有效属性和伤害
             ↓
时间轴结果与来源资料 → 统一校验/报告、曲线界面
```

时间轴负责时间和实例状态；原工具负责构筑来源、条件含义、游戏伤害公式与覆盖说明。无需更换现有导入器，也不引入第二套知识数据库。

## 2. 能复用的字段，以及不能直接平移的字段

| 现有内容 | 时间轴目标 | 映射规则 |
|---|---|---|
| 已绑定 ability/component/application ID | skill/effect ID 与独立绑定表 | 保留原始 ID 和 owner，避免只用显示名或压成一个技能数值 |
| `frequency.cooldown_s / action_s`、charge 与来源 facts | 动作时间、CD、充能 | 逐字段确认是基础值还是求值后有效值，以及起算点；只转换一次 |
| `components` 的 hit 权重、次数、scope/channel/tags | 单次释放内的伤害单元 | 只在真正同刻同状态时允许合并；有延时/多段/计数条件时保留事件 |
| dot duration / tick interval / application policy | 显式 `ticks`、替换/共存/叠层和父子关系 | 必须确认首跳、末跳、是否连续速率、快照与共存；不能仅按 duration/interval 猜一套 |
| `effects / condition_programs / controls` | Buff 定义与运行时状态 | 将“当前开启”与“具有持续时间、可获得/消耗”分开；静态开关不提供生命周期 |
| `source_refs / ownership / ledger_refs / coverage_input` | 绑定表与结果来源资料 | 原样保留身份与归因，按原公共逻辑去重和说明覆盖 |
| `frequency.driver / policies / tail_policy` | 自动规则、观察策略 | 逐个确认行为等价；停止施法与观察结束独立，不把全部未来尾伤折进观察窗口 |

实际检查到的两个例子说明适配仍有工作：

- `reports/void-cleave-20261110/dps-step5-v4-vc-13/calculation-plan.json` 的频率对象含 `every_nth_hit`，application 中也存在 `tick_interval_s=0`。当前时间轴没有每 N 次命中计数，且不能据此推断明确逐跳时刻。不能直接把该计划称为已适配。
- `reports/black-hole/dps-step5-v4-bh-10/calculation-plan.json` 同时含 Fire/Cold 本体、独立 application、充能与等待旧实例结束策略；仅映射 duration 和 charge 会丢失作用域、application 身份和策略条件。

现有 `weighted_hit_damage`、`ailment_expected_damage` 等 primitives 可复用，但这些不是现成的“任意时间、任意 Buff 状态下算单次伤害”完整 API。后者还需要正确组合条件、目标、贡献来源及状态，并保留归因。

## 3. 分两层接入，首批只做小规模

### 第一步：固定状态的单技能直接命中

首批限定：一个当前新冻结配置、一个主技能、一个目标、固定状态；优先选择已建模且每次释放行为相同的直接命中。自动规则先用最速与手动点，输出两条曲线和逐次账本。不整理全职业数据，不先做完整 Buff 自动导入。

适配器复用原工具单次计算，将**同状态、同刻已经结算的单次伤害**作为时间轴基础伤害；伤害侧 `damage_flat=0 / damage_increased=0 / damage_multiplier=1`，避免重复加成。动作/CD 可以用基础值配倍率，也可以用已求值有效值配单位倍率，但同一值只选一种表达。必须写明原始来源和转换方式。

现有 `simulate(document)` 即可支撑这一层；输出绑定资料另存为文件，无需为了第一步给核心加入动态插件系统。首批必须满足上述限制，不能为了凑一条成功路径忽略实际启用的每 N 次、延时触发或其他已知效果。若选中配置存在相关机制，就先补齐对应小能力，或者换一份满足条件的真实配置，并保留覆盖说明。

对照验收：同一冻结配置、目标、状态和明确释放点，逐次伤害等于原公共公式的单次结果；总伤害等于实际发生次数之和。比较原循环结果前先对齐首击时点、动作/命中延时、窗口端点与尾伤口径，不能直接比较两个名为 DPS 的数值。

### 第二步：少量动态 Buff 与持续伤害

在第一步完成后，再选择一个真实有生命周期的 Buff、一种持续主技能及其一个 DoT。此时应增加事件级伤害接口，不能把原先静态单次结果再乘全局增伤替代游戏求值。

拟新增最小接口：

```python
prepare(plan, scenario, timeline_config) -> PreparedTimeline
# document: 当前时间轴输入；bindings: skill/effect → 原组件/来源
# metadata: 本次输入身份、覆盖、假设与缺失参数

evaluate_timing(skill_id, context) -> TimingValues
# 当前有效 action_s / cooldown_s / charge_recovery_s

evaluate_hit(binding, context) -> EvaluatedDamage
# amount 与 component/application/source/ownership 的归因引用

snapshot_periodic(binding, context) -> EvaluatedTicks
# 在生效时算定、按实例持有的 offset_s + amount 序列与归因
```

这是一组适配层职责约定，函数名和参数结构在实施小切片时落实；当前没有这些导出函数。上下文只需本次技能/组件、释放与实例 ID、时刻、活动状态及层数、固定目标。每 N 次等计数仅在选中机制确实需要时增加。

- 动作开始时读取 `action_s`，当前动作锁定；相关 Buff 变化后重新取得完整 CD/充能恢复时长，由时间轴保留已完成百分比并重排就绪时刻。
- 命中时使用当刻状态求值；持续实例生效时取得快照，后续跳数沿用该快照；领域新施加的 DoT 按它自己生效时的状态求值。
- 同刻先命中、再 Buff 到期、再刷新，保持本项目已确认口径。提供者看到的状态必须来自同一事件顺序，不自行重排。
- 提供者返回的 `amount` 已结算，绕过当前合成公式；不得再次乘时间轴全局增伤。相同 Buff 在原 contribution 和时间轴状态中只计算一次，依据 source/ownership 去重。
- 基础时间参数与有效时间参数明确区分；不同技能的来源作用域分别求值，不能把某个技能独有的 CD 恢复施加到全部技能。

先采用进程内调用公共 Python 求值函数，计划在一次运行中保持固定。无需每次命中请求 HTTP，也无需先做通用远程服务、跨版本兼容层或复杂缓存。

## 4. Buff 与持续效果的最小补充清单

优先复用当前定义/绑定结果。没有的信息只针对选中的技能与 Buff 补齐：

| 对象 | 必须能确认的信息 |
|---|---|
| 技能时间 | 基础动作、速度轴、动作与伤害生效延迟、CD 起点、充能数/恢复方式/恢复起点、是否瞬发 |
| Buff | 稳定 ID、影响组件/来源、获得/刷新/消耗时点、持续时间、叠层与刷新方式、初始层数与剩余时长 |
| 持续本体 | 生效时点、首/末跳、逐跳值及单位、快照时点、替换/共存/叠层、父子删除关系 |
| DoT | 应用条件和次数、概率含义、快照、层上限及满层行为、是否允许独立共存 |

用户手工补值作为本次时间轴配置保存，标记“用户填写”，不回写成游戏数据库事实。当前工具中“持续开启”的 Buff 条件只能作为静态初始条件；没有来源证明不能自动变成无限续期 Buff。

先沿用原工具的期望伤害口径。对于独立线性共存且期望可直接相加的概率效果，可以对逐跳伤害加期望权重；存在替换、有限叠层或触发相关性时，不能把概率直接折成半个实例，需要机制支持后再接入。

## 5. 保存与现有 A/B/C 路径

最初试接建议在**新计算目录**增加以下三个旁路产物：

```text
timeline-input.json        用户规则及本次补充参数
timeline-bindings.json     原 plan/场景身份，组件与来源映射，覆盖/假设
timeline-result.json       skilltimeline-result-v1 的事件、统计与曲线
```

沿用现有冻结输入及其指纹，不自建一套版本系统。旁路试接阶段仍使用当前独立页面查看结果；无需先改现有 result-v6 validator，也不冒用其成功标记证明新输出已受支持。

进入工作台正式模式时，再扩展统一 simulate/validate/render 的契约与模式选择；把“时间轴模式”、时间参数绑定和规则内容纳入现有计算身份。当前调度/窗口变化按 B 路径重新绑定/编译；仅明确支持的运行时变化才复用 A。缺生命周期/机制继续交给现有 C 研究任务，并呈现具体缺项；不新建平行任务系统。

旧模式、旧计划与已签收报告维持原语义。新结果在新目录生成；比较时明确目标、窗口、状态和覆盖一致性。

## 6. 后续实施顺序与通过标准

| 小阶段 | 交付 | 通过标准 |
|---|---|---|
| A：固定状态单技能试接 | 一个适配模块、一个当前冻结配置、三份旁路产物 | 原单次公式与时间轴逐次金额一致；手动/最速时间点有独立推导；账本/两条曲线相符 |
| B：动态 Buff | 一种真实 Buff 生命周期 + 事件级求值 | Buff 边界命中、速度锁定、CD 进度变化有最小正反例；不重复加成，保留原归因 |
| C：持续本体 + 一个 DoT | 明确跳序列、快照、替换/共存和观察尾段 | 固定手动点的逐跳对照通过；观察截止后的伤害不提前计入；application 身份与本体分开 |
| D：工作台正式接入 | 统一模式入口、保存、报告与曲线 | 冻结配置可复现；改配置标待更新；规则/窗口变更正确走 A/B/C；只运行相关检查及一条成功页面路径 |

阶段 A 可以立即作为下一项工作，先挑选和核对当前冻结配置，不需要先启动大规模数据整理。阶段 6 到此交付的是独立 V1 综合验收及接入设计；真实适配和工作台修改仍是后续实施任务。

# 阶段 2：Buff 生命周期与动态属性

本阶段继续使用小规模合成技能，不需整理游戏数据。03/04沿用阶段0输入；阶段2另有速度、两种充能恢复和Buff消耗共4组输入及手算投影。没有改变游戏项目，也不依赖其构筑或机制库。

## 使用

从项目根目录、使用Python 3.10+：

```powershell
python -m skilltimeline examples/phase0/03-buff-boundary.input.json
python -m skilltimeline examples/phase0/04-dynamic-cooldown.input.json
python -m skilltimeline examples/phase2/09-speed-lock.input.json
python -m skilltimeline examples/phase2/10-charge-parallel.input.json
python -m unittest discover -s tests -v
```

当前机器的可用解释器定位见 docs/phase1/validation.zh-CN.md；PATH中的WindowsApps python别名仍不能作为本轮复现入口。

## 支持范围

- 初始Buff、技能生效/命中触发Buff；辅助技能即使不计输出，其命中仍触发效果。
- 持续、自然到期、reset/extend/none刷新；旧到期事件失效。
- replace/coexist/stack，独立或共享层到期、叠层上限、满层忽略或刷新。
- start/activation/hit后消耗指定层数；同刻事件先使用原状态，消耗和到期位于刷新之前。
- actor Buff修正伤害、攻速、施法速度、CD；单目标的target Buff只提供伤害修正，不能用目标Buff修改角色速度或冷却。
- 动作开始锁定时长，后续变化不改当前动作；直接命中取实际命中时状态。
- 冷却和逐次/并行充能在属性变化后按已完成比例调整剩余时间；到期恢复原速也保留进度。
- effect_events、effect_intervals、remaining_effects供后续时间轴页面使用。

## 本版层数约定

每次技能施加新增1层；初始stacks可以明确预叠层数。每层一个稳定instance_id，每层修正先加总add，再相乘multiply。coexist按独立实例叠加修正。

独立计时在未满层时只增加新层；满层时按at_cap处理，refresh_oldest选择最早创建且仍存活的层。refresh_all对全部存活层执行各自refresh，extend在每层自己的原到期时刻上加duration，不强行对齐。

共享计时在未满层时，先按refresh更新已有层，新层继承共同到期；满层允许ignore/refresh_all。shared与refresh_oldest不组合使用，输入会明确提示。none不改变已有层计时，新增共享层继承原到期。

同effect_id的replace重复施加按refresh处理；不同effect_id但相同replacement_key时，新replace效果移除旧效果。替换发生在命中阶段之后。

## 事件和输出

同刻按恢复 → 开始 → 生效 → 命中 → 到期/消耗 → 刷新 → 属性更新执行。初始Buff在0秒前置存在；其remaining_s=0时仍服务于0秒命中，随后到期。新零时长Buff只产生生命周期记录，不增加之后伤害。

Buff仅在命中之后影响新状态，不回溯同刻其他命中。刷新及消耗均不会影响已经结束的伤害记录。角色在Buff到期时开始的新动作仍读取到期处理前的状态，与阶段0的同刻顺序一致。

effect_intervals按每层记录；刷新将一层的区段切开，观察终点仍存活的区段以observation_end结束，并在remaining_effects给出实际计划到期时间。叠层曲线由区段叠加得到，不把每层的stacks=1误读为全局只有1层。effect_events.stacks表示该事件处理后的同效果总层数。

state_events增加cooldown_adjust/charge_adjust，提供progress、remaining_s、ready_at_s；并行充能按cast_id区分。调整后旧完成事件失效；已恢复完成的CD不会因Buff到期重新进入冷却。

## 代码与后续

skilltimeline/buffs.py负责层数、计时、属性和覆盖区段；engine.py的Timer保存完成比例并负责重排；validation.py负责必要字段及阶段支持检查。stage1接口和无Buff完整输出样例保持可用。

持续实例、DoT与快照在阶段3开发，自动释放在阶段4开发。当前这些输入明确报错；因此无需为本阶段提前整理完整游戏Buff库或安排额外agent。

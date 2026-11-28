# 阶段 3：持续技能、DoT 与伤害快照

本阶段使用可手算合成场景，继续保持独立项目、Python标准库和原有simulate接口。

## 使用

从项目根目录使用Python 3.10+：

```powershell
python -m skilltimeline examples/phase0/05-periodic-snapshot.input.json
python -m skilltimeline examples/phase3/13-dot-independent-snapshot.input.json
python -m skilltimeline examples/phase3/14-dot-survives-parent.input.json
python -m unittest discover -s tests -v
```

当前机器的实际解释器路径见 docs/phase1/validation.zh-CN.md；PATH的WindowsApps别名不可用。

## 定义与数据

kind=periodic表示持续技能本体或DoT，均按实例结算。最小例子：

```json
{
  "kind": "periodic",
  "name": "合成持续伤害",
  "duration_s": 4,
  "owner_scope": "target",
  "instance_policy": "replace",
  "ticks": [{"offset_s": 0, "base": 100}, {"offset_s": 1, "base": 100}]
}
```

offset相对该实例生效时刻，必须非负且小于duration；只结算明确列出的跳伤，不补首跳、尾跳或部分跳。技能通过applications在activation或直接hit时施加效果。

持续实例通过on_hit_applications=[{"effect_id":"ignite"}]在每次明确跳伤后施加新效果。此字段是显式触发声明：没有声明就不会因DoT跳伤再次施加自己，也不会隐式套用主技能直接hit触发列表。施加链必须无循环；本版不使用通用递归伤害脚本。

## 快照与归属

- 每次效果生效固定当时属性，所有后续跳伤使用该快照；原Buff到期或新增不会改变旧实例。
- 新DoT在实际施加时重新读取当前属性，不继承父持续技能的历史快照；其后续跳伤继续使用自己的快照。
- 同刻Buff到期时生成的持续实例仍取到期处理前属性；同刻刚刷新的Buff不会回溯影响实例或首跳。
- 伤害归属沿用原owner_skill_id和cast_id；每个实例另有稳定instance_id。父子关系记录在apply事件的parent_instance_id。
- effect_events的apply事件保存snapshot，可核对已结束实例当时的属性；remaining_effects还保存观察终点的存活实例与快照。

## 生命周期与重复释放

replace默认替换同replacement_key的旧持续实例，在新效果生效时发生，而不是开始施法时发生。coexist明确允许并存。

替换时旧实例同刻已经到达的跳伤先结算，新实例定义的首跳也在命中阶段结算；替换只取消之后的旧跳伤。多个同刻手动释放因此可以各产生首跳，但只有最后替换实例继续存在。

已施加DoT默认独立存在，父技能被替换或到期不会移除它。若定义remove_with_parent=true，才随父实例终止；同刻已到达伤害仍先结算。依附父实例的层在父替换后释放容量，不挤掉新父实例应施加的新层。

自然到期、替换与刷新均有生命周期和覆盖区段记录；观察结束不提前结算未来跳伤。remaining_effects列出尚存实例及计划到期，不把其未来伤害加进总量。

## 本版周期叠层与刷新口径

stack必须明确max_stacks、expiry=independent|shared和at_cap=ignore|refresh_oldest|refresh_all。每次施加一层，未满的独立层按自己的起点计时；同刻申请会先分配容量，不能超上限。

周期效果refresh省略时为reset；支持reset/none。Buff的extend仍支持；周期extend会明确拒绝，因为仅延长时长并不能定义延长部分应在哪些时刻跳伤。

刷新已有周期层时保留其快照与伤害归属，以新实例ID重启其明确ticks，并重新计duration。旧层同刻已到达的跳伤照常结算。刷新不等于用新属性重建旧层；replace才创建当前属性的新实例。

共享层新增且refresh=reset时，已有层按原快照重启、新层按当前属性建立，所有层对齐到新的到期时刻；none则新层继承现有共同到期时间，截掉超出该时间的跳伤。满层行为按at_cap处理。shared不使用refresh_oldest。

这些是独立第一版明确的机制组合，不宣称覆盖游戏内全部DoT刷新变体。真实技能需要其他周期刷新规则时，在接入前补充具体定义。

## 输出与代码

periodic伤害新增effect_id，component=periodic；summary在有周期定义时增加by_component和by_effect，与原by_skill/by_cast一致。原来无周期输入的完整输出仍兼容。

skilltimeline/periodics.py维护周期实例、快照、同刻容量和父子关系；engine.py接入生效/命中/到期与伤害记录；validation.py检查明确的跳伤与有限施加链。

同刻处理分为命中前的请求与快照、命中阶段的首跳、命中后的生命周期提交。这样既保持命中先于到期/刷新，也不会为已满层且忽略的请求生成伤害。

自动释放在阶段4实现，当前auto输入仍明确报错。页面及曲线绘制在阶段5实现；本阶段已有完整伤害记录和曲线数据。

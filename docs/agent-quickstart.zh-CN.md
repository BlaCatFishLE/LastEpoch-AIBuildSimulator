# Last Epoch 构筑模拟器与时序实验室上手指南

适用范围为包含 `tools/skill_timeline/` 的构筑模拟器源码。新 BD 可以走相同的导入和编辑流程。以 **Black Hole（黑洞，`bh2`）**或 **Flame Reave（`fr11mv`）**为主技能、且符合现有时序绑定的构筑，完成 DPS 计算后即可使用时序模式，与配置名或是否为基准 BD 无关。其他主技能按统一 DPS 引擎实际覆盖范围计算，时序模式需要另外接入。

## 1. 准备运行环境

- Windows、PowerShell、Python 3.12 或更新版本。`scripts/le.ps1` 支持根目录下 `.venv/Scripts/python.exe`、`LE_PYTHON` 或 PATH 中的 `python`。编辑器和时序网页无需构建前端。
- 给接手者提供含 **`tools/skill_timeline/`** 的完整源码。编辑器默认从仓库内加载时序模块。真实 BD 的时间轴由编辑器服务在同一端口提供。
- 编辑器需要 `data/current.json` 指向的数据集（含 SQLite 和 manifest），以及 `config/project.json` 指向的规范化 `affix-db.sqlite`。当前指针引用 `phase1-dataset-003`；可从 v0.4.2 Release 取得匹配的 `data.sqlite`，按本地指针校验 SHA-256 再放到指定位置。该数据库也供时序版使用。 [数据库恢复与版本说明](../README.md#获取代码与-dataset)
- 如提供原始角色存档，现用导入路径还需要 tool-native 工具目录与 Node.js。通过 `--tool-home` 或 `LE_TOOL_NATIVE_HOME` 指定工具目录，按需用 `LE_NODE` 指定 Node。已有 BuildSpec 或编辑器导出 JSON 可直接导入。 [存档接入契约](contracts/save-onboarding.md)

## 2. 准备这次要用的 BD

先确认用户交付的是哪份输入，以及要计算的主技能。已有 BuildSpec `build.json` 或编辑器导出 JSON，直接进入下一步；从零搭建可用工作台「新建 BD」。原始角色存档在构筑模拟器根目录执行下方命令，将占位符换成本次参数，案例路径必须全新。

```powershell
.\scripts\le.ps1 import --case 'examples/<新案例名>/case.json' --save '<角色存档路径>' --main-skill '<用户确认的技能ID>' --model research --tool-home '<tool-native 工具目录>'
```

从新案例 `case.json` 的 `build.build_spec` 获取 BuildSpec 路径，在 `onboarding-report.json` 查看导入和准备状态。`research` 负责数据准备和就绪诊断，DPS 在下一步计算。若主技能未确认，先列出候选请用户选择。使用本次实际输入、导入 revision 和稳定技能 ID。

## 3. 从编辑台计算 DPS

在构筑模拟器根目录启动服务，并打开 [本机 BD 编辑台](http://127.0.0.1:8766/)。

```powershell
.\scripts\le.ps1 editor --port 8766
```

1. 点击「导入配置」。在「项目已有构筑」选择对应 BuildSpec，也可用「选择配置 JSON 文件」直接导入 `build.json` 或编辑器导出文件。
2. 核对职业、专精、装备、被动与技能节点。保留基础配置，复制一份用于调整。等待草稿修改保存，换装备候选时点击对应的应用按钮。
3. 打开「条件与 Buff」，选主技能，设定目标、等级、抗性、观察窗口、策略和已映射的 Buff，点击「应用条件到配置」。
4. 点击「计算当前配置」。支持的纯条件变化可复用计划；装备、节点或调度变化会重新绑定。若进入「需要研究」，交接任务与冻结输入，按当前诊断只补具体缺口，再计算当前配置。
5. 点击「查看完整计算详情」，检查主技能、观察窗口、覆盖范围、目标与 Buff。部分覆盖的结果只用于已计算的范围。编辑后从当前配置重新计算并打开新详情；每份详情对应一个冻结的求值。

## 4. 从 DPS 详情进入时序模式

1. 在当前成功报告选「时间轴模式」，也可点击「在独立窗口展开」。如果没有该页签，先确认用的是包含时序接入的源码、当前已完成的报告和受支持的主技能变体。黑洞目前使用含点燃明细的持续伤害与充能绑定；Flame Reave 使用直接命中绑定，含未接入的命中触发或异常的变体需要另行接入。
2. 在「设置与规则」设置停止施法、观察结束和 DPS 窗口。观察截止可晚于停止施法，用来计入实际发生的尾段伤害。DPS 曲线按所选滚动窗口显示；摘要的平均 DPS 用总伤害除以完整观察时长。
3. 从「添加技能」按当前基础职业选择技能，再点击「＋ 添加轨道」。有基础时序的技能可参与动作、冷却与充能；缺少关键时序的技能会注明缺项。只有已接入伤害且具备匹配求值的技能能勾选「计入伤害」。
4. 填手动开始时间，或在每条轨道的「自动设置」选择最速释放、CD 就绪、固定间隔、自动续 Buff 或紧接指定技能。手动释放优先，冲突点照指定时间执行并留记录；固定间隔跳过的点不推迟后续时点。自动续 Buff 需选择要维护的 Buff。
5. 要让 Flame Ward 接在 Enchant Weapon 后面，在 Flame Ward 轨道选择「紧接指定技能」，前置技能选 Enchant Weapon。每次前置技能生效时尝试释放一次。若动作占用、冷却未好或充能不足，本次跳过并留记录。任意轨道都可选择该规则，可串联多个技能。
6. 需要单独控制条件时，在「动态 Buff 与条件窗口」填写状态或层数、生效时刻和持续时间。已由轨道接管的 Buff 显示「以时间轴为准」。以当前报告已有的真实 Buff 公式为准，未绑定的游戏机制依然属于缺口。
7. 点击「运行模拟」，看技能释放、Buff 覆盖、DPS 曲线、累计伤害和跳过/冲突。在同一冻结构筑和目标下，若要对已有伤害绑定的第二个专精技能计伤，先让它作为主技能成功计算一次，再从配套的成功报告进入时间轴并勾选对应技能。
8. 点击「保存时间轴到 BD」。返回编辑台查看独立的「时间轴模式」平均 DPS 与总伤害。修改装备、节点或条件后先重新计算 DPS，再运行并保存时间轴；原摘要会显示「待更新」。

另有 [独立时序实验室](http://127.0.0.1:8871/)，在 `tools/skill_timeline/` 目录用 `python -m skilltimeline serve --port 8871` 启动，用于示例和独立输入。真实 BD 的动态 Buff 与统一伤害公式通过 `8766` 的详情页求值。 [时序模式设计与覆盖](contracts/timeline-skill-binding-v1.zh-CN.md)

## 5. 工程地图

| 目录或入口 | 职责 |
|---|---|
| `LastEpoch-BuildSimulator/scripts/le.ps1`、`scripts/le_pipeline/` | CLI 与正式原始存档接入编排 |
| `tools/save_import/`、`tools/build_import/` | 解码存档、生成 BuildSpec 和 `calculation-input` |
| `data/`、`tools/ingest/`、`tools/affix_db/` | 目录数据、词缀取值、不可变构筑 revision 和本机工作区 |
| `knowledge/`、`tools/phase3/rules/` | 可复用机制与规则，包括 `skill-timing-v1.json` 基础时序注册表和 `timeline-support-v1.json` 辅助技能绑定规则 |
| `tools/bd_editor/` | 编辑、条件、计算编排、研究任务；`timeline.py` 接入冻结求值、动态求值服务及保存，`timeline_registry.py` / `timeline_support.py` 解析时序库和当前构筑绑定 |
| `tools/phase3/src/le_calc/` | 统一计算计划、求值器、伤害组件与玩家报告；`plan_v4.py` 执行统一计划，`report_ui/` 生成 DPS 详情 |
| `tools/skill_timeline/skilltimeline/engine.py`、`automation.py`、`buffs.py`、`periodics.py` | 事件调度、自动规则、Buff 生命周期、持续效果 |
| `tools/skill_timeline/skilltimeline/bindings.py`、`le_bindings.py`、`le_dynamic.py` | 技能绑定及事件时刻对统一伤害求值；`le_bh.py`、`le_fr.py` 分别接入黑洞、Flame Reave |
| `tools/skill_timeline/skilltimeline/web/` | 详情页和独立模式共用的轨道编辑、曲线与结果界面 |

`存档/BuildSpec → 编辑器配置 → 冻结构筑与条件 → plan-v4 执行 → result-v6 与 DPS 详情 → 时间轴读取同一求值并按事件重算 → 独立时间轴摘要` [架构与契约](architecture.md)

## 6. 交接给另一位使用者或 agent

- **交接工程**：提供本指南、当前仓库源码和匹配的数据恢复说明。数据库仍使用 v0.4.2 Release 的 `data.sqlite`；v0.5.0 起的源码已包含 `tools/skill_timeline/`。
- **交接构筑与方案**：在 BD 编辑台「导出配置」取得构筑和目标/Buff 条件；在时间轴「导出配置」另存释放规则与动态窗口。如需对照输出，再在时间轴「导出结果」。接手者先导入 BD、重新计算，再从兼容的时序页面载入时间轴配置。仅在接收者确实需要时分享原始存档；日常无需共享整个 `data/editor-workspace/`。
- **识别产物**：工作区的 `evaluations/<evaluation-id>/` 保存求值的冻结配置、计划与报告；`timeline/current.json` 是该配置的最新时序摘要，`timeline/runs/<run-id>/` 保存各次时序输入和结果。这些目录位于 `data/editor-workspace/<config-id>/`。本机 `127.0.0.1` 链接仅在启动该服务的机器上可用。
- **接手指令模板**：`先读 AGENTS.md 和 docs/agent-quickstart.zh-CN.md。用我提供的角色存档 / BuildSpec / 导出配置，主技能为 <名称及 ID>，目标和窗口为 <设置>。导入并计算当前配置；如果支持时间轴，使用 <释放规则和 Buff 窗口> 运行并保存。回报覆盖范围和相关产物。缺映射时列出当前缺口。`

接手 agent 以当前输入与项目工作规则为准。日常只检查当前任务所需依赖和相关路径。 [AGENTS.md](../AGENTS.md) · [完整工作流](workflow.md) · [当前状态](current-status.md)

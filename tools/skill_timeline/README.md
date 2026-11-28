# SkillTimeline

统一 DPS 详情页使用本目录的时序引擎、自动规则、Buff 生命周期和公共网页。真实 BD 从项目根目录用 `scripts/le.ps1 editor --port 8766` 打开。接入范围和使用顺序见 [上手指南](../../docs/agent-quickstart.zh-CN.md)。

从本目录运行 `python -m skilltimeline serve --port 8871` 可打开独立实验室，使用随附的合成情景。也可运行 `python -m skilltimeline examples/phase0/01-manual-hit.input.json` 直接导出结果。集成上下文使用 BD 编辑器的统一伤害求值。

[行为规格](docs/phase0/specification.zh-CN.md) · [输入输出](docs/phase0/data-contract.zh-CN.md) · [技能绑定](docs/integration/skill-binding-v1.zh-CN.md)

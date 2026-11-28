# 阶段 1 验证记录

日期：2026-11-14。本记录为本轮实测，与阶段0手算资料区分。

## 自动测试

在独立项目根目录运行标准库 unittest：27 tests，0 failures，0 errors，0 skipped。测试耗时约0.21秒。

测试覆盖阶段0的01/02/08投影、完整输出样例、瞬发与动作并集、旧CD计时器失效、开始/生效CD起点、逐次/并行充能、初始缺失充能、强制无充能释放、同刻顺序、静态速度与伤害修正、观察/停止边界、显示采样不改伤害、输入不变性、字段错误和CLI成功/失败路径。

第一次测试中有一个测试辅助输入把observe=2与默认stop=4组合，违反observe>=stop；已将该场景正确设为stop=2、observe=2，保留“0秒伤害在1秒时退出滑窗”的断言。最终27项通过。

## 实际结果

| 场景 | 释放次数 | 强制释放 | 观察伤害 |
|---|---|---|---|
| 01-manual-hit | 2 | 0 | 200 |
| 02-manual-conflict | 2 | 1 | 200 |
| 08-charge-forced | 3 | 1 | 300 |

JSON结果保存于 reports/phase1/。01完整输出与阶段0的手算完整输出对象相同。02第二次释放同时报告action_busy/cooldown；08第三次零充能释放仅执行技能，恢复仍为5秒、10秒各一充能。

## 当前机器复现命令

当前PATH中的python是不可用的WindowsApps别名。本轮使用下列已有的基础解释器，未使用旧项目模块或旧项目虚拟环境：

```powershell
$timelinePython = 'E:\DSH\home\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
& $timelinePython -m unittest discover -s tests -v
& $timelinePython -m skilltimeline examples/phase0/01-manual-hit.input.json
```

上述命令从SkillTimeline项目根目录执行。其他机器使用其安装的Python 3.10+即可，无项目专属运行时依赖。

## 尚未包含

动态Buff/CD、持续实例、DoT、自动释放和网页尚未实现。本轮只验证阶段1及基础曲线数据，没有网页验收。

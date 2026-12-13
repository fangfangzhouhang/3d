# 本轮离线复验命令

使用能运行项目原有 `acceptance/verify-six-step.py` 的 Python、Node、Playwright 和 Chromium 环境。若 Node 无法直接找到 Playwright，请将 `MCV_PLAYWRIGHT_PATH` 指向已安装的 playwright 包目录，`MCV_QA_BROWSER` 指向本机 Chrome 或 Chromium 可执行文件。复验版本见 `runs/11-visit-final/result.json`。

在仓库根目录执行以下命令。

```powershell
python -B acceptance/workflow-arm-1213/replay.py
```

脚本把独立副本和测试数据放在临时目录中，先校验程序和改动过的测试文件，再沿用原验收器的串口拦截，依次执行定向 Python 测试和浏览器脚本。结果另存至启动时打印的目录。可在命令末尾加 `check` 只校验输入、收集用例及检查浏览器脚本语法，或加 `python`、`browser` 单独运行一组。加 exit 只测退出导航。浏览器组先测退出，再跑复检和保存。避免在同一份源码上同时启动多个桥。

## 文件索引

- `summary.json` 记录测试身份、来源摘要、分组结果和逐项观测值。实际 Python 测试时的应用与最终浏览器输入只差 `webui/six-step.js` 和 `webui/app.js`。复现脚本使用最终 155 文件清单。
- `runs/01-original-failure` 是修复前反例，`runs/03-legacy-failure` 是随后发现的一次性点动兼容问题。两组失败均保留。
- `runs/04-legacy-fixed` 和 `runs/06-workflow-final` 是最终 Python 计数组，合计 117 项和 61 个子测试。目录 02、05 是阶段核查，不重复计数。第 06 组的 `tests.xml` 保存实际等待、拒绝码、模拟板位置、账本和重试数据。
- runs/09-exit-before 留存退出修复前的失败。runs/10-exit-fixed 复核了 1 项导航测试的 12 种组合，包含微调结束事件、延迟返回和解除失败替身。runs/11-visit-final 为末版复检与保存。两项均与 155 份应用文件逐项匹配。所选末版原始截图在 screens/，均为离线模拟。
- runs/07-browser-initial 与 runs/08-browser-final 属于前两版。为保留引用，目录 08 沿用原名，其中截图、应用清单、补丁和摘要均对应退出补丁之前的版本。独立复核的版本、范围与相对来源见 [独立资料索引](INDEPENDENT.md)。
- `session-only.patch` 针对本轮修改前已经有界面改动的源码备份。它不适合直接叠加在原分支 HEAD 上。前后文件摘要与差异统计见 `patch-summary.json`。
- `SHA256SUMS` 对照本目录内的交付文件。原始测试日志和 XML 中的机器名、本地路径已脱敏，`summary.json` 内原始日志的摘要仅供溯源，归档后文件的摘要以 `SHA256SUMS` 为准。

本目录没有真机、真实运动或喷洗验收结论。


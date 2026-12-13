# 会话授权末版复验

本目录对应弹窗显示时常驻武装状态的版本。与[上一轮完整复跑](../workflow-arm-replay-1213/README.md)逐项比对，278 个输入中只有 webui/styles.css 新增了两行。弹窗打开时，状态标签显示在遮罩上层，不截获点击。旧归档的脚本绑定上版样式摘要，拿来核对当前源码会报版本不符。请使用本目录入口。

## 本次结果

| 项目 | 结果 |
|---|---|
| 应用和隔离 | 已核对 155 份应用文件、2 份支持文件和全部补丁文件。浏览器运行期间再次核对临时副本 276 份文件，均一致 |
| 入口检查 | 117 个 Python 用例的身份与既有清单逐一匹配，3 份浏览器脚本语法通过 |
| 退出导航 | 1 项测试、12 种组合通过。使用微调结束事件和延迟、失败回执替身 |
| 复检保存 | 浏览器用例通过。生成 39 张图，本目录收录 5 张原图 |

本次仅执行 check 和 browser。上次 Python 定向测试的 117 项主测试与 61 项子测试通过记录见[旧版原始记录](../workflow-arm-replay-1213/tests.xml)。这次没有重复执行 Python 业务测试。浏览器使用本机回环、模拟设备和串口拦截。流程脚本未单独断言弹窗遮罩的像素层级，不据此宣称人工触屏或实机验收。

## 如何复跑

在仓库根目录运行，沿用[原有的本机依赖与环境变量](../workflow-arm-1213/REPLAY.md)。本目录脚本直接读取当前仓库源文件、上一级的 verify-six-step.py 和本目录清单。它将程序复制到临时目录，验证串口拦截后再启动测试，不要同时启动同源模拟桥。

    python -B acceptance/workflow-arm-final-1213/replay.py check
    python -B acceptance/workflow-arm-final-1213/replay.py browser

需要重做完整定向测试时，省略末尾参数即可依次执行 Python 和两组浏览器用例。新结果保存在脚本打印的临时输出目录。回放入口拒绝应用文件不符、用例缺失、失败或跳过。

## 证据与补丁

- [实测摘要](summary.json) · [检查日志](check.log.txt) · [浏览器日志](browser.log.txt) · [复跑输入](input-sha256.json) · [交付文件校验](SHA256SUMS)
- [授权解除](screens/05-expired.png) · [重新授权后回位](screens/05-arrived.png) · [短屏保存](screens/06-complete.png) · [宽屏报告](screens/06-complete-wide.png) · [全组截图摘要](screens-sha256.json)
- [本轮补丁](session-only.patch) 相对于本轮开工前已含其他未提交改动的 before-session-d6188b99 备份。不要直接用于干净的 HEAD。已在独立副本实际应用补丁，核对文件字节一致。[差异详情](patch-summary.json) 共 12 个文件，新增 780 行、删除 93 行。生产代码 8 个文件，新增 287 行、删除 54 行。测试 4 个文件，新增 493 行、删除 39 行。
- 应用摘要为 05bc5d667618240eb6851f7a0bb33b46eb0b9c83bb5cb379a283aa60b37153f5。补丁摘要为 17eb1519fa0b1444587bde132d35c913706691e909db31ef442c988b02f8881c。日志隐去了本机结果路径与本地维护配置提醒，原始摘要见实测摘要。

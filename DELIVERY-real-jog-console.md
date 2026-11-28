# 实机点动控制台交付说明

2026-11-25。本地分支为 feat/real-jog-console，worktree 为 D:\大创\wt-real-jog-console，父提交为 c6a07c0e2e7cc1086488125c9494204750cca031。

## 文件与范围

| 文件 | 改动 |
| --- | --- |
| MicroCleaningVision/webui/pages.js | 扩展既有 Jog 页面。显示 XY 步数与毫米，复用壳层的步长状态和 320 步默认档，加入四方向、自动武装和禁用原因。方向提交在状态刷新间保持互斥，STOP 点击会取消尚未提交的点动。 |
| MicroCleaningVision/webui/styles.css | 只增加控制台的读数卡、触摸方向盘、响应式排布及确认期间 STOP 的显示层级，复用既有按钮、卡片和配色。 |
| MicroCleaningVision/webui/qa/test-real-jog-console.mjs | 新增 2 项无头 Edge 浏览器集成测试。以真实网页代码和回环 HTTP 驱动桥，测试夹具全程替换 serial.Serial。 |
| DELIVERY-real-jog-console.md | 本交付说明。 |
| test-log-final.txt | 最终一次 Python 全量回归的完整 stdout 和 stderr。 |

生产代码新增文件 0。修改限于 Jog 类、其常量及专用 CSS，既有桥、壳层、协议、导航和部署设置都保留。浏览器测试使用仓库现有 QA 所采用的 Playwright 和 Edge。失败尝试、截图和补充测试日志保存在 worktree 内已忽略的 MicroCleaningVision/output/real-jog-console-qa/。

### 改动量

| 类别 | 文件数 | 增加行 | 删除行 |
| --- | ---: | ---: | ---: |
| 生产代码 | 2 | 103 | 1 |
| 测试 | 1 | 270 | 0 |
| 文档和交付日志 | 2 | 100 | 0 |
| 合计 | 5 | 473 | 1 |

## 操作行为

#jog 页面在 Mock 和 Real 下都用 /api/intents 执行 zero / arm / jog / confirm / stop。方向按钮使用点动台自己的组合操作。点击方向时，如果桥还未武装，先等待一次武装成功，再检查当前页面是否仍属于原会话并允许点动，然后提交 jog。用户通过原有确认弹窗决定是否执行。位置未知、忙、已停止或待确认时，方向盘会禁用并显示原因。停止按钮在确认期间仍可触达。

Real 显示「实机 · 位置为脉冲账本」，隐藏「无目标滑动微调 →」。Mock 保留模拟文案和滑动微调入口，控制台动作由桥的模拟设备处理。顶栏及其他页面沿用既有文案，可能显示 MOCK。读数采用 320 步每毫米，含义为脉冲账本估算。

## 测试与失败集合

从 worktree 的 MicroCleaningVision/ 运行以下命令。全量命令的 pytest 参数与上一轮一致，JUnit XML 输出到本次证据目录。浏览器测试可通过 MCV_PLAYWRIGHT_PATH、MCV_QA_BROWSER 或 MCV_QA_PYTHON 指定现有运行环境。

~~~powershell
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONDONTWRITEBYTECODE='1'
$mcvEvidence = Join-Path ([IO.Path]::GetTempPath()) 'mcv-real-jog-console-20261125'
[IO.Directory]::CreateDirectory($mcvEvidence) | Out-Null
node --test webui/qa/test-real-jog-console.mjs
node --test --test-isolation=none webui/docs/test-components-delta10-routing.mjs
python -m pytest test/control_system/serial/ -q
python -m pytest test/test_web_bridge.py test/control_system/ -q
python -m pytest test/ -q --tb=short --junitxml (Join-Path $mcvEvidence 'final-full.xml') 2>&1 | Tee-Object -FilePath '..\test-log-final.txt'
~~~

| 范围 | 基线 c6a07c0 已验收结果 | 交付结果 |
| --- | --- | --- |
| 串口 | 71 通过，18 子测试通过 | 71 通过，18 子测试通过 |
| Web 桥和控制系统 | 431 通过，207 子测试通过 | 431 通过，207 子测试通过 |
| Python 全量 | 904 通过，2 失败，377 子测试通过 | 904 通过，2 失败，377 子测试通过 |
| 浏览器端到端 | 本单新增 | 2 通过 |

全量两边均收集 906 项测试。失败集合逐项一致，新失败 0。清单的 unittest 口径中，一项是断言失败、一项是 KeyError。pytest 将两项都计入失败汇总。

| 失败用例 | c6a07c0 | 交付 |
| --- | --- | --- |
| JogPageTkTests.test_connect_only_page_disabled | 失败 | 失败 |
| JogPageTkTests.test_mock_page_arms_and_jogs_to_320 | 失败 | 失败 |

本轮在未改代码的基础上重新运行一次全量时，记录到 903 通过、3 失败。额外一项为 RetentionTests.test_popup_only_accepts_events_for_its_stable_task 的 Tcl 初始化错误（invalid command name "tcl_findLibrary"）。该项在同一基线单独复跑和交付全量均通过。最终验收与施工单指定的 c6a07c0 已验收失败集合对照，尝试日志留在忽略目录。

交付候选首轮全量中的额外失败为 TkTests.test_own_tk_key_events_repeat_stop_and_close，报错为读取 Tcl init.tcl 失败。该用例单独复跑和交付全量均通过。原始日志和 XML 已保留。

浏览器 Real 用例验证了真实页面发送 arm → jog → confirm、位置读回、同档连续点动、确认期间 STOP、读取阻塞期间同连接 STOP。停止的在途运动无已完成命令记账，位置变为未知。Mock 用例验证了已武装时直接发送 jog、武装失败只显示错误、迟到的武装响应在 STOP 后不再触发 jog。两组点动测试均断言控制 POST 目标只有 /api/intents。既有 Delta 10 滑动入口路由用例单列复跑，1 通过。

## app.js 例外与交付边界

本轮无需动用 app.js 例外。现有路由转发只在 treatment 和 slide-align 下将 arm、jog、运动确认改走 /api/treatment。点动台保留在 #jog，继续使用通用发送和确认逻辑。

本轮 Real 模式验证仅在替换串口构造器的测试夹具内运行。未启动连接实机的桥，未接触设备，未部署、未合并、未推送。物理运动效果和触摸屏实机点验由后续验收完成。

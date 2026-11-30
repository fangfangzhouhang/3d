# 封面移除顶栏

2026-12-01。按 `D:\大创\ui-cover-fix-brief.md` 施工。工作树 `D:\大创\wt-ui-cover-fix`，分支 `feat/cover-no-nav`，基线 `feat/ui-merge-knob-camera` @ `de77a4593ba03d4ae02b44093e22bd94d7e1817c`。基线工作树干净，Python 与上一轮 S5 的 25 个 JavaScript 入口逐套对齐后才开始修改。

## 改动清单

- `MicroCleaningVision/webui/app.js` 在 `home` 不挂载顶栏，封面从视口顶部开始。返回封面时收起顶栏日志抽屉。离开封面后重新挂载原顶栏。桥状态刷新时保留封面 DOM，使长按目标在 4 秒内持续可用。
- `MicroCleaningVision/webui/pages.js` 与 `styles.css` 保留封面品牌、图片和「开始」。品牌标题接入原 4 秒长按与 PIN 流程。短按不解锁，点「开始」进入第 1 步扫描页面，不发送设备意图。
- `MicroCleaningVision/webui/qa/test-ui-merge-navigation.mjs` 验证封面顶栏节点数为零、品牌短按与长按、桥状态刷新后的长按连续性、日志抽屉收起和第 1 步入口。其余 10 页逐页验证原有顶栏、工具、停止入口和可见出口。徽标状态用例逐字节保留。原始导航回执含 11 页退出路径和封面测量值。

## 回归对照

| 检查 | 开工前 | 完工后 | 新增失败 / 跳过 |
| --- | ---: | ---: | ---: |
| Python 全量 | 872 + 390 子测试 | 872 + 390 子测试 | 0 / 0 |
| JS 组件与结构 | 94（10 套） | 94（10 套） | 0 / 0 |
| JS 浏览器 | 32（15 套） | 32（15 套） | 0 / 0 |
| 其中导航与徽标 | 2 | 2 | 0 / 0 |

每个 JS 入口的基线与完工数字均与上一轮 S5 一致。Python JUnit 测试身份逐项一致。定向导航先通过 2 项，补充日志抽屉断言和截图后随全量回归再次通过 2 项。所有浏览器证据来自本机 Mock 或替身环境。真实设备验收由现场接续。

## 原始证据

- [UI-COVER-FIX-EVIDENCE-20261201.zip](UI-COVER-FIX-EVIDENCE-20261201.zip) 内含基线和完工各 25 份 TAP 原文、两轮 Python 控制台输出与 JUnit、定向导航 TAP、浏览器原始 JSON、日志和图片、源码覆盖文件校验值及回放工具。`runs/cover-fix-comparison.json` 列出逐入口对照。`cover-no-header.png` 和 `cover-start-scan.png` 记录 1280×800 下的封面与第 1 步。工作树原始输出目录为 `MicroCleaningVision/output/qa/ui-cover-fix-20261201/`。
- [UI-COVER-FIX-FILES.sha256](UI-COVER-FIX-FILES.sha256) 记录本次全部源码、测试、文档与证据包的工作树字节 SHA-256，可用 Get-FileHash 对照。Git 入库按现有设置把文本换行规范为 LF。校验表自身的哈希可用 `Get-FileHash -Algorithm SHA256` 在本地单独计算。施工单 SHA-256 为 `f9c674d942eda1ae6f43a6665ec2f1ab2df84ae7a87f84a18d0112c1863759ce`。

## 复现

本机使用 Python 3.12.4、pytest 9.2.0、Node.js 24.15.0、Playwright 1.62.1 和 Edge 158.0.4370.45。基线在空白 `de77a45` 工作树执行，完工在修正工作树执行。两个工作树需要相同的 Python 环境。将证据 ZIP 解压到下述 `$bundle`，选择待测 `$root` 及 `$phase` 后运行。JS 回放会为每组创建快照，隔离旧测试的输出。沿用上次交付的 Windows 清理适配器，仅清理测试启动的 Mock 桥进程树。

```powershell
$root = 'D:\大创\wt-ui-cover-fix'
$bundle = Join-Path $env:TEMP 'mcv-cover-evidence'
$phase = 'final' # 在基线工作树填 baseline
$base = 'de77a4593ba03d4ae02b44093e22bd94d7e1817c'
$out = Join-Path $env:TEMP ('mcv-cover-replay-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $out | Out-Null
Set-Location (Join-Path $root 'MicroCleaningVision')
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
$env:PYTHONUTF8 = '1'
& $py -m pytest test/ -q --tb=short --basetemp (Join-Path $out "$phase-python-temp") --junitxml (Join-Path $out "$phase-python.xml") 2>&1 | Tee-Object (Join-Path $out "$phase-python.log")
if ($LASTEXITCODE) { throw "Python regression failed for $phase" }
$env:MCV_QA_PYTHON = $py
$env:MCV_PLAYWRIGHT_PATH = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules\playwright'
$ref = Get-Content -Raw -Encoding UTF8 (Join-Path $bundle 'reference\s5-comparison.json') | ConvertFrom-Json
$all = @($ref.final_js.path)
$groups = [ordered]@{
  a = @(0..11) + @(14,15)
  b = @(12,13,16,17,18,19)
  c = if ($phase -eq 'baseline') { @(20..24) } else { @(24) + @(20..23) }
}
foreach ($group in $groups.Keys) {
  $suites = @($groups[$group] | ForEach-Object { $all[$_] })
  & $py (Join-Path $bundle 'tools\mcv-ui-merge-run-js.py') --root $root --evidence $out --tag "$phase-$group" --baseline $base --adapter (Join-Path $bundle 'tools\gate5-owned-mock-cleanup.cjs') --process-helper (Join-Path $bundle 'tools\gate5-owned-bridge-process.py') @suites
  if ($LASTEXITCODE) { throw "JavaScript regression failed for $phase-$group" }
}
```

本次交付停在本地提交。推送与部署均未执行，由 Muse 接续验收。

---

# 主界面并入旋钮与相机

2026-11-30。施工单 `D:\大创\ui-merge-brief.md`。工作树 `D:\大创\wt-ui-merge2`，分支 `feat/ui-merge-knob-camera`。基线 `d7f397aeed9070ea9744db8a66453622d257ac48`，实现提交 `05c1f1ce7efe078494ed50bdca0f572f84cfb9c6`。旧参考树 `wt-ui-merge-main` 回读 `0033c6e`。本次只作本地软件交付，验收与部署由 Muse 接续。

## 操作结果

- 11 个注册页面共用常驻顶栏。Logo 点按回主页，长按 4 秒进入既有 PIN 维护。五步按钮只切页面，未到步骤显示置灰原因。封面主体唯一操作为「开始」。两个工具入口在顶栏常驻，返回时恢复来源页面、流程步和审核或复检模式。
- 手动控制页左侧使用工作页的相机状态和帧，右侧挂载原 `TouchKnobElement`，方向点动在折叠区。旋钮、方向键和读数共用桥的武装与位置。持续和一次性武装、人工归零、停止、超时和双限位各走既有契约。1024×600 横屏浏览器验证了相机区和旋钮盘可以同屏看到。
- 实时画面页使用工作页发布的预览帧，提供拍照、去手动和回扫描步。工具导航无设备意图。首次相机未开启时显示对应状态，由操作员在工作页显式打开相机。暂停预览时不把拼接全图当作实时帧。
- Python 只在 `demo/web_bridge.py` 增加一条现有 `/api/intents` 接线。拍照从桥已发布的预览取 PNG，复用 `demo.run_package.export_image`，存入运行输出的 `camera-captures/`。文件名和回执记录 `camera` 或 `mock`，写盘与运动状态锁分开。无帧拒绝存证。未引入第二套取帧、文件写入器、相机参数或新 URL 路由。

## 改动清单

- 生产 18 个。`MicroCleaningVision/demo/web_bridge.py` 及 `MicroCleaningVision/webui/` 下的 `adjust.js`、`annotation.js`、`app.js`、`camera-view.js`、`delta8.css`、`flow.js`、`index.html`、`knob-controls.js`、`knob-test.js`、`live-view.js`、`loop.js`、`manual-control.css`、`manual-control.js`、`pages.js`、`slide-align.js`、`styles.css`、`treatment.js`。
- 测试 7 个。新增 `qa/test-ui-merge-navigation.mjs`、`qa/test-ui-merge-live.mjs`。更新手动页原五例与现行组件或滚动断言，涉及 `qa/test-real-jog-console.mjs`、`qa/test-touch-scroll-delta12.mjs`、`docs/test-components-delta8.mjs`、`docs/test-touch-scroll-delta10.mjs`、`docs/test-touch-scroll-delta11.mjs`，保留各入口的测试数量。
- 文档与证据 11 个。包括本记录、受影响的项目记忆、进度与提交日志、机器快照、证据包和文件清单。完整路径见 [UI-MERGE-FILES.sha256](UI-MERGE-FILES.sha256)。

## S0 与 S5

| 类别 | S0 通过 | S5 通过 | 新增失败 / 跳过 |
| --- | ---: | ---: | ---: |
| Python 全量 | 872 + 390 子测试 | 872 + 390 子测试 | 0 / 0 |
| JS 组件与结构 | 94（10 入口） | 94（10 入口） | 0 / 0 |
| 浏览器（现行及兼容） | 29（13 入口） | 32（15 入口） | 0 / 0 |

Python JUnit 比对保留全部 872 个测试身份。浏览器新增 2 项导航和桥模式验证、1 项实时画面和拍照验证。手动页保留 5 个用例，替身串口确认持续武装后旋钮与方向按钮共用账本，Z 请求 5000 步实际发送 `PULSEZ 4990 UP`，请求标识与削边回执匹配。软件上验证一次性确认、取消零串口、同连接 STOP、双限位和计数边。一张 Mock 预览保存前后 PNG 字节一致。

| 入口 | S0 | S5 |
| --- | ---: | ---: |
| `webui/docs/test-components-delta5.mjs` | 5 | 5 |
| `webui/docs/test-components-delta6.mjs` | 20 | 20 |
| `webui/docs/test-components-delta7.mjs` | 10 | 10 |
| `webui/docs/test-components-delta8.mjs` | 13 | 13 |
| `webui/docs/test-bench-components-delta8.mjs` | 5 | 5 |
| `webui/docs/test-components-delta9.mjs` | 12 | 12 |
| `webui/docs/test-components-delta10-pages.mjs` | 9 | 9 |
| `webui/docs/test-components-delta10-routing.mjs` | 1 | 1 |
| `webui/qa/test-touch-knob.mjs` | 18 | 18 |
| `firmware/common/compat/stage1/tests/test_repository_layout.mjs` | 1 | 1 |
| `webui/docs/test-delta10.mjs` | 1 | 1 |
| `webui/docs/test-editor-delta7.mjs` | 1 | 1 |
| `webui/docs/test-slide-align-delta9.mjs` | 1 | 1 |
| `webui/docs/test-slide-align-delta91.mjs` | 1 | 1 |
| `webui/docs/test-touch-scroll-delta10.mjs` | 1 | 1 |
| `webui/docs/test-touch-scroll-delta11.mjs` | 1 | 1 |
| `webui/docs/test-touch-scroll-delta9.mjs` | 1 | 1 |
| `webui/docs/test-touch-scroll-delta91.mjs` | 1 | 1 |
| `webui/docs/test-treatment-delta8.mjs` | 1 | 1 |
| `webui/qa/test-dataset-upload-delta12.mjs` | 2 | 2 |
| `webui/qa/test-real-jog-console.mjs` | 5 | 5 |
| `webui/qa/test-touch-knob-bridge.mjs` | 12 | 12 |
| `webui/qa/test-touch-scroll-delta12.mjs` | 1 | 1 |
| `webui/qa/test-ui-merge-live.mjs` | 新增 | 1 |
| `webui/qa/test-ui-merge-navigation.mjs` | 新增 | 2 |

## S4 逐页说明

以 `d7f397a` 为改前。按同一状态同时可见的说明块计行，`<br>` 分行。每行按 Unicode 字符含空格和标点计数。标题、按钮、参数标签、设备状态、位置数字、来源标识、实时结果和弹窗单列核对。工作、审核、报告、处理台、滑动微调按页面所能进入的状态计最大值。置灰原因作为公共顶栏状态另外检查。

| 注册页 / 状态 | 改前最多说明行 | 改后最多说明行 | 本轮处理 |
| --- | ---: | ---: | --- |
| home | 4 | 2 | 去掉铺满封面的触发提示和并列装饰字，保留课题副标题与示意图说明 |
| work / 常规 | 9 | 4 | 去重复简介和固定设备模式，保留人工对位、脉冲账本、模拟扫描及归档说明 |
| work / 微调对位 | 5 | 5 | 缩短对位状态、归零异常、目标入口和一次性武装提示 |
| work / 微调确认 | 3 | 4 | 拆开继续与撤销说明，保留账本、反向回退和人工确认 |
| detect | 1 | 0 | 去掉建设中说明，使用相机实时状态 |
| review / 审核 | 4 | 2 | 缩短目标详情、补标和只读名单说明，去掉重复的动作引导 |
| review / 复检 | 3 | 3 | 缩短坐标复检与清洗率定义，保留 Mock 面积来源 |
| monitor | 1 | 1 | 缩短未开放说明 |
| report / 空态 | 1 | 1 | 缩短报告何时生成 |
| report / 有结果 | 6 | 4 | 删除与按钮及复检来源重复的说明，精简计算式与均值口径，保留纳入与排除事实 |
| jog | 3 | 2 | 保留人工计数零点、归零前确认 Z 位于最低点，使用桥实时位置与边界回执 |
| gallery | 2 | 2 | 缩短内部演示及滑动微调说明 |
| annotation | 6 | 5 | 合并拖顶点修改与边中点加点提示，保留长按顶点删除 |
| treatment | 3 | 3 | 缩短脉冲证据来源及进入微调的说明 |
| slide-align | 4 | 5 | 拆分移动确认和账本坐标说明，缩短范围后缀 |

复核本轮最接近长度上限的行。滑动微调的旧目标示意范围在两轴窗口后缀缩短后最多 30 字。微调异常态合并后的归零说明最多 28 字。报告计算式和均值分别成行。手动页的计数零点和归零文案分别为 `计数零点（人工）· 非物理限位` 和 `人工归零前，确认 Z 已在最低点。`。

额外安全核对：公共顶栏保留每个未达流程步的可见原因。手动页保留上、下限位各自的 fitted 与触发状态、到边未动、削边请求与实际步数、吞格记录。微调的归零、确认和撤销说明及现有操作边界保留。没有新建说明页，未转移说明文字。

## 原始证据及复现

- [原始证据 ZIP](UI-MERGE-EVIDENCE-20261130.zip) 包含 S0 至 S5 的原始 TAP、Python 输出与 JUnit、路由结果、串口替身记录、保存的 Mock 帧和浏览器截图。包内 `EVIDENCE.sha256` 用于逐文件复核。`runs/s5-comparison.json` 是逐套对照及保护路径结果。S5 定稿日志为 `runs/s5-released-{a,b,c}-*.tap.log`，导航夹具补跑见 `runs/s5-navigation-final-*.tap.log`。补跑只增加了等待处理台已挂载的条件，生产源码与其他最终回归字节一致。
- 先在 `MicroCleaningVision/` 使用项目 `.venv`。本机用 Python 3.12.4、Node 24.15.0、pytest 9.2.0 和本机 Edge，Playwright 通过 `MCV_PLAYWRIGHT_PATH` 指定。下面的 Python 命令在基线和实现提交各运行一次，分开输出目录。

```powershell
$out = 'output/qa/ui-merge-replay'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
& .\.venv\Scripts\python.exe -m pytest test/ -q --tb=short --basetemp "$out/python-temp" --junitxml "$out/python.xml"
```

解压证据包后，由仓库根执行下列 PowerShell。`$bundle` 取解压目录，`$env:MCV_PLAYWRIGHT_PATH` 取可用的 Playwright 模块目录。隔离复制用于防止旧测试覆盖历史截图和汇总。`gate5-owned-*` 为仓库此前验收使用的仅替身子进程清理适配，不修改测试或产品运行源码。

```powershell
$root = (Get-Location).Path
$out = Join-Path $root 'MicroCleaningVision/output/qa/ui-merge-replay'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$suites = @((Get-Content -LiteralPath "$bundle/runs/s5-comparison.json" -Raw | ConvertFrom-Json).final_js.path)
& "$root/MicroCleaningVision/.venv/Scripts/python.exe" "$bundle/tools/mcv-ui-merge-run-js.py" `
  --root $root --evidence $out --tag replay `
  --baseline d7f397aeed9070ea9744db8a66453622d257ac48 `
  --adapter "$bundle/tools/gate5-owned-mock-cleanup.cjs" `
  --process-helper "$bundle/tools/gate5-owned-bridge-process.py" @suites
```

复跑 S0 时在 `d7f397a` 干净检出中用上述脚本，入口取 `baseline_js.path`。文件清单记录 Git 存储字节和本机工作树字节的 SHA-256，便于在不同换行配置下复核。清单自身单独核验。

## 回归记录与边界

- S0 初轮 Windows `taskkill` 清理失败，已有适配恢复全部现行用例。旧 Delta 1、3、4 断言历史已退役页面状态，实测 15 个存量失败，与树移植记录一致。原始输出保留。
- 首轮旧脚本覆盖了四份本机历史汇总。已从同版运行目录恢复 Delta 10 交互和 Delta 12 滚动两份汇总。Delta 12 上传的两份旧正式 JSON 未找到同批可核验副本。旧正式 TAP 和图片仍可见，本轮生成的四份汇总另存于 `runs/s0-initial-external-results/`。
- S5 首轮抓到滚动规则重复、只读清单词缺失、手动页懒加载就绪时序，以及徽标夹具的 SSE 断线竞争。最终保留原断言所保护的行为，补回只读标识，等待手动页就绪，明确控制状态夹具。小屏目视发现旋钮盘需滚动才能看到，调整了右列小屏布局并加入实测断言。中间原始失败日志保留。
- 固件、串口发送层、维护本机配置、`knob-test.html`、`touch-knob.js` 与点动控制器差异为零。未推送、部署或连接真实设备，本机 Mock、摄像头替身和串口替身结果仅用于软件验收。

---

# 旋钮会话免逐笔确认、Z 削边与计数交付

2026-11-30。工作树 `D:\大创\wt-knob-fix`，分支 `feat/knob-fix-confirm-clip`。实现提交 `04e0a54db0aea00156fe3b4aea592a3970abd2a8`。

## 基线回读

施工单原基线 `df5f4eb1321a36874d2a6b1c95fb0ffb2bd5d972`。按用户确认更新为 `feat/knob-session-arm` 当时实际尖端 `5acb928ee9df3fb68514ce71a092495bbeb25e86`。该提交只核验既有交付证据，差异为根 `DELIVERY.md`、`project_state.yaml`、两份进度日志与 `EXPERIMENTS.md`，生产和测试源码均一致。新工作树在任何源码改动前回读该 SHA，且用下表数字确认基线。

## 生产与测试文件

- 生产 6 个。桥与控制器为 `MicroCleaningVision/demo/{web_bridge,manual_jog,jog_panel,motion_mode}.py`。组件与测试页为 `MicroCleaningVision/webui/{touch-knob,knob-test}.js`。
- 测试 4 个。新增 `MicroCleaningVision/test/test_web_bridge_knob_fix.py`，既有 `MicroCleaningVision/test/test_web_bridge.py` 只更新成功日志的毫米断言。前端用例更新在 `MicroCleaningVision/webui/qa/{test-touch-knob,test-touch-knob-bridge}.mjs`。老点动控制台测试源码逐字节一致。

## 执行口径

- 独立旋钮页发送的点动带 `args.source="knob"`。执行端同时核对活跃 session 和旋钮来源，才使用会话授权。每笔仍经过自身的行程、固件上限和链路门。开串口前的审计与桥日志区分会话授权和人工逐笔确认。
- 一次性武装、未武装、未标记的老点动和主界面沿用原确认或拒绝路径。源标记无法进入处理或微调路径。归零仍用原确认。执行前已过期的会话返回或记录 `JOG_NOT_ARMED`，不会开串口。
- Z 削边范围只覆盖独立旋钮的标记请求。老控制台既有 Z_RANGE 和行程行为继续保留。已知计数位置在界内，输入、串口配置和原请求单笔上限通过后，才允许将目标按 [0,20000] 钳位。大于固件单笔上限的原请求仍整条拒绝。

| Z 旋钮结果 | 判定 | 运动与会话 |
| --- | --- | --- |
| 完整执行 | 目标在计数行程内 | 发送原步数，成功回执后记账，会话保留 |
| 削边执行 | 目标越界且边界仍有余量 | 仅发送当前位置到边界的差值，并记请求及实际步数，会话保留 |
| 到边未动 | 钳位后的目标等于当前位置 | 0 步，无串口打开和运动账本增量，会话保留且不刷新 15 秒空闲时间 |

- 旋钮页按请求标识匹配桥回执。逐笔显示轴向、入笔格数、档位、步数和毫米。Z 每毫米 1000 步，XY 每毫米 320 步。超封顶格数按发笔批次累计，账本已知到边时吞掉的同向格数另记，反向照常。已进入队列的输入按落定时可用的计数位置复核。位置区仅用施工单要求的一句说明界定人工零点和计数行程。
- XY 的会话授权保留逐笔请求绑定、一次性令牌、发送门和原安全评估。授权审计写 `authorization: knob_session`，不把会话放行登记成逐笔人工确认。已持有确认的旧路径与同连接 STOP 保留原链路。

## 基线与完工

| 项目 | 5acb928 基线 | 完工 | 新增失败 |
| --- | --- | --- | --- |
| Python 全量 | 855 通过，390 子测试通过，98.68 秒 | 872 通过，390 子测试通过，89.93 秒 | 0 |
| JS 旋钮组件 | 14/14 | 18/18 | 0 |
| JS 旋钮桥端浏览器 | 10/10 | 12/12 | 0 |
| JS 旧点动控制台 | 5/5 | 5/5 | 0 |

JUnit 逐项比对确认原 855 个测试全部保留，新增 17 个旋钮测试。最终四组失败、错误和跳过均为 0。

从 `MicroCleaningVision/` 执行。两轮均使用独立 `--basetemp`，Python 与使用同一串口替身的浏览器组串行。浏览器脚本默认的临时 Playwright 路径在本机不存在，首次仅在模块加载阶段退出。使用脚本支持的 `MCV_PLAYWRIGHT_PATH` 指向本机预装的 Playwright 后补跑，源码保持原样。基线和完工的原始记录保存在本机忽略目录 `MicroCleaningVision/output/qa/knob-fix-20261130/`。

~~~powershell
$e = 'output/qa/knob-fix-20261130'
$run = 'baseline' # 完工取 final
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:MCV_PLAYWRIGHT_PATH = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
python -m pytest test/ -q --tb=short --basetemp (Join-Path $e "$run-temp") --junitxml (Join-Path $e "$run-python.xml")
node --test webui/qa/test-touch-knob.mjs
node --test webui/qa/test-touch-knob-bridge.mjs
node --test webui/qa/test-real-jog-console.mjs
~~~

| 验收项 | 直接证据 |
| --- | --- |
| 活跃旋钮会话免确认，并保留一次性、未武装、老入口和超时通路 | `python -m pytest test/test_web_bridge_knob_fix.py -q`，17 通过。两轴覆盖提交后领取前过期，以及审计落盘后、开链前过期。 |
| Z 削边 1000 → 50、到边 0、原上限及其他拒绝仍生效 | 同一 Python 专项 17 通过。替身验证 Z 请求下行 1000 实发 50，零步不打开串口、不改运动账本、不中断有效会话也不延时。 |
| 组件吞格、反向、合并丢格与记录区 | `node --test webui/qa/test-touch-knob.mjs` 18/18，`node --test webui/qa/test-touch-knob-bridge.mjs` 12/12。 |
| 每笔统一记录、毫米、桥审计和人工零点说明 | Python 专项 17 通过，旋钮桥浏览器 12/12，老控制台 5/5。 |

测试先行原始结果为 `red-python.log`（15 失败、2 通过）和 `red-touch-knob.log`（4 失败、14 通过）。最终对照的本机证据哈希如下。

| 文件 | SHA-256 |
| --- | --- |
| `baseline-python.xml` | `dc1960237da6c628c3ce0a9193f0e70831a34c7fc0e51420d3158b9edb36025f` |
| `final-python.xml` | `17f813d4944436b622713304f539129c5ae821ddba3b6542bb25c2489a8c3869` |
| `final-touch-knob.log` | `710e7a5b922dd13096fdb3b541f4cdd5a35e81de05f0a05bf9265a4547b21573` |
| `final-knob-bridge.log` | `7e288c111db0d980abc503937cc9639732e54c408a17a3c10fa0d9a733727cf6` |
| `final-jog-console.log` | `0ffbeabd623b0a5b6ec21504921ded8bf0091efe49b3944763da56be923401af` |

## 未尽事项

软件验证使用 Mock 和串口替身。Muse 负责验收与部署，部署后由 ark 复测真实手感、计数行程与 STOP。提交保留在本地分支。

---

# 旋钮持续武装会话与合并封顶修复

2026-11-28。工作树为 `D:\大创\wt-knob-session`，分支为 `feat/knob-session-arm`，基线为 `0033c6e0b3c78dcceabb26f406b562ed69dfc71f`。实现提交为 `47add78bdfa40f8763e7d394d7f3f6670ea68466`，本文件随交付记录提交。

## 生产与测试文件

- `MicroCleaningVision/demo/manual_jog.py`、`demo/jog_panel.py`、`demo/web_bridge.py`。在当前活动控制器上保存武装模式和计时。Web `arm` 缺省或 `{}` 仍只授权一笔，精确 `{"mode":"session"}` 才进入会话。其他参数返回 `INVALID_ARGS`。XY/Z 逐笔沿用原人工确认。
- `MicroCleaningVision/webui/touch-knob.js`、`webui/knob-test.js`。旋钮页提供「武装（持续）」和「一次性武装」，显示桥返回的 `arm_mode` 与空闲秒数。删除自动补武装。待发显示和发送共享同一封顶公式。
- `MicroCleaningVision/test/test_web_bridge_arm_session.py`。注入时钟、使用 Mock F103，覆盖两轴连续点动、一次性武装、超时、失败和异常解除、未知位置、流程隔离、状态字段和停机。超时测试无需等待 15 秒。
- `MicroCleaningVision/webui/qa/test-touch-knob.mjs`、`webui/qa/test-touch-knob-bridge.mjs`。覆盖上限、恢复、状态窗口、连续武装、恢复中途换会话及重叠请求。
- 工作树根 `DELIVERY.md`、六份项目记忆、`MicroCleaningVision/project_state.yaml` 和两份进度日志同步本分支的软件结果。

## 会话与拒绝码

- 会话最后一次 arm 或 jog 启动后空闲 15 秒解除。state 和意图入口惰性检查，发送确认与运动继续走既有 worker。state 中 `arm_idle_remaining_s` 向下取整，非 session 为 `null`。超时后的 XY/Z 请求都返回 `JOG_NOT_ARMED`。一次性 XY 未武装仍走旧 worker 返回通路。
- 显式 disarm、STOP、reset、未知位置、失败及已有流程解除会终止会话并记录原因。忙时 disarm/reset 立即解除会话，既有 `BUSY` 仍表示本次流程命令被拒绝，不撤回已启动的点动。STOP 继续走原有同连接路径。
- XY 单笔固件上限拒绝码为 `JOG_STEPS_OVER_FIRMWARE_CAP`。下游单段关卡上限码是 `LEG_STEPS_OVER_CAP`。人工处理 D10 合成移动在参数入口用 `INVALID_MOVE` 拒绝超过 20000 步的轴。现行 XY 没有独立软行程拒绝码，`leaves_soft_limits` 只用于规划描述。Z 继续使用 `Z_RANGE`、`JOG_STEPS_OVER_FIRMWARE_CAP`。双限位和 `Z_HOME_NOT_ENABLED` 沿用原契约。

## 旋钮合并与恢复

每笔步数取「档位 × 格数」「档位 × 4」和轴绝对上限三者最小值。Z 上限 10000，XY 上限 6400。V1 测试 6.1.2 的 X 轴 320 档 5 格由 320 改为 1280。6.1.4 的快转升档 1600 档 3 格由 1600 改为 4800。浏览器原先验证自动补 arm 的流程改为连续会话直接刷新队列，另保留一次性武装覆盖。

页面收到发送失败时保留桥的错误码和消息，恢复原方向与格数。同方向叠加，反方向的待发优先。失败后暂停，避免网络结果不明时自行重发。保留 `declinedInFlight`，由 stop/reset/disarm、拒绝确认及桥会话更换阻止迟到失败恢复旧笔。桥会话更换清掉旧队列与暂停，重叠请求全部结束前保持 busy。

## 验证

默认在 `MicroCleaningVision/` 执行，浏览器测试中的 Real 路径使用串口替身。有效基线在源码改动前完成，输出与 JUnit 在本工作树忽略目录 `MicroCleaningVision/output/qa/knob-session-verified-20261128/`。

| 验证 | 未改源码基线 | 完工 | 新增失败 |
| --- | --- | --- | --- |
| Python 全量 | 831 通过，368 子测试通过 | 855 通过，390 子测试通过 | 0 |
| 旋钮组件 | 7 通过 | 14 通过 | 0 |
| 旋钮页与桥浏览器 | 2 通过 | 10 通过 | 0 |
| 老点动控制台浏览器（相关回归） | 5 通过 | 5 通过 | 0 |

实际命令使用同一套发现规则和隔离临时目录。基线与完工分别取 `baseline` 和 `final`：

~~~powershell
$e = 'output/qa/knob-session-verified-20261128'
$run = 'baseline'
New-Item -ItemType Directory -Force -Path $e | Out-Null
python -m pytest test/ -q --tb=short --basetemp (Join-Path $e "$run-temp") --junitxml (Join-Path $e "$run-python.xml")
node webui/qa/test-touch-knob.mjs
node webui/qa/test-touch-knob-bridge.mjs
node --test webui/qa/test-real-jog-console.mjs
~~~

同一未改树的另一轮全量曾报 `ZLimitsReserveMockTests.test_both_false_omits_z_limits_rejects_home_z_and_keeps_jog_chain_unchanged` 在归零后 arm 返回 `POSITION_UNKNOWN`（830 通过、1 失败）。该项在改码前单跑通过，也在本单独立基线通过。另两轮预跑分别遇到默认临时目录清理拒绝访问，以及 `--basetemp` 父目录缺失加串口替身资源竞争。原始异常日志保留，新增失败以独立全绿基线逐项对照。

测试先行记录见同一忽略目录的 `red-python.log`、`red-takeover-python.log`、`red-js-bridge-session.log`、`red-js-bridge-overlap.log`。最终 JUnit 对照保留了基线的 831 个测试，新增的 24 项均属会话测试。旋钮浏览器首轮为 9 通过、1 失败，原因是新增断言把旧 XY 的后台拒绝当成 HTTP 同步拒绝。保留第二格 XY 不发请求的断言，用 Z 请求验证同步错误码，完整复跑全部 10 项通过。首轮结果保存在 `final-js-bridge-initial.log`。

## 未尽事项

后续验收与部署由 Muse 负责。微型电脑上的真实旋钮手感、方向、连续调焦、超时与急停需要现场复验。固件、串口协议、transmit 武装门、限位逻辑、现行主页面及本机配置在本单范围外。本分支仅本地提交。

## 2026-11-29 续接验收

本次进入工作树时 HEAD 已为 `df5f4eb1321a36874d2a6b1c95fb0ffb2bd5d972`，包含实现 `47add78` 和上述交付记录。保留这两笔提交及原有 11 份未跟踪测试日志；没有回退、rebase 或重新改写实现。基线沿用并核验此前未改源码的原始日志，本次复跑不能冒称在 `0033c6e` 上重新运行的基线。

| 本次复跑（源码 df5f4eb） | 结果 | 对照基线的新增失败 |
| --- | --- | --- |
| `python -m pytest test/ -x -q --tb=short --basetemp output/qa/knob-session-audit-20261129/python-temp --junitxml output/qa/knob-session-audit-20261129/python.xml` | 855 通过、390 子测试通过；197.47 秒 | 0 |
| `node webui/qa/test-touch-knob.mjs` | 14 通过，0 失败 | 0 |
| `node webui/qa/test-touch-knob-bridge.mjs` | 10 通过，0 失败；67.00 秒 | 0 |

Python 与桥页本轮输出分别在 `MicroCleaningVision/output/qa/knob-session-audit-20261129/python.log`、`js-bridge.log`；组件测试本轮直接输出到终端，既有完工原始日志仍为上一证据目录的 `final-js-unit.log`。这些忽略目录中的原始文件只在本机，未推送。再次按 `classname::name` 对照 JUnit：831 个基线测试全部保留，缺失 0，新增 24；本轮失败、错误、跳过均为 0。未重复运行旧控制台的 5 项相关回归，上表之前的 5→5 属于 11-28 的实测结果。

证据路径补充：旧控制台基线日志实际在工作树根 `DELIVERY-knob-session.baseline-js-console.log`（5 通过），并非上一节的忽略目录。下表 SHA256 为本次直接读取文件所得；历史 `review-python.log/xml`、`review-timeout-routing.log` 是早期诊断，未被当作本次验收结果，也未删除。

| 原始文件 | SHA256 |
| --- | --- |
| `knob-session-verified-20261128/baseline-python.xml` | `36175f0dadcb48515f81a8ca65e7353819377a5e524c4a0cab2608ce04793fff` |
| `knob-session-verified-20261128/final-python.xml` | `c473e68b297ef4b9b679c0b3d6fa378da1d6402c4818debe7ad88b616643e95b` |
| `knob-session-audit-20261129/python.xml` | `f590ce29329188680fd52b41a7d8538c58f352b1cad9a2d09fb6a354a952782d` |
| 根目录 `DELIVERY-knob-session.baseline-js-console.log` | `79210ba76e63506f5d85d8e6213282e53c93f0a688fce9b9623fecdd3efbf1e6` |

前三项相对于 `MicroCleaningVision/output/qa/`。生产与测试源码本次无需补修，仅补本验收节、项目实验索引、机器快照和两份进度日志。相对 `0033c6e` 核对：固件、整个串口目录（含 `stage2_link.py`）、`pages.js` / `app.js` / `motion.js`、`tools/kiosk/kiosk.local.json` 均零差异；本次未操作其他工作树、推送或部署。

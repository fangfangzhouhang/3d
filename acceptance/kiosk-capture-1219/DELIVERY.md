# 触屏六步与选片交接 · 2026-12-19

[进入触屏](微觅智造-六步触屏.html)　[原版与新版逐屏对照](原版与新版对照.html)　[看三张选片与工作台原件](选片与入库对照.html)　[操作与原代码接入计划](接入计划与体验说明.md)　[核对清单](SHA256SUMS.txt)

## 本次交付到哪里

分支 `integration/kiosk-focus-layout-20261215`，交付目录 `acceptance/kiosk-capture-1219/`。源应用固定在 `5952fa76a82c6f4b57af5668f66851782b508e64`。[来源清单](baseline.json)记录所取 17 个 Git 对象及其哈希。原项目代码、桥、固件、设备和工作台分支均未修改。未部署，未合并 main。历史讨论和原文位于 [context](../../context/KIOSK-20261219/README.md)，[本轮约定](../../context/KIOSK-CAPTURE-1219.md)与证据分开保存。

**浏览器离线原型 + 本机隔离接收演练。** 页面使用合成画面、模拟坐标，点击发送会下载冻结的 `SIM-ONLY-*.zip`。本机脚本把包递交到临时目录，读取工作台分支已经提交的代码并真实执行 `Store.ingest`。点击「读取进度或回执」选择该目录下的文件。没有后台自动上传、服务器、摄像头、实际共享库、实机点动或喷射。注射泵采购中，复检没有实际显影结果。不要将此 HTML 覆盖到微型电脑的产品界面。

## 最短体验路线

1. 打开触屏。在「开始」后人工归零、流程武装。按默认 100 步点一次 Z+。用 X/Y 确认取景，再拖动照明滑杆。双击预览或点全屏。退出后再自动对焦。这里的步数只对应合成演练。
2. 从画面点「数据采集」新建组，填入示例，开组后选「显影前」。回到画面连续调光、拍摄。点采集组进入选片，取消第 2 张，移除第 4 张，核对选中的 3 张。可重拍、选用原片或新片、放大对比、撤销移除、改类别、角色和备注。
3. 发送后保留页面。Windows 下将独立原型导出的 ZIP 拖到 [run_demo.cmd](run_demo.cmd)，或使用下方命令。控制台输出两端对照、进度和回执文件路径。回到触屏选择回执。双击脚本且不提供 ZIP 会另造一组固定的五选三样例，不能用这组回执确认刚才浏览器的组。
4. 继续第一步自动对焦、固定 Z 扫描、人工标点、人工微调、模拟复检、报告。可先从封面「重点体验」单试能力说明、保护区与范围预演、复检对照。

## 这次实际交接了什么

[浏览器交接证据](paired_evidence.json)记录一轮样例。组号 `grp-20261219-unassigned-179767334998960041694`，提交号 `ba750840c72147718b20f9ba91a4eeca`，收到时间 `2026-12-19T09:42:37.313+00:00`。重跑会产生新标识和时间，重试同一个包则保持原提交。

- 5 张合成图仅选 1、3、5，照明为 53%、58%、66%。2 未勾选，4 已移除。交付组只含登记文件、3 个 PNG 和 3 份同名 JSON。核对浏览器冻结清单、工作台 catalog、raw 字节和回执均一致。再次接收新增 0 张。三张均为 pending，尚未人工审核，未获训练许可。
- 接收端固定读取 `exp/llm-preannotate@055bd599a0c6953447c6c9efd2717fd24ca53b8e` 的 `MicroCleaningVision/experiments/llm_preannotate/store.py`，SHA-256 为 `3fdb5bee035e757368d89ca334f088549f56f4f0cc74c0a6e91bbe38b3a58775`。使用旧版 `439e432113b3382b2ece72a2199230484da122e6` 单独做兼容验证，成功导入仍只能显示等待。
- 浏览器只产生标有 `source=mock`、`simulation_only=true` 的演练文件。为在本机测试相机协议，隔离脚本按工作台验收夹具的做法生成 `source=camera` 的配套记录，同时保留 `original_source=mock`、`fixture_notice` 和演练标记。未重编码图像。禁止把这些演练目录放到实际共享目录，也不得当作相机实拍、人工真值或训练数据。
- 报告 ZIP、单张 PNG、扫描分块、对焦栈、组图交接各自独立。线上现版仍有其原来的归档行为。真正接入前须先让待选片与普通拍照脱离现机自动归档范围，随后才能由明确选中动作发布。

| 操作者看到的状态 | 证据和边界 |
|---|---|
| 本机已保存 | 浏览器本地 IndexedDB 写入。预览调整不改原件，移除可恢复。仅内存暂存时不得依赖重启恢复 |
| 等待同步 | 明确发送后冻结一次选择并导出演练包，尚未核对送达。重试复用原提交号和原始字节 |
| 已送达共享目录，等工作台确认 | 脚本先组装临时目录再发布到隔离根的 `dataset_inbox/<group_id>/{uncured 或 cured_standard}/`，导入 `delivery-<submission_id>.json` 只能证明发布 |
| 工作台已接收 | 实际收件器输出 `dataset_receipts/<submission_id>.json`。核对 schema、组号、提交号、状态、UTC、数量及无重复的文件名与哈希，顺序可变。显示本组缩略图和时间，人工审核另计 |
| 需处理 | 明确拒收、错误记录、缺项或内容不符。无回执持续等待。文件一致性校验不能鉴别文件签发人，现场仍需受控共享目录及写权限隔离 |

## 复跑

直接打开原型、对照页只需浏览器。脚本需本机 Git、Python 3.12、Pillow、NumPy、OpenCV 及含上述提交的本地仓库。浏览器自动化使用 Node、Playwright 和 Chrome。仓内执行时可从本目录向上定位 Git 工作树。独立解压时给 `--review` 指定本地仓库，或设置 `MCV_REVIEW_REPO`。若本地缺接收端对象，可在仓库先执行 `git fetch origin exp/llm-preannotate`。这不会合入工作台分支。

```powershell
# 在本交付目录执行。仓内可使用同一仓库里的三个历史提交。
$repo = (git rev-parse --show-toplevel)
python -B -X utf8 .\pack.py --check
python -B -X utf8 .\run_demo.py --review $repo
# 要读自己刚选的组，用下一行替换上一行。路径应为本机独立演练包。
# python -B -X utf8 .\run_demo.py 'C:\本机演练\SIM-ONLY-实际提交号.zip' --review $repo
```

手动分阶段核对时，用下面的命令演练传输中断。第一条仅发布，工作台尚未运行。可在触屏读取送达记录，关闭和重开触屏后切回原组，再运行第二条。同一组原件不可覆盖。默认演练留在本机临时目录，仅供复核。

```powershell
$trial = Join-Path ([System.IO.Path]::GetTempPath()) ("mcv-trial-" + [guid]::NewGuid().ToString("N"))
$packet = Read-Host "粘贴本机 SIM-ONLY 演练包完整路径"
python -B -X utf8 .\touch_exchange.py --root $trial --packet $packet --publish-only
python -B -X utf8 .\run_demo.py $packet --root $trial --review $repo
```

`touch_exchange.py --root 目录 --check 提交号` 可只读核对。接收退出 0，无效为 1，等待为 2，拒收为 3。仅发布成功退出 0 时依然需要读回执。显式 `--legacy` 才加载旧收件器。演练只验证本地文件交接和接收端代码，未测试真实网络、云盘同步、跨机重启或签发人身份。

定向复跑会刷新输出，请在交付包副本中执行。先把 `$repo` 设为实际本地 Git 根目录。浏览器测试的工作目录为本交付目录。复跑后如需新的清单及 ZIP，再运行 `python -B .\pack.py`。本记录内的组号和时间只对应本次留存证据。

```powershell
$env:MCV_REVIEW_REPO = $repo
python -B .\build.py $repo
node .\test.cjs
node .\test_capture.cjs
node .\test_selection.cjs $repo
python -B .\gallery.py $repo
node .\check_gallery.cjs
python -B -X utf8 .\verify_inbox.py --kiosk $repo --review $repo
python -B -X utf8 .\test_exchange.py
```

## 证据索引和复核范围

| 主张 | 文件与验证范围 |
|---|---|
| 原有六步和三项优先体验可操作 | [11 组浏览器检查](checks.json)和[七组原版对照](原版与新版对照.html)。800 × 480、1920 × 1080 走到无泵报告导出。1024 × 600 和 390 × 844 只抽查。展开步骤菜单超出顶栏自身，按钮仍在可视区 |
| 先粗调、再对焦，调光与全屏可操作 | [两种横屏定向检查](capture_checks.json)、[粗调](预览/01a-手动粗调-800.png)、[全屏](预览/01g-全屏-800.png)。单张模拟图下载为 900 × 600。没有实机操作和实位证据 |
| 选片前后与两端同组核对 | [4 组浏览器检查](selection_checks.json)、[发送前](预览/07d-发送前-800.png)、[未匹配](预览/07g-回执不符-800.png)、[接收后](预览/07h-工作台已接收-800.png)、[原片与入库逐张核对](选片与入库对照.html)。800 × 480 浏览器重载恢复、选片重试字节相同，无页面网络请求 |
| 整组发布、重复、拒收和缺件 | [13 组传输检查](exchange_checks.json)包含真实版本出具的拒收与接收、回执遗失重建、假回执反例和退出码。另有[旧协议 5 项](inbox_checks.json) |
| 独立审美与反例复核 | 审美复核指出全屏状态与缩略图裁切，修订后复看确认锁定提示、一屏看全 5 张、已接收与待审可区分。另一次独立代码核查发现重复字段与命令退出码问题，新增浏览器冲突字段测试和等待、拒收测试。未进行现场真人验收或独立整包复现 |

## 验收尚欠

请由采集人和标注人在现场各自核对同一组、同一图和签收时间。另需核对微型电脑的滑动延迟和掉电恢复、真实相机保存分辨率、共享目录权限和原有自动归档旁路。运动需现场核实供电、零位、软硬限位、机械行程与真实反馈。未接泵时继续禁止供液，未测工艺效果不作结论。

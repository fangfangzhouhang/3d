# Delta 12：报告页上传确认与真实回执提醒

日期：2026-11-14。仓库 `D:\大创\repo-3d`，基线 `8c1c1e09f883fba4aed7699760655c838ea0076c`。开工核对已检出的 `feat/web-kiosk-ui-delta12` 与该 HEAD 一致、工作树干净；沿用已有分支，交付为一个本地提交。

## 状态机与成功判据

持久状态仍由 Delta 11 的包总账负责：`local → queued → uploaded`。本次只增加报告上传区的交互。确认框、正在发 POST、连接重试、成功面板是界面状态，不新增包状态。

| 输入 / 状态 | 界面与后续动作 |
| --- | --- |
| 初次读取 status，尚无有效响应 | “上传到云”不可点；不猜目标位置或包信息 |
| GET status = local，三个新增字段有效 | 按钮可点，状态“未上传” |
| 点“上传到云” | 原生模态确认框显示目标位置、ZIP 大小、files 条目数；此时不发 POST |
| 点“取消” | 关确认框，回 local；request-upload 请求数不变 |
| 点“确定上传” | 关框，立即禁用按钮并显示“上传中…” / “正在上传到游戏本…”；只发一次 POST |
| POST 成功 | 只说明排队请求得到响应；立即 GET status 核实，不能弹成功 |
| GET status = queued，未满 90 秒 | 约 2 秒再次 GET status |
| queued 达到 90 秒仍未 uploaded | 显示“仍在等待游戏本接收”，改为约 5 秒轮询，继续等 |
| GET 网络错误、桥暂不可达、响应字段无效或 run_id 不匹配 | 显示“连接中断，正在重试”；保持此前可信状态并继续轮询，不报成功或失败 |
| 等待期间 GET status = uploaded，且 remote_path 是非空字符串 | 弹“上传成功”，用 textContent 原样显示 remote_path；停止常规轮询 |
| 点“完成” | 关成功面板，终态按钮禁用“已上传到云” |
| 重新进入或刷新时初次读到 uploaded | 直接恢复终态，不重复弹成功面板 |

90 秒按桥的 `queued_at` 计算，重入不会重置已有排队时间；缺少可解析时间时使用本页开始等待的时间。计时器到点直接更新文案与轮询间隔，不依赖下一个请求碰巧完成。单次网络请求设置 8 秒上限，超时也进入连接重试；uploaded 终态在重挂后的状态读取失败时同样会重试，恢复后再次停止。

成功必须来自 **status GET 的 uploaded 与其 remote_path**。即使 POST 返回 uploaded，也不能单凭 POST 弹成功。已确认上传的提醒意图单独保留：SSE 重绘中止客户端 POST 等待，并不保证服务端取消；重挂后即使先读到 local、随后直接读到 uploaded，也仍显示真实回执。该意图本身绝不构成成功证据，明确拒绝、切换 run 或已经提醒后才清除。

HTTP 明确拒绝 request-upload 时，在上传区显示桥的原始错误信息，再读取状态；不乐观改写包状态。网络不确定时继续用 GET 查询，不自动重复 POST。

## 目的地与桥新增字段

只扩充 `GET /api/dataset/status?run_id=...` 的响应，原字段保留。其余 request-upload、packages、package 下载、ack 四接口，以及 Token / Host / Origin 校验和原错误码保持原实现。

| 字段 | 类型 | 来源与口径 |
| --- | --- | --- |
| zip_bytes | 整数 | `len(store._zip(status))`，复用包存储现有规范 ZIP 构建与哈希核验；不写新 ZIP 或改总账 |
| file_count | 整数 | `len(manifest["files"])`，是 files 条目数，包含缺失图像的 null 槽；不是实际 ZIP 文件条目数 |
| dest_label | 字符串 | 每次请求读 `MCV_DATASET_DEST_LABEL`；未设置时为 `D:\ShareCache\孙佳俊\数据集\触摸屏`；显式空串与首尾空格均保留 |

确认框目标一行按 `dest_label + "\\" + run_id` 展示；大小采用 1024 进制的人类可读 B / KB / MB。界面不从默认值自行拼猜路径。`dest_label` 是目的地展示配置；成功面板使用 ACK 存入并经 status 传回的 `remote_path`，两者可能不同。

## 防滑、模态与生命周期

“确定上传”“取消”“完成”三个按钮列入 `datasetSlipAuditSelectors`，共用移动超过 12px 或 pointercancel 后抑制点击的规则，键盘激活仍可用。弹层按钮最小高度沿用触摸 token，实际 64px；弹层内容允许原生纵向滚动。背景点击、滑动、Escape 都不关闭弹层，只有对应显式按钮关闭。

原生 dialog 使用 showModal 阻止背景操作。Shell 对同 run 重绘保留上传组件，并更新当前 Token；重新挂入 DOM 时检查 `:modal`，避免 dialog 仍为 open 但已退出浏览器模态层。断开或换 run 时中止请求、清除定时器，并通过代次检查阻止旧响应回填。

## 验收结果

以下均为软件与本机文件链验证。Mock 图像与清洗率仍是原合成场景，不是实物清洗证据；未接相机、串口、电机或泵，未部署或跨机验证。

| 验收项 | 最终结果 |
| --- | --- |
| 新增桥 HTTP 测试 | 4 项通过，3.176 秒；覆盖类型、来源、默认值、环境覆盖含空串、GET 不写总账、旧接口及 Token / 参数错误码 |
| Delta 11 包 / 拉取兼容测试 | 20 项通过，15.258 秒；含实际 loopback HTTP 与原 dataset_pull.py CLI、落盘核验、ACK、幂等及丢 ACK 恢复 |
| Dataset 界面测试 | 2 项通过，57.365 秒；真实桥 / pull 34.566 秒，受控时钟与网络边界 22.576 秒 |
| 防滑审计 | 1 项通过，44 个视图 / 尺寸检查、186 个候选元素、0 违规，68.526 秒；包含三个新按钮和两个面板 |
| 像素检查 | 20 组全部零差异：18 个既有页面 / 模式（含空报告）及完整报告 local 态顶端 / 底端；RGB 容差 0，区域外差异 0，52 次固定读回稳定性检查全部通过 |
| verify-invariants | 通过；868 份既有文件的 checkout 字节一致，桥变更严格等于 status 分支增补，固定 Mock 常量与动作函数保持一致 |
| 全量 unittest discover | 886 项 / 535.094 秒：884 通过、1 FAIL、1 ERROR、0 skip；新增失败 0，五个基线失败条目本轮通过，生产源码前后哈希一致；不是全量通过 |

UI 用例验证取消零请求、确定仅一次 POST、queued 重入、真实落盘 ACK 后路径提醒、刷新恢复终态；受控用例精确检查 1999ms 不发请求 / 再 1ms 发请求、2000ms 轮询与 90 秒后 4999ms 不发 / 再 1ms 发请求、断连恢复、错误 run_id、POST 不得报告成功、换 run 中止旧轮询、uploaded 读取失败后重试且不重复提醒，以及延迟 POST 被重挂中止后先 local 再 uploaded 的竞态。

同 run Token 轮换、断连、时间和延迟 POST 使用明确标记的浏览器测试桩；不把这些写成真实桥重启或游戏本验收。SSE 前后同时检查 dialog 的 `:modal` 与背景“日志”按钮不生效，不能仅凭“仍然可见”认定模态保留。最终 UI / 防滑均核对生产源码前后 SHA256 一致，浏览器 pageErrors 为 0。

字节校验使用 `git cat-file --filters` 按当前 checkout 的属性与换行配置取得基线字节，再直接比较工作区字节；全部点动、安全链、固件、tools/kiosk、run_package.py、dataset_pull.py 和 interface-delta10.md 均在强制字节一致集合内。另有 35 份历史 webui/docs 证据在干净工作区就保留 LF、与 autocrlf 输出不同：它们单独记录为 checkout 换行差异，校验内容一致且 Git diff 为空，不将其冒称字节一致，也没有重写这些历史文件。

像素比较从固定提交加载前端原字节，与当前前端使用同一 Mock 桥、固定时间、1920×1080 / DPR1。每次固定丢弃前两次读回，第三次测量、第四次独立稳定性核对；status 就绪及报告滚动后使用固定 1100ms 静置，不采用重试直到相等、重采样或放宽 RGB 容差。两个报告位置的 scrollTop / clientHeight / scrollHeight 分别为 `0 / 1024 / 2592` 和 `1568 / 1024 / 2592`，两版均一致；底部上传组件 bbox 均为 `[10,974.59,1900,95]`。允许区域只取两版上传组件的实际矩形并集，未扩大到报告其他元素。新确认框与成功面板没有旧版同态，以 UI 测试和正式截图单列验收。

最终像素证据在 `D:/大创/delta12-evidence/pixels-delta12-2026-11-14T15-26-55-446Z/`，汇总为 `pixel-comparison-delta12.json`。首次报告底部读回不稳定的尝试保留在前一轮外部目录，未计为通过或提交。

提交前清理像素 / 回归两份 QA 脚本的末尾多余空行；字节对照确认只影响末尾换行，Python AST 与 Node 语法检查通过。原 QA 元数据中的脚本哈希对应运行时版本，生产源码哈希不受影响；格式化前后哈希留在外部 `post-verification-formatting-delta12.json`，没有以此扩大重复测试。

### 全量基线逐条对照

固定基线为 886 项，6 FAIL + 1 ERROR、0 skip。新增 4 项 HTTP 测试位于 `webui/qa/` 单独执行，Delta 11 的 20 项包 / 拉取测试仍单列，不混入历史 886 的计数。历史测试 ID 清单须逐项、按顺序与已提交 Delta 11 清单一致。

| 类型 | 固定基线测试 | 本次 |
| --- | --- | --- |
| ERROR | test_connect_only_page_disabled (test_jog_panel.JogPageTkTests) | 仍 ERROR |
| FAIL | test_explicit_legacy_options_and_three_view_layout_at_minimum_size (test_coverage_panel.CoveragePanelTests) | 本轮通过 |
| FAIL | test_mock_page_arms_and_jogs_to_320 (test_jog_panel.JogPageTkTests) | 仍 FAIL |
| FAIL | test_own_tk_key_events_repeat_stop_and_close (test_stepper_jog.TkTests) | 本轮通过 |
| FAIL | test_real_tk_archive_success_failure_and_controls_remain_visible (test_archive_lifecycle.ArchiveLifecycleTests), fail=False | 本轮通过 |
| FAIL | test_real_tk_archive_success_failure_and_controls_remain_visible (test_archive_lifecycle.ArchiveLifecycleTests), fail=True | 本轮通过 |
| FAIL | test_real_tk_user_must_confirm_and_footer_stays_visible (test_data_retention.RetentionTests) | 本轮通过 |

全部 886 个测试 ID 与已提交 Delta 11 清单按顺序相同，未删、改、跳过旧测试。原始 unittest 返回码为 1；验收比较判断的是“新增失败 0”，并非把原始退出码包装成全量通过。上述五个旧条目本轮通过的原因未单独诊断，相关源码和测试均未修改，不能将其归因于 Delta 12。完整日志在 `D:/大创/delta12-evidence/full-delta12-20261114-231155-954663/`。

### 复跑命令与证据位置

工作目录为 `MicroCleaningVision`，Python 沿用 Delta 11 的 `D:/大创/wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe`，没有安装或升级依赖。浏览器沿用已有 Edge 与临时目录的 Playwright；需要时可用 MCV_QA_PYTHON / MCV_QA_BROWSER / MCV_PLAYWRIGHT_PATH 显式覆盖。

```powershell
$python = 'D:/大创/wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe'
$env:PYTHONUTF8 = '1'
& $python -B -m unittest discover -s webui/qa -p test_dataset_status_delta12.py -v
& $python -B -m unittest discover -s webui/docs -p 'test_dataset*delta11.py' -v
node --test webui/qa/test-dataset-upload-delta12.mjs
node --test webui/qa/test-touch-scroll-delta12.mjs
node webui/qa/verify-pixels-delta12.mjs
& $python -B webui/qa/verify-invariants-delta12.py
& $python -B webui/qa/verify-regression-delta12.py
```

回归脚本在项目目录实际调用 `python -B -m unittest discover -s test -p test*.py -v`，将输出与固定基线逐条对照；完整套件仍有基线失败，不能称为全量通过。

原始日志、结构化结果、数据包、对比图与尝试记录仅在本机 `D:/大创/delta12-evidence/`。正式 UI 日志是 `dataset-ui-final.*.log` / `touch-ui-final.*.log`，结构化结果为 `dataset-upload-real-delta12.json`、`dataset-upload-controlled-delta12.json`、`touch-scroll-audit-delta12.json`；旧轮次在 attempt 目录中，源码变化导致的 sourceIntegrity=false 记录不作正式验收。上述文件不提交。

## 四张正式截图

全部 1920×1080 / DPR1，共 642,922 字节。来自同一次实际 Mock 运行 `20261114T151238923682Z-000001`；成功面板路径来自原 dataset_pull.py 的本机实际落盘 ACK。确认 / 成功图已目视核对，长路径可换行且无截断。

| 状态 | 截图 | 字节数 | SHA256 |
| --- | --- | ---: | --- |
| local | [未上传](report-upload-local-1920x1080-delta12.png) | 164727 | d6ca109eb74e8bc977f50d7d6bf984afba4ebbb4ecc6a1bf113f4ddc1f7f2ab9 |
| 确认框 | [上传确认](report-upload-confirm-1920x1080-delta12.png) | 169984 | ba1a6d80fe02f2a38ae04885eaf012a546853e025b491d9357ac8bb728865cec |
| 上传中 | [等待真实回执](report-upload-uploading-1920x1080-delta12.png) | 166516 | 81c3b934b4b0c315d200183a83de7ccebaf0210dbf1cf33d5cc2c1a349ac8700 |
| 成功面板 | [上传成功与实际路径](report-upload-success-1920x1080-delta12.png) | 141695 | ae1899dabd67ff89b9c065c6ce4b7969f40cc2eee4c0168a554cbfc3686d4b0d |

## 范围与交付纪律

生产改动仅 `demo/web_bridge.py` 的 status 分支、`webui/dataset-upload.js`、上传弹层专用 CSS、Shell 中只针对报告上传组件的保留逻辑。未改 Delta 10 五动作语义、拉取脚本、manifest、固定 Mock 数字或硬件链。

已完整阅读项目 AGENTS、六份项目记忆并检查进度日志与 project_state.yaml。它们记录较早分支和硬件状态；本单白名单不包含共享记忆或 project_state.yaml，故未扩围修改，本次能力与证据集中于此文档。未合并、推送、部署或写入其他分支。

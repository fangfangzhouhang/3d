# 一期本地验收记录

日期：2026-11-04。分支feat/web-kiosk-ui，基线43afea6b。所有执行证据均为Mock，最终等待Muse真屏验收与ark定版。
## 测试

| 集合 | 测试数 | failures | errors | skipped |
|---|---:|---:|---:|---:|
| 未补入依赖的指定main基线 | 762 | 5 | 10 | 19 |
| 最终完整工作树 | 857 | 5 | 10 | 21 |

新增test_web_bridge.py的23项、test_web_kiosk_launcher.py的8项全部通过。原样引入的点动测试另新增64项，其中2项因Tk环境跳过。失败集合没有扩大，不能据此称全部测试绿灯。

运行方式见../README.md；原始日志为baseline-tests.log / full-tests.log / bridge-tests.log / launcher-tests.log。test-comparison.json含Git blob校验与机器可读失败对照。
### 原样保留的失败集合

- ERROR: test_explicit_startup_enable_only_connects_never_moves (test_stepper_jog.TkTests.test_explicit_startup_enable_only_connects_never_moves)
- ERROR: test_focus_loss_stops_and_retains_held_key (test_stepper_jog.TkTests.test_focus_loss_stops_and_retains_held_key)
- ERROR: test_modified_shortcuts_do_not_reach_motion_controller (test_stepper_jog.TkTests.test_modified_shortcuts_do_not_reach_motion_controller)
- ERROR: test_own_tk_key_events_repeat_stop_and_close (test_stepper_jog.TkTests.test_own_tk_key_events_repeat_stop_and_close)
- ERROR: test_popup_only_accepts_events_for_its_stable_task (test_data_retention.RetentionTests.test_popup_only_accepts_events_for_its_stable_task)
- ERROR: test_real_tk_archive_success_failure_and_controls_remain_visible (test_archive_lifecycle.ArchiveLifecycleTests.test_real_tk_archive_success_failure_and_controls_remain_visible) (fail=False)
- ERROR: test_real_tk_archive_success_failure_and_controls_remain_visible (test_archive_lifecycle.ArchiveLifecycleTests.test_real_tk_archive_success_failure_and_controls_remain_visible) (fail=True)
- ERROR: test_real_tk_confirm_runs_actual_archive_and_receives_verified_event (test_data_retention.RetentionTests.test_real_tk_confirm_runs_actual_archive_and_receives_verified_event)
- ERROR: test_real_tk_user_must_confirm_and_footer_stays_visible (test_data_retention.RetentionTests.test_real_tk_user_must_confirm_and_footer_stays_visible)
- ERROR: test_real_window_requires_explicit_enable_and_never_claims_hardware_acceptance (test_stepper_jog.TkTests.test_real_window_requires_explicit_enable_and_never_claims_hardware_acceptance)
- FAIL: test_archive_failure_ui_has_local_preservation_without_changing_quality (test_workbench_archive.ArchivePageTests.test_archive_failure_ui_has_local_preservation_without_changing_quality)
- FAIL: test_close_waits_for_archive_without_blocking_tk (test_workbench_archive.ArchivePageTests.test_close_waits_for_archive_without_blocking_tk)
- FAIL: test_infinite_archive_real_tk_close_and_application_exit_are_bounded (test_archive_lifecycle.ArchiveLifecycleTests.test_infinite_archive_real_tk_close_and_application_exit_are_bounded)
- FAIL: test_old_archive_report_and_results_events_cannot_replace_current_page (test_workbench_archive.ArchivePageTests.test_old_archive_report_and_results_events_cannot_replace_current_page)
- FAIL: test_shared_status_and_hash_state_display_without_claiming_cleaning_success (test_workbench_archive.ArchivePageTests.test_shared_status_and_hash_state_display_without_claiming_cleaning_success)

主要环境证据为Tk初始化invalid command name tcl_findLibrary；原有归档UI测试及子进程测试也在相同基线上失败。本任务没有修改Tk测试或调整基线失败判定。

## 协议与生命周期证据

23项桥测试覆盖：Mock双轴派发、一次性武装、拒绝/超时/迟到确认、STOP取消、停止与worker启动竞态、超限拒绝、位置未知门、重启失效、审核子集残留、清洗中停止不归档、请求去重、Host/Origin/token、路径逃逸、SSE重连、Real/仅连接拒绝、PIN限速和session绑定。

8项launcher模拟测试覆盖：桥/浏览器崩溃、维护退出标志先于收尾、禁止复活、仅重启UI、旧session丢弃、明确重启电脑命令才调用shutdown（该调用用mock拦截）、专属浏览器profile。

额外真实Python子进程检查见watchdog-smoke.json：桥被杀后0.813秒恢复，保守加2秒轮询为2.813秒；session变化、位置未知、未武装、维护退出后不复活。该检查浏览器用替身，没有启动Edge或重启电脑。

复现额外检查，在项目目录执行：

~~~powershell
$env:PYTHONPATH=(Get-Location).Path
python -B webui/docs/verify_mock_lifecycle.py
~~~

## 六张指定视口截图

采用本机Codex Chromium视口模拟，devicePixelRatio=1、UI缩放100%，文件像素尺寸逐张核验。工作页为审核3个合成目标；点动页为已执行32/32步后的未武装状态。两页都验证了导航与停止可达。

| CSS视口 / 图像像素 | 工作页 | 点动页 | 画面区占整屏 |
|---|---|---|---:|
| 1920×1080 | [work-1920x1080.jpg](work-1920x1080.jpg) | [jog-1920x1080.jpg](jog-1920x1080.jpg) | 54.36% |
| 1024×600 | [work-1024x600.jpg](work-1024x600.jpg) | [jog-1024x600.jpg](jog-1024x600.jpg) | 50.52% |
| 1080×1920 | [work-1080x1920.jpg](work-1080x1920.jpg) | [jog-1080x1920.jpg](jog-1080x1920.jpg) | 54.96% |

viewport-metrics.json记录实测：三个视口两页均无横向滚动，已布局按钮无宽/高低于44px者；点动方向键小屏高64px，主行动和主要停止64px。侧栏和审核区允许内部纵向滚动。小屏只露出当前可用工作动作，顶部全局停止始终可用。

复现截图：启动桥，浏览器设备模拟分别设为上述视口，浏览器缩放100%，维护菜单UI缩放100%。首页点击进入工作页 → 打开摄像头 → 抓图并识别；截图work。去点动页 → 人工归零并确认 → 武装 → 0.1mm → 右上 → 确认，截图jog；重复设置视口。使用页面截图功能保存完整视口，不要截浏览器外框；读回图片尺寸确认。

额外证据：home-1920x1080.jpg、jog-confirm.jpg、work-target-detail.jpg、work-report.jpg、work-confirm-safety.jpg。同尺寸原型对照与视觉修复记录在../design-qa.md。

## 文件职责清单

- demo/web_bridge.py：本地传输与状态适配。
- webui/index.html、app.js：入口、外壳、SSE、意图、弹层与维护交互。
- webui/pages.js：注册表、首页/工作/点动/占位/组件展示。
- webui/components.js、tokens.css、styles.css：16类组件、衬线体及主题、响应式布局。
- webui/assets/home.webp：用户提供的原图；assets/icons/：14个本地Tabler图标、许可证与固定提交清单。
- tools/kiosk/launcher.py、kiosk.json、install_kiosk_task.ps1：看门狗、本机配置、手动部署工具。
- test/test_web_bridge.py、test/test_web_kiosk_launcher.py：新自动化测试。
- ../README.md：完整协议、扩页、组件、换屏、维护与证据边界；当前docs目录：截图/测试与验收证据。
- 从a5f6d0d原样补入的7个依赖及其Git blob见test-comparison.json；没有更改其内容。

## 未做项与交接

未push、未提PR、未部署工控机、未注册计划任务、未修改任务栏/休眠设置、未执行系统重启。未改其他工作树、motion_gate、contracts或固件。

待Muse：在真实Win10工控机验收Edge启动与崩溃5秒内恢复、维护退出/重启界面、PIN配置、登录自启、触屏尺寸/校准、离线字体回退。待ark：定版衬线体与布局。真机G0、标定、运动及清洗效果另行验收；工作页合成流转不替代CleaningLoop实机接线。


## Delta 1 · 2026-11-05 · 免真屏自证

基线：`feat/web-kiosk-ui@66e7a13`。本节追加记录本轮七项修改；前文是一期历史证据，不代表本轮测试结果。本轮保持深色方案、字体栈与 `tokens.css` 原值，未改点动控制器、意图层、确认桥、motion_gate、contracts 或固件。只在本地提交，不 push、不提 PR、不部署、不接真实设备。

### 七项改动与验收对应

| 项 | 实现与涉及文件 | 测试 / 证据 |
|---|---|---|
| 1 最近操作不露哈希 | `demo/web_bridge.py` 在原日志字段之外添加 `operator_message`，描述方向、步数及完成/未完成；`webui/components.js` 显示操作文案及 HH:mm:ss。`webui/app.js` 仅日志抽屉启用可展开详情，内部 ID 和原始回执在详情中。 | 两个新增桥测试验证完成与取消日志；组件测试验证普通记录无 ID、详情包含 ID、内容转义；六张主图中的点动三图及 `log-details-delta1.jpg`。 |
| 2 一次性武装按钮 | `webui/components.js` 新增 `mcv-arm`；`webui/pages.js` 点动与 Gallery 同步使用「武装一次」。已武装时盘顶部整条着色提示下一次有效；沿用原控制器的一次尝试消费规则。 | 组件测试验证按钮无 switch/disarm；桥测试验证点动/取消后未武装；浏览器实际操作验证完成后横幅消失，Gallery 示例不派发意图。见 `jog-armed-1920x1080-delta1.jpg`、`gallery-arm-delta1.jpg`。 |
| 3 禁用盘与顶部原因 | `webui/styles.css` 将禁用背景按 sRGB 50% 混黑，降低文字对比；`components.js` 将原因置于盘上方，使用正文令牌（实测 14px）。没有反复微调主题参数。 | 组件测试验证位置及禁用按钮；计算相对亮度降低 **66.16%**（超过40%），文字对比由13.77:1降至 **7.09:1**；三视口几何断言通过。 |
| 4 工作页首排 X/Y | `webui/pages.js` 将指标放在品牌卡之后、X/Y 作为首排；`styles.css` 小横屏指标保留双列。 | 三视口工作页均在 rail.scrollTop=0 时完整显示 X/Y。卡片 top–bottom：1920横屏276.39–435.58px，小横屏360.39–495.58px，竖屏1367.59–1526.77px。三张工作页截图直接可见。 |
| 5 停止与日志隔离 | `webui/app.js` 独立 emergency-group；`styles.css` 加间距与2px分隔线，保留停止 z-index=310。 | 实测净间隔小横屏43.59px，其余50px；确认遮罩 z-index=200，停止 opacity=1，命中测试通过。浏览器实际点击停止取消待确认动作并恢复未武装/位置未知。见 `jog-confirm-stop-delta1.jpg`。 |
| 6 竖屏状态不消失 | `webui/components.js` 共享四路状态渲染；`pages.js` 品牌卡内保留相机、COM、XY、泵四路，`styles.css` 竖屏显示为2×2。工作、点动、占位与 Gallery 页面同步。 | 组件测试验证四路标签；竖屏工作/点动几何与截图验证品牌卡内四路均可见，另实查占位页。所有读数仍明确为模拟/无数据。 |
| 7 本机维护 PIN | `tools/kiosk/config.py` 共享标准库加载器；`kiosk.json` 仅 null 模板；`.gitignore` 忽略 `tools/kiosk/*.local.json`。launcher 与桥优先读取同目录 `kiosk.local.json`，只接受本机文件的 PIN；更新安装提示、README、桥测试及生命周期脚本。 | 新增6项配置测试覆盖本地优先、拒绝模板凭据、异常/缺失配置、前导零、启动警告/普通 Mock 可用及状态无泄露；原8项 launcher 测试全过；运行时随机测试 PIN。 |

### 测试结论与一期差异

- 专项 Python：**39/39通过**（25桥、8launcher、6配置），见 [tests-delta1.log](tests-delta1.log)。新增 Python 测试共8项。
- Node 组件：**5/5通过**，见 [components-tests-delta1.log](components-tests-delta1.log)；三个前端脚本语法检查通过，安装 PowerShell 脚本解析错误为0。
- 六视口记录与截图文件尺寸断言通过：`python -B webui/docs/verify-layout-delta1.py`。这是归档几何/像素证据的检查器，不能替代修改代码后重新采集浏览器测量。
- 全量当前：**865项，2 failures / 1 error / 0 skipped，211.092秒**，见 [full-tests-delta1.log](full-tests-delta1.log)。全量并非全绿。
- 同环境重新执行未修改源码的一期基线66e7a13：**857项，2 failures / 1 error / 0 skipped，404.290秒**，见 [baseline-same-env-delta1.log](baseline-same-env-delta1.log)。两次失败集合完全相同，新增失败为0，机器可读对照在 [test-comparison-delta1.json](test-comparison-delta1.json)。

两次共同失败：

1. `test_connect_only_page_disabled`（`test_jog_panel.JogPageTkTests`）：ERROR，缺失 jog 页导致 KeyError。
2. `test_mock_page_arms_and_jogs_to_320`（同类）：FAIL，缺失 jog 页。这两项 Tk jog 分支债未修改。
3. `test_explicit_legacy_options_and_three_view_layout_at_minimum_size`（`test_coverage_panel.CoveragePanelTests`）：FAIL，Tk 映射/布局等待超时，在同环境一期基线也复现。

一期历史日志为5 failures / 10 errors / 21 skipped，其中曾出现 `tcl_findLibrary` 初始化错误。本次 Tk 能运行，因此部分测试的执行与归类发生漂移；采用同环境重跑基线比较，不把历史分类变化当作新增功能回归，也不把它解释成修好了 Tk。

基线采用 `git archive 66e7a13 MicroCleaningVision` 提取至独立临时目录。第一次仅解包的运行因没有 `.git`，额外触发仓库边界测试 `test_repository_destination_rejected`；原始记录保留在 [baseline-archive-only-delta1.log](baseline-archive-only-delta1.log)，不纳入最终比较。归档的两个基线日志只清理行尾空格，保留测试内容与结果。随后只在该临时目录初始化空 Git 仓库、恢复仓库边界识别，未改源码，重新完整执行得到上述最终857项结果。

标准库 Mock 生命周期子进程复验见 [watchdog-smoke-delta1.json](watchdog-smoke-delta1.json)：检测到桥退出后1.368秒恢复，保守加2秒轮询为3.368秒；session更新、位置未知、未武装、维护退出不复活均通过。浏览器为替身，不能据此声称真实 Edge 工控部署的5秒恢复验收通过。`--real` 仍启动即拒绝，监听仍限127.0.0.1。

### 六张指定截图与可复核测量

截图由本机 Chromium 视口模拟产生，DPR=1、UI缩放100%；逐张读回文件像素，均与指定视口一致，未重采样。工作页为审核三个合成目标；点动页为成功执行 +X 320步后的已知位置、未武装状态。

| 视口 / 文件像素 | 工作页（X/Y首排） | 点动页（按钮与无哈希记录） |
|---|---|---|
| 1920×1080 | [work-1920x1080-delta1.jpg](work-1920x1080-delta1.jpg) | [jog-1920x1080-delta1.jpg](jog-1920x1080-delta1.jpg) |
| 1024×600 | [work-1024x600-delta1.jpg](work-1024x600-delta1.jpg) | [jog-1024x600-delta1.jpg](jog-1024x600-delta1.jpg) |
| 1080×1920 | [work-1080x1920-delta1.jpg](work-1080x1920-delta1.jpg) | [jog-1080x1920-delta1.jpg](jog-1080x1920-delta1.jpg) |

[viewport-metrics-delta1.json](viewport-metrics-delta1.json)记录六组布局测量：页面无整体溢出，所有已布局按钮至少44px，点动主要按钮至少64px；工作图像占整屏比例保持54.36% / 50.52% / 54.96%。点动几何记录是在相同最终代码和“位置已知、未武装”逻辑状态下补采的，因此时间及脉冲数可与原截图不同；不得将二者解释为同一瞬间的状态快照。

小横屏原先完全隐藏最近操作，本轮为满足第1项截图验收而保留最新一条，并将安全区按钮排成一行；全量记录在日志抽屉。没有额外扩充功能范围。源图与实现的视觉对照、修复记录见 [design-qa.md](../design-qa.md)。

补充证据：[已武装横幅](jog-armed-1920x1080-delta1.jpg)、[确认框之上的停止](jog-confirm-stop-delta1.jpg)、[日志详情](log-details-delta1.jpg)、[Gallery武装按钮](gallery-arm-delta1.jpg)。

### PIN 降级与部署交接

读取顺序为跟踪的基础配置→同目录本机配置覆盖；基础配置里的 PIN 即使被填入也被忽略。真实部署时由维护者在部署机本地生成4–12位ASCII数字字符串，存入未跟踪的 `tools/kiosk/kiosk.local.json`，重启 launcher/桥生效。本轮没有创建或提交部署凭据，也没有部署。

如果本机文件缺失、损坏或 PIN 无效：桥启动日志与 launcher 日志明确警告；普通 Mock、停止与看门狗继续工作，维护解锁统一以403 `PIN_NOT_CONFIGURED` 拒绝。不会静默启用默认 PIN，也不会无凭据开放维护操作；相应维护菜单不可用，须先本地配置再重启。自动测试和维护预览只使用运行时临时随机 PIN，结束后清理，不写入日志、截图说明或仓库夹具。

本轮清除当前版本中的默认值；没有改写旧 Git 提交历史。旧版本中的凭据不再被新加载器接受。配置文件目前是本机明文秘密，需沿用部署机账户/文件访问控制；本轮没有引入额外秘密管理服务。

### Muse / ark 交接边界

Codex：完成七项实现、Mock自证、同环境基线对照和本地提交；保护路径的差异为空，字体/主题令牌校验值在测试对照JSON中。Muse：按七行对应关系复核截图、动作与证据后亲验 Delta 1。ark：以后在真屏裁决字体回退/衬线去留、顶光可读性与触控手感。本轮不裁决150%缩放，不接Real或真实CleaningLoop，不动浅色融合轨，不补两项Tk jog债。

项目共享状态/记忆文件未扩围修改，本轮决策集中记录于此。所有“通过”均指上述软件、Mock及模拟视口证据，不是实体运动、清洗效果或目标机验收。

## Delta 2：结果报告页（2026-11-09，游戏本）

本节记录报告页的当前实现与本机验收，替代旧文档中“report 为占位页”的描述；上方一期和 Delta 1 数字保留为历史。本次工作目录为 `D:\大创\wt-web-kiosk\MicroCleaningVision`，分支 `feat/web-kiosk-ui`。实际本地种子是 `d9c2cb8d0393bf752fffbaf7071bee3eebbd7255`，任务说明中的 `e357ee3` 不在此仓。种子提交说明标注来源为 `80c478a` 的内容快照，归档 SHA256 为 `6b5e0f17fd476cab4499c16127c364b23429e96ca378e8910b633625dee75581`；本次没有 fetch、push、部署或创建 PR。

### 实现与数据边界

生产代码只改 `webui/pages.js` 与 `webui/styles.css` 的报告页局部类。`report` 注册仍使用 `file-report` 图标、`internal=false`、`navOrder=2`，组件由 `mcv-empty` 换成 `mcv-report`。

| 内容 | 实际行为与依据 |
|---|---|
| 无报告 | 显示“本轮还没有结果”，按钮可导航到工作页；不挂载指标、图像、目标表或报告日志，不放样例数据。浏览器实际点击验证了返回工作页。 |
| 主结论 | 原样显示 `state.report.conclusion`；仅按 `residual > 0` 启用现有 `--mid` 警告色，不增加颜色令牌。 |
| 证据口径 | 固定显示“Mock 合成场景 · 非物理去除率 · 物理效果未验证”；没有计算去除率或宣称实物清洁成功。 |
| 完成信息 | `report.time` 转为本机时间；同时保留 `<time datetime>` 的 ISO 时间及原始 epoch 以便复核，显示已有协议版本。此次本机时区为 `Asia/Shanghai`。 |
| 三联计数 | 复用 `mcv-metric`，分别直接读取 `before / processed / residual`，保留 0；不由 `targets.length` 重算。 |
| 复检图 | 只读取 `state.frame`，图注为“复检画面 · Mock 合成图 · 非实物效果”；无 frame 时省略整块。图片等比完整显示。 |
| 目标表 | 读取既有 id、百分比坐标、approved、cleaned；坐标沿用现有目标详情卡的一位小数格式，已处理复用审核行的 `✓`。空 targets 时省略表，报告计数仍显示原值。 |
| 日志 | 读取 `state.logs` 最近 8 条，倒序展示时间和操作者消息（无则用 message）；强制 `details:false`，事件 ID 不进入报告主视图。 |

`demo/`、全部 Python、既有 Python 测试、`microcleaning/`（含 motion_gate/contracts）、`firmware/`、JogController、配置/PIN、`components.js`、`app.js` 和 `tokens.css` 相对种子均无改动。字体栈和令牌值未改，`tokens.css` SHA256 仍为 `9c7f7238205e66b5016ddb934ee89b8b5ace7a52d27d2f9b9af4fa391378e03d`。依本轮白名单，公共项目记忆、project_state 与其他进度文档没有扩围修改。

### 真跑 Mock 生命周期与归档对照

使用新增的 QA 脚本 [verify-report-delta2.mjs](verify-report-delta2.mjs) 驱动现有 `demo.web_bridge --mock`，没有改桥、替换 report 或注入 state。旧 `verify_mock_lifecycle.py` 是看门狗/重启工具；本轮复用了其真实桥进程、HTTP 意图和状态轮询方式，增加报告流程检查。相机打开、识别、清洗和确认通过页面按钮完成，全批准通过既有 `target.review` 意图逐个提交。观测到 `live → capturing → detecting → review → planning → cleaning → rechecking → done`。

| 本轮运行 | 识别 / 已处理 / 残留 | 原始归档副本（与输出目录文件字节一致） | 页面结论 |
|---|---|---|---|
| 全部目标批准后完成清洗与复检 | 3 / 3 / 0 | [report_781084391fd9710e.json](report_781084391fd9710e.json) | Mock 复检无目标 |
| 补充验证：保留一个未批准目标再跑一轮 | 3 / 2 / 1 | [report_4d04e0cc77817370.json](report_4d04e0cc77817370.json) | Mock 复检仍有目标（警告色） |

完整原始输出目录、归档 SHA256、两次状态过程、渲染读数与断言结果见 [report-lifecycle-delta2.json](report-lifecycle-delta2.json)。本机原始输出在忽略目录 `output/web_kiosk_delta2/`（准确子目录以 JSON 为准），供本机复查；上表两份 JSON 随本次交付共享。

逐字段对照覆盖 report 全部 **9 个字段**：`protocol / mode / evidence / before / processed / residual / physical_effect_verified / conclusion / time`。指标既核对组件原值也核对页面文字；结论、协议、完成时间读回 DOM，模式/证据/物理验证值读回报告元素属性。两轮均一致，声明文本完整，浏览器 `pageerror` 为 0。目标表逐行与实际 targets 对照，日志正文与实际最近 8 条对照，没有事件详情。

全批准归档 SHA256：`436794ca6db2787c05f724fcaa064b527786f48895f5ec3b099007afb6c6e2f6`；有残留归档 SHA256：`8911bb03e08b952e73fac36d6e58f2dea332c57b6ee9b273e7028ad20359313e`。

两份归档保留 Python 在 Windows 上写出的原始 CRLF 字节，Git blob 也逐字节核对相同；没有为统一行尾而改变归档哈希。提交前空白检查对这类原始归档允许 CRLF（命令级 `cr-at-eol`，未改仓库配置），其余新增日志按下述 UTF-8/LF 口径整理。

### 四视口截图与可达性

浏览器为本机 Chrome `156.0.8078.80` 的 headless 视口模拟，DPR=1、页面缩放100%，不是工控屏实拍。1280×720 验证的是 1920×1080 在150%系统缩放下对应的有效 CSS 视口，不代表已经完成实际 Windows/Edge 150% 真屏验收。

| 视口 / 状态 | 截图 | 对应归档（截图旁注） |
|---|---|---|
| 1920×1080，有报告 | [report-1920x1080-delta2.png](report-1920x1080-delta2.png) | `report_781084391fd9710e.json`，3 / 3 / 0 |
| 1024×600，有报告 | [report-1024x600-delta2.png](report-1024x600-delta2.png) | `report_781084391fd9710e.json`，3 / 3 / 0 |
| 1080×1920，有报告 | [report-1080x1920-delta2.png](report-1080x1920-delta2.png) | `report_781084391fd9710e.json`，3 / 3 / 0 |
| 1280×720，有报告 | [report-1280x720-delta2.png](report-1280x720-delta2.png) | `report_781084391fd9710e.json`，3 / 3 / 0 |
| 1280×720，无报告 | [report-empty-1280x720-delta2.png](report-empty-1280x720-delta2.png) | 无归档，真实初始状态 |
| 1280×720，目标/日志补充截图（页面下部） | [report-details-1280x720-delta2.png](report-details-1280x720-delta2.png) | `report_781084391fd9710e.json`，同一次完成状态 |
| 1280×720，有残留补充截图 | [report-warning-1280x720-delta2.png](report-warning-1280x720-delta2.png) | `report_4d04e0cc77817370.json`，3 / 2 / 1 |

[viewport-metrics-delta2.json](viewport-metrics-delta2.json) 保存实际 DOM 测量。四视口 document 宽度等于视口宽度，报告页 scrollWidth 等于 clientWidth，水平越界元素数均为0，图片均加载成功；页面末尾可滚动到，竖屏的最后日志位于底部导航之上。横屏采用正常纵向滚动展示完整报告，截图展示首屏，下部截图补充目标/日志；不是把超出首屏的内容隐藏或裁掉。所有截图均按指定像素直接保存，无重采样，复核脚本另读 PNG 头核对尺寸。**此后 1280×720 与原三视口一起作为报告页常规验收。**

### 测试、复现与已保留的问题

改前在干净种子源码上完成全量基线后才修改实现。环境在基线与交付间未更换：项目内 `.venv`，Python 3.12.4 / Tk 8.6 / NumPy 2.5.4 / OpenCV 4.14.0 / Pillow 12.3.0 / Matplotlib 3.11.2，Node v24.15.0。环境按仓库 `requirements.txt`、`requirements/perception-opencv.txt`、`requirements/control-serial.txt`、`requirements/coverage-analysis.txt` 安装；没有改依赖声明，`.venv` 不进 Git。完整包版本及逐项失败集合记录在 [test-comparison-delta2.json](test-comparison-delta2.json)。

原 Node 入口不变，5项旧断言保留，新增6项报告测试，最终 **11/11通过**：注册/导航、无报告、0残留、存在残留、指标独立于目标长度、缺图/空目标、文本转义、最近8条日志及强制隐藏ID。见 [components-tests-delta2.log](components-tests-delta2.log) 与 [test-components-delta1.mjs](test-components-delta1.mjs)。三个生产脚本与两个新增 QA 脚本的 Node 语法检查通过。

改前全量：**865项，6 failures / 2 errors / 0 skipped，347.012秒**，见 [baseline-gaming-delta2.log](baseline-gaming-delta2.log)。基线日志由 PowerShell 合并捕获，原长名称有换行；日志归档时统一UTF-8/LF并清理行尾空白，比较脚本只在失败标题内拼接续行，原测试结果未改写。基线包含两项 Tk jog 分支债，以及本机的 Tk 布局/键盘事件与桥 HTTP 失败，均未顺手修复。

交付首轮全量：**865项，7 failures / 1 error / 0 skipped，343.107秒**，原记录保留在 [full-tests-gaming-delta2-attempt1.log](full-tests-gaming-delta2-attempt1.log)。相对基线多出 `test_end_to_end_diagonal_confirmation_and_one_shot_arm`，得到未知位置而非 `(32,-32)`；同轮基线的 HTTP 错误未复现，因此不能只看失败总数。该 Python 路径与种子字节一致。随后不改代码/断言/超时参数，单独运行桥测试 **25/25通过，7.682秒**，见 [bridge-tests-delta2.log](bridge-tests-delta2.log)；首轮异常原因未确定，不宣称已修复。最终全量复跑记录及与基线的失败集差异见下方最终对照。

| 最终对照 | 测试数 | failures | errors | skipped | 秒 |
|---|---:|---:|---:|---:|---:|
| 未改种子，游戏本基线 | 865 | 6 | 2 | 0 | 347.012 |
| Delta 2，最终全量复跑 | 865 | 6 | 1 | 0 | 347.234 |
| 原 Node 组件入口 | 5 | 0 | 0 | 0 | — |
| Delta 2，同一 Node 入口 | 11 | 0 | 0 | 0 | — |

最终失败集合是基线的子集，**新增0项，未复现1项**（`test_write_requires_session_token_and_same_origin` 的基线 HTTP 错误，不能据此宣称修复）。仍保留的7个失败/错误条目为：两项 Tk jog 债；`test_coverage_panel` 的最小尺寸布局失败；`test_archive_lifecycle` 同一 Tk 归档测试的 `fail=False / fail=True` 两个子测试；`test_data_retention` 的确认/页脚可见性失败；`test_stepper_jog` 的 Tk 键盘事件失败。完整名称见 [test-comparison-delta2.json](test-comparison-delta2.json)，最终原日志为 [full-tests-gaming-delta2.log](full-tests-gaming-delta2.log)。所有全量日志均保留实际非绿结果；首轮额外失败及其复核也纳入机器可读记录。

复现命令（在项目目录执行；QA 使用既有 Chrome，可用环境变量覆盖解释器/浏览器路径）：

```powershell
$env:PYTHONUTF8='1'
.\.venv\Scripts\python.exe -B -m unittest discover -s test -p 'test*.py' -v
node --test webui/docs/test-components-delta1.mjs
npm install --prefix "$env:TEMP/mcv-delta2-tools" playwright
node webui/docs/verify-report-delta2.mjs
node webui/docs/compare-tests-delta2.mjs
```

生命周期脚本重新运行会新建一轮输出与新的 `report_*.json`；重新验收后须同步本节截图旁注的归档文件名。`compare-tests-delta2.mjs` 要求两份全量日志已经完整生成，检查失败集不新增、生产修改白名单、截图像素、共享归档哈希与报告字段断言。

本轮证据仅证明现有 Mock 数据在报告页正确呈现及指定 CSS 视口下可用；不证明物理去除率、实机运行或清洗效果。所有物理效果仍为 `physical_effect_verified=false`。
## Delta 3 A：人工微调并入工作页（2026-11-09，游戏本）

本轮实际工作目录为 `D:\大创\repo-3d`，分支 `feat/web-kiosk-ui`。开工核对到 `a3b8dd1` 快照导入与 `ea3e4f4` 子模块指针恢复提交，后者为本轮未修改基线。按执行头 v3，不要求本机提交 SHA 等于来源分支 `af0d7e5`。在干净文件树上先完成全量基线，随后才修改代码；未 fetch、push、部署或连接真实设备。只读视觉参考为 `D:\ArkData\清洗闭环-设计v2.html`，未纳入仓库。

### A 的行为与边界

- 工作页合并 X/Y 为「平台位置 · 脉冲账本」，人工微调作为工作页内模式。A 的公开导航为工作页 / 结果报告 / 展示首页，原独立点动组件与测试仍保留。报告注册顺序断言由 2 改为 1；B 插入全图审核后将恢复到 2。
- 对位显示主账本、累计 Δ 的步数/mm、微调与粗调档、人工参考点、武装一次和原八方向盘；当前目标双环按桥给出的视域与累计位移绘制。模式内无导航，非零偏移退出必到确认步骤，零偏移不能进入确认。
- 每次点动仍通过原 `JogIntent → ControllerJogSink → JogController`、一次性武装和原确认弹窗。微调用同一原控制器实现维护临时账本；主账本只在确认修正后发布。撤销逐条构造反向意图，每条都需重新武装与确认；拒绝确认保留待撤销量，绝不自动武装。
- 人工归零只重记当前参考点。正常非零微调不可用归零丢弃偏移；急停/位置失效后提供明确的人工重新归零入口，提交与继续运动保持禁用，恢复后的流程返回待机。
- 浏览器中曾复现 Windows `WinError 5`：状态轮询读取位置文件时，与原控制器原子替换该文件竞争。修复限于桥：工作线程运行期间使用已发布内存快照，操作前后在锁内刷新，STOP 立即发布未知位置。不修改 JogController 或位置模块。新增阻塞写入窗口测试验证 busy 快照不读文件及 STOP 不恢复已知状态。

### A 的实测记录

| 验证 | 结果 | 证据 |
|---|---|---|
| 未修改树全量基线 | 865 项，6 failures / 1 error / 0 skipped，254.880 秒 | [baseline-gaming-delta3.log](baseline-gaming-delta3.log) |
| A 桥专项最终复跑 | 35 / 35，通过；25 旧测试保留、10 项新增，11.407 秒 | [bridge-tests-delta3-a.log](bridge-tests-delta3-a.log) |
| Node 组件 | 22 / 22，通过；原 11 项全部保留 | [components-tests-delta3-a.log](components-tests-delta3-a.log) |
| 实际浏览器微调流程 | 主账本 320，ΔX +160 步 / +0.50 mm，确认后 480；混合 X/Y 移动拒绝撤销确认后保留 Δ，再逐条撤销返回 480 / 0；STOP 后重新归零通过；pageerror 0 | [adjust-lifecycle-delta3.json](adjust-lifecycle-delta3.json)、[browser-tests-delta3-a.log](browser-tests-delta3-a.log) |
| 四张截图 | Chrome headless，DPR 1，1920×1080 与 1280×720；方向盘与出口完整可见、无水平溢出、可见按钮高至少 44px | [adjust-viewport-metrics-delta3.json](adjust-viewport-metrics-delta3.json) |

截图：[对位 1920](adjust-align-1920x1080-delta3.png)、[对位 1280](adjust-align-1280x720-delta3.png)、[确认 1920](adjust-confirm-1920x1080-delta3.png)、[确认 1280](adjust-confirm-1280x720-delta3.png)。720 布局将账本与步长卡并排，其余视觉、原方向文案和安全横幅沿用设计与原组件。

失败尝试没有覆盖删除：[浏览器首次归档失败](browser-tests-delta3-a-attempt1.log)记录上述账本保存异常；[专项 attempt1](bridge-tests-delta3-a-attempt1.log)为 34 项中旧 HTTP 测试出现 WinError 10053，[专项 attempt2](bridge-tests-delta3-a-attempt2.log)为缓存修复后 35 项中同名 HTTP 异常。该 HTTP 测试在本次 865 项基线中通过，因此这些专项异常不能称作「本次基线已有失败」。最终专项未修改 HTTP/PIN/令牌或该旧测试即复跑通过；不据此宣称修复 Windows HTTP 异常。中间通过记录保存在 `bridge-tests-delta3-a-before-final-safety-check.log`（33 项）与 `bridge-tests-delta3-a-before-cache-fix.log`（34 项）。

基线失败条目为 Tk jog 缺页两项、coverage 最小布局一项、archive lifecycle 两个子测试、data retention 页脚一项、stepper jog 键盘事件一项。A 阶段的 [test-comparison-delta3.json](test-comparison-delta3.json)只记录基线和保护检查；完整 Delta 3 全量同集对照在 B 完成后执行，不能把 A 专项通过称为「全量全绿」。

保护检查使用 [compare-tests-delta3.mjs](compare-tests-delta3.mjs) 与开工前 [baseline-source-delta3.json](baseline-source-delta3.json)：相对固定基线核查改动白名单，逐一比对 393 个受保护条目，另核对字体声明、`tokens.css`、桥 HTTP/会话令牌/PIN 分支与前端发送/PIN 入口。A 检查结果为 `protectedPathsUnchanged=true`。获准改动仅在桥、桥测试及 `webui/`，共享项目记忆、运动门、contracts、固件、配置、JogController 本体均未修改。

上述证据全部来自 Mock、软件测试和模拟浏览器视口。`physical_effect_verified=false`、`evidence="synthetic_ui_scenario"`；没有真实平台运动、实物清洗、拼接精度验证、真屏触控/系统缩放人工验收或 G0 验收。

## Delta 3 B：全图审核、人工选靶与复检轮次（2026-11-09）

提交 A 为 `43f478b`，B 在同一 `feat/web-kiosk-ui` 分支继续。生产代码范围保持 `demo/web_bridge.py`、其测试及 `webui/`；原 HTTP 服务、令牌验证、维护 PIN、运动门、contracts、固件、JogController 本体和配置未扩围修改。所有运行都显式使用 `--mock`。本节是完整 Delta 3 的交付记录，A 节与此前失败尝试仍保留为过程证据。

### 已实现流程与真实回读

桥流程为 `idle → live（打开合成画面）→ scanning → review → cleaning → rechecking → recheck_decision`；操作员决定仅残留复洗或结束归档。第一次复检完成不会自动生成报告，再洗确认拒绝不会增加轮次或丢弃当前决策。复检阶段禁止更改纳入名单和补标，逐 ID 保留原 `gx/gy`；人工微调提交、撤销返回当前复检决策，既有轮次不变。

全图由桥生成带拼接缝的 SVG，固定图注为「MOCK 全图 · 拼接示意 · 非实物效果」，复检图注为「MOCK 复检全图 · 与清洗前同坐标对照 · 非实物效果」。范围 30×20 mm、255 帧、240 秒均为合成脚本元数据，界面明确写「脚本时长」「非实际耗时」，另存生成耗时；没有模拟成真实扫描采集或物理标定。

审核页显示来源、坐标、纳入状态与桥端计数。目标环只选择目标；清单切换纳入/排除；补标开关开启后点击空白面，以同一画面矩形映射全图坐标，发 `target.add` 写入桥状态，ID 顺延。新增「← 工作页」入口使审核后仍能通过工作页进入微调，不依赖手改 URL。公开导航最终为工作页 / 全图审核 / 结果报告 / 展示首页；报告 `navOrder=2`，独立 Jog 仍保留为内部注册，不在导航中。原 Delta 2 的 11 个组件用例保留，仅注册顺序断言随 A/B 调整。

| 脚本轮次 | 纳入 ID | 达标 ID | 残留 ID | 桥状态 / 页面 / 归档 |
|---|---|---|---|---|
| 1 | T1、T2、T3、T5、T6 | T1、T2、T5 | T3、T6 | 3 / 5，60%，逐项一致 |
| 2 | T3、T6 | T3、T6 | 无 | 2 / 2，100%，逐项一致 |

完整浏览器脚本为 [verify-loop-delta3.mjs](verify-loop-delta3.mjs)，证据为 [lifecycle-delta3.json](lifecycle-delta3.json)。它实际启动本机桥并点击审核、补标、清洗确认、复洗与结束；没有注入页面状态。还验证了重新扫描、拒绝清洗/再洗确认、目标环点击不误补标、复检决策中的微调提交及撤销、报告轮次区可滚动到达。逐 ID 判定文字与角标、复检百分比与分数、报告原 9 字段和新轮次记录均由真实状态/DOM/归档逐项对照，浏览器 `pageerror=0`。

最终归档：[report_a6aa723f92eb5b65-delta3.json](report_a6aa723f92eb5b65-delta3.json)，原文件 SHA256 为 `6f39cfbf63544f2ecd2cb0170eb9a599f3388793e86d3d2d6bff172e95b0bc5d`，输出目录记在生命周期 JSON。归档共 16 个字段，保留原有 9 字段，新增 `rounds / rounds_count / excluded_ids / targets / adjustments / rate_definition / panorama`。文件按原始字节复制，未重序列化；提交时对原始归档单独禁用自动行尾转换并核对 Git blob SHA256。较早 SVG 修复前的通过归档 `report_e1a84ec341ef85f4-delta3.json` 仅是过程产物，最终比较器使用前述最终归档。

最终旧版计数为 `before=6 / processed=5 / residual=1`：T4 审核排除且未处理，不能因第二轮 100% 而标为清除。`rounds[1].residual_ids=[]` 只描述第二轮的 T3/T6。报告原三态及警告行为保留，新轮次区明确说明两个统计范围；这不是物理去除率。

### 视觉核对与八张截图

沿用设计 v2 的卡片、色彩、四视图结构、灰底微调画面与 G0 横幅。设计中 T3 的百分比环位置与详情数值不一致，本实现以明确坐标 `(18.24,9.60) mm` 为准，映射为 `(60.8%,48%)`，不同时维护两套冲突位置。T6 按要求补在下方直槽，测试名义点为 `(17.4,11.9) mm`；最终真实浏览器点击经像素量化读回 `(17.396,11.8881) mm`，原点击坐标及矩形均存证，不伪称精确物理坐标。SVG 根显式 `preserveAspectRatio="none"`，消除 SVG 内部等比留边，确保底图、目标环与补标使用同一矩形。

八张均由最终 B 代码重新采集（因此覆盖 A 同名截图），Chrome **156.0.8078.80 headless**、DPR=1、页面缩放 100%，直接保存指定像素，没有重采样。1280×720 是有效 CSS 视口验收，不等于实际 Windows 150% 缩放或工控屏触控人工验收。

| 视图 | 1920×1080 | 1280×720 |
|---|---|---|
| 全图审核，T4 排除、T6 人工补标 | [截图](panorama-review-1920x1080-delta3.png) | [截图](panorama-review-1280x720-delta3.png) |
| 微调对位，账本 X=320、ΔX=+160 步 / +0.50 mm | [截图](adjust-align-1920x1080-delta3.png) | [截图](adjust-align-1280x720-delta3.png) |
| 微调确认，X 320→480 | [截图](adjust-confirm-1920x1080-delta3.png) | [截图](adjust-confirm-1280x720-delta3.png) |
| 第一轮复检决策，60%、仅残留 2 个 | [截图](recheck-decision-1920x1080-delta3.png) | [截图](recheck-decision-1280x720-delta3.png) |

[viewport-metrics-delta3.json](viewport-metrics-delta3.json)记录八张像素尺寸、SHA256、DOM 几何与对应生产源码哈希；页面无水平溢出，可见按钮至少 44px，完整微调方向盘和审核底栏可见，复检的再洗/结束/微调三出口无需滚动。根线程已逐张目视检查。微调独立场景的确认、逐条撤销、拒绝反向确认、非零退出、零偏移禁用下一步与 STOP 人工参考恢复再次通过，见 [adjust-lifecycle-delta3.json](adjust-lifecycle-delta3.json) 与 [browser-tests-delta3-b-adjust.log](browser-tests-delta3-b-adjust.log)。两轮浏览器日志见 [browser-tests-delta3-b-loop.log](browser-tests-delta3-b-loop.log)。

B 首次微调浏览器脚本仍假定扫描后停留工作页，因此在自动进入审核页后找不到微调入口而超时；原记录 [browser-tests-delta3-b-adjust-attempt1.log](browser-tests-delta3-b-adjust-attempt1.log)保留。补上审核返回工作页入口，并让 QA 通过真实按钮返回后重跑通过。`browser-tests-delta3-b-*-before-svg-fix.log`记录底图坐标修复前的业务流程通过，但不作为最终截图验收。最终源码哈希校验确保交付截图没有混用修复前生产代码。

### 复现命令与最终测试对照

环境沿用基线的 `D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe`（Python 3.12.4），没有新建或提交环境、没有更改依赖声明。Node 为 v24.15.0。以下从 `D:\大创\repo-3d\MicroCleaningVision` 执行：

```powershell
$env:PYTHONUTF8 = '1'
$env:MCV_QA_PYTHON = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
& $env:MCV_QA_PYTHON -B -m unittest discover -s test -p 'test*.py' -v
node --test webui/docs/test-components-delta1.mjs webui/docs/test-components-delta3.mjs
node webui/docs/verify-adjust-delta3.mjs
node webui/docs/verify-loop-delta3.mjs
node webui/docs/compare-tests-delta3.mjs
```

浏览器 QA 使用本机 Chrome 与仓外 `%TEMP%/mcv-delta2-tools/node_modules/playwright`；可用 `MCV_QA_BROWSER`、`MCV_PLAYWRIGHT_PATH`覆盖路径。比较器读取已保存的全量日志，浏览器脚本会启动新 Mock 会话并重写对应截图/证据，不能拿旧日志冒充新运行。

最终组件 **29/29 通过**，见 [components-tests-delta3-b.log](components-tests-delta3-b.log)，覆盖审核纳入/排除/补标坐标、微调 Δ 与两出口、复检率/残留名单、报告轮次区及全部旧报告三态。五个生产 JS 模块语法检查通过。桥新增共 17 项（A 10、B 7），包括完整两轮状态与归档深比较、提交/撤销及决策恢复；旧测试 ID 保留。B 最早 42 项专项中业务测试 37/37 通过，但旧 HTTP 413 拒绝分支出现 WinError 10053；原 [bridge-tests-delta3-b.log](bridge-tests-delta3-b.log)如实保存，未改 HTTP 源码或旧 HTTP 测试来规避。

| 同环境最终对照 | 测试数 | failures | errors | skipped | 秒 |
|---|---:|---:|---:|---:|---:|
| 改前完整基线 | 865 | 6 | 1 | 0 | 254.880 |
| Delta 3 完整交付树 | 882 | 6 | 1 | 0 | 260.316 |

最终全量日志为 [full-tests-gaming-delta3.log](full-tests-gaming-delta3.log)。[test-comparison-delta3.json](test-comparison-delta3.json)记录 `mode="final"`、`finalAcceptance="PASS"`、`addedFailures=[]`、`removedFailures=[]`、`missingTests=[]`：原 865 个测试 ID 全部保留，仅新增 17 个桥测试；逐个 FAIL/ERROR 标题及 subTest 标签完全相同。**新增失败 0，全量并非全绿。** 此处 PASS 表示本轮同集回归和证据完整性门禁通过，不表示旧 Tk 债消失或真实设备验收通过。

最终全量中 42 个桥测试全部通过，包括先前专项偶发异常的 HTTP 测试；没有在通过后继续重复专项，也没有隐去先前异常。最终仍存在的条目如下，与本次基线逐项一致：

1. ERROR `test_jog_panel.JogPageTkTests.test_connect_only_page_disabled`：旧 Tk 界面缺少 `jog` 页，KeyError。
2. FAIL `test_jog_panel.JogPageTkTests.test_mock_page_arms_and_jogs_to_320`：同一旧 Tk 缺页断言。
3. FAIL `test_coverage_panel.CoveragePanelTests.test_explicit_legacy_options_and_three_view_layout_at_minimum_size`：Tk 布局/等待超时。
4. FAIL `test_archive_lifecycle.ArchiveLifecycleTests.test_real_tk_archive_success_failure_and_controls_remain_visible (fail=False)`：控件映射/可见性断言。
5. FAIL 同一 archive lifecycle 用例 `(fail=True)`：控件映射/可见性断言。
6. FAIL `test_data_retention.RetentionTests.test_real_tk_user_must_confirm_and_footer_stays_visible`：页脚保存按钮可见性断言。
7. FAIL `test_stepper_jog.TkTests.test_own_tk_key_events_repeat_stop_and_close`：Tk 键盘事件状态等待超时。

`protectedPathsUnchanged=true` 的方法与结果：固定基线 `ea3e4f4ea3e455b61dc3810da09b3cd7c661dc07`，逐项将 481 条清单的路径/类型/Git object 与基线树绑定；比对 393 个受保护条目的当前文件 SHA256（子模块核对 HEAD 与 index 指针）；核对基线到交付树及未跟踪文件均落在获准白名单内；再独立比对允许修改文件内的 HTTP/令牌/PIN、前端发送/PIN交互及字体声明。`tokens.css` SHA256 保持 `9c7f7238205e66b5016ddb934ee89b8b5ace7a52d27d2f9b9af4fa391378e03d`。禁改路径差异为 0。

最终比较器同时核对固定八张 PNG 的像素尺寸和 SHA256、两份浏览器证据中八个生产文件的当前 SHA256、归档原字节 SHA256/JSON 深等、两轮 ID 分区及 60%/100% 计算。原始测试日志保留执行输出；源码空白检查排除 `*.log`，避免把原始 unittest 行尾空格当作源码问题而改写证据。

交付到本地两次提交即止。未 push、未部署、未操作真实硬件、未接真实运动或真实 CleaningLoop；未验收 G0、拼接/识别性能、物理清洗效果、真屏可读性与触控体验。全部效果证据仍为 `synthetic_ui_scenario`，`physical_effect_verified=false`。

## Delta 4 · 2026-11-10 · 逐污渍面积口径与封面字体

本轮在游戏本 `D:\大创\repo-3d`、`feat/web-kiosk-ui`、`e70cb66a78741e279bb5f7394f64332c4065f840` 开始，开工工作树干净。先启动未修改代码的全量基线，再在修改桥与测试之前保存测试发现清单和源文件快照。解释器为 `D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe`，Python 3.12.4，Node v24.15.0；没有安装依赖或改变配置。

本节替代 Delta 3 的计数式清洗率及包含排除目标的报告顶栏口径。上述 Delta 3 的 60% / 100%、6 / 5 / 1 以及对应脚本和归档仅保留为历史快照；当前验证入口为带 `delta4` 的脚本。

### 数值定义与数据来源

桥端唯一 `PASS_RATE=90`，每个目标 `rate=(1-area_after/area_before)*100` 以百分数保存原始浮点；`rate_display` 是四舍五入显示整数。`passed` 比较原始率，不能用显示整数判定：新增边界测试确认 89.99% 显示 90%，仍未达标。每轮 `mean_rate` 是本轮纳入目标原始率的算术平均，`mean_rate_display` 是平均后取整；前端只读取桥/归档数值。计数、面积总和比例均不作为平均清洗率。

`targets[].area_before` 在扫描检出/人工补标时写入；`verdicts[]` 保存 round、rate、rate_display、area_before、area_after、passed，并保留旧 verdict 与原 gx/gy 供追溯。`rounds[]` 保存 round、included_ids、per_target、mean_rate、mean_rate_display、below_ids、pass_rate 及合成证据标志；旧 cleared/residual ID 与数量仅是附带字段。报告深拷贝同一结构，复洗以原清洗前面积为分母。

| 轮次 | 目标 | area_before | area_after | 原始百分比 | 显示 | 状态 |
|---|---|---:|---:|---:|---:|---|
| 1 | T1 | 120 | 0 | 100 | 100% | 达标 |
| 1 | T2 | 86 | 3 | 96.51162790697676 | 97% | 达标 |
| 1 | T3 | 210 | 122 | 41.9047619047619 | 42% | 未达标 |
| 1 | T5 | 64 | 0 | 100 | 100% | 达标 |
| 1 | T6 | 150 | 98 | 34.66666666666667 | 35% | 未达标 |
| 2 | T3 | 210 | 8 | 96.19047619047619 | 96% | 达标 |
| 2 | T6 | 150 | 0 | 100 | 100% | 达标 |

首轮原始均值 `74.61661129568105`，显示 **75%**，`below_ids=[T3,T6]`；第二轮原始均值 `98.0952380952381`，显示 **98%**，`below_ids=[]`。空名单时显示「全部达标 · 无需再洗」，按钮禁用，桥也拒绝额外复洗。达标目标徽标为 `✓`，未达标为 `!`，组件和浏览器均逐项断言。人工结束与微调出口保持。

裸跑没有独立判定分支：T4 和未指定面积的后续补标目标使用共同的脚本面积回退 150，脚本未指定的残留面积为 0。未做审核时首轮为 T1–T5，平均显示 88%，仅 T3 未达标；桥测试再洗只含 T3，第二轮以 210 为分母。浏览器另验证裸跑首轮提前结束，归档 5 / 5 / 1 并保留警告。回退值仅属 Mock，未改动题定 T1/T2/T3/T5/T6 数值。

### 报告顶栏口径变化

`before` 为未被人工排除的目标数，`processed` 为该集合的 Mock 处理标记数，`residual` 为该集合最终仍未达标或未复检的目标数。T4 仍保留在 targets/excluded_ids 审计记录中。两轮结束后为 **before=5 / processed=5 / residual=0**，结论为「Mock 纳入目标全部达标」，无残留警告。T2 面积仍为 3、T3 面积仍为 8，但已过达标线；此处 residual 是未达标目标数量，不是面积为零的判定。

报告逐轮显示平均率、逐目标率及未达标 ID。Delta 2 的无报告、零残留、残留警告三态均由 Node 组件测试保留；浏览器检查了无报告、两轮结束无警告及裸跑提前结束有警告。顶栏、结论、时间、协议、证据字段及各轮数值均从归档回读逐项比对。

### 浏览器生命周期与截图

[verify-loop-delta4.mjs](verify-loop-delta4.mjs) 实际启动本机 Mock 桥并点击：空报告 → 扫描 T1–T5 → 排除 T4 → 点图补标 T6 → 拒绝首次清洗确认 → 首轮 → 拒绝复洗确认 → 仅 T3/T6 第二轮 → 人工结束 → 报告，另跑裸跑提前结束。没有注入业务状态。证据为 [lifecycle-delta4.json](lifecycle-delta4.json) 与 [browser-tests-delta4.log](browser-tests-delta4.log)，浏览器 `pageErrors=[]`。

最终两轮原始归档为 [report_d3deeb3356d99359-delta4.json](report_d3deeb3356d99359-delta4.json)，SHA256 `2113efa4a14ca316a13a8e236c45054dbbae651194868de2a6b7f75c38ca5ece`；裸跑提前结束为 [report_e019d447a57cc3d7-delta4.json](report_e019d447a57cc3d7-delta4.json)，SHA256 `191e3fdcc56594d7f191f6d91e472dc244780ff63dbb4b9802e02d58edc96c61`。两份均按原始字节复制，文件 JSON 与桥报告深度相等，DOM 原始率/整数率与归档精确相等。

首次浏览器校验因 Python 与 JS 独立求和的约 1.4e-14 尾差失败，保留 [attempt1 日志](browser-tests-delta4-attempt1.log)；只对独立平均验算加入 1e-12 容差，桥→DOM→归档仍要求精确相等。较早成功运行及原始归档保留在 [补充截图调整前日志](browser-tests-delta4-before-summary-capture-fix.log)，最终采集通过真实滚动复位修复补充报告顶栏截图的裁切；未改页面生产代码或数据。

| 画面 | 最终文件 |
|---|---|
| 首轮复检 1920×1080 | [recheck-decision-1920x1080-delta4.png](recheck-decision-1920x1080-delta4.png) |
| 首轮复检 1280×720 | [recheck-decision-1280x720-delta4.png](recheck-decision-1280x720-delta4.png) |
| 报告两轮逐目标率 1920×1080，滚动到轮次区 | [report-1920x1080-delta4.png](report-1920x1080-delta4.png) |
| 封面 1920×1080 | [cover-subtitle-1920x1080-delta4.png](cover-subtitle-1920x1080-delta4.png) |
| 补充：全部达标禁用态 1920×1080 | [recheck-all-passed-1920x1080-delta4.png](recheck-all-passed-1920x1080-delta4.png) |
| 补充：报告顶栏 5 / 5 / 0，1920×1080 | [report-summary-1920x1080-delta4.png](report-summary-1920x1080-delta4.png) |

六张均为 Chrome 156.0.8078.80 headless、DPR=1、100% 页面缩放直接截图，未重采样，已逐张目视检查。[viewport-metrics-delta4.json](viewport-metrics-delta4.json) 保存像素尺寸、SHA256、DOM 布局和八份生产源码哈希：无水平溢出、可见按钮至少 44px，720 视口的复洗/结束/微调无需滚动。封面只给 `.hero-copy p` 增加 `font-family:'Times New Roman', Times, var(--font-serif)`；CDP 实际字体读回 Latin/数字为 Times New Roman（TimesNewRomanPSMT，4 glyph），中文回退 Source Han Serif SC Heavy（13 glyph），fontStyle=normal。h1、其他字体声明和全局字体栈未改。

### 已完成专项与复现

桥专项 [bridge-tests-delta4.log](bridge-tests-delta4.log)：**46 / 46，通过，13.754 秒**；保留原 42 个 ID，新增阈值/四舍五入、原值均值、裸跑复洗、纳入集合报告四项测试。Node [components-tests-delta4.log](components-tests-delta4.log)：**33 / 33，通过**，涵盖逐目标渲染、均值、桥显示字段优先、仅 below_ids 决策、禁用态、徽标、报告逐轮逐目标率及原 Delta 2 三态。

两次完整回归分别在旧 HTTP 的缺令牌拒绝与 8193 字节拒绝探针出现 Windows 10053，均未达到新增失败 0：保留 [首轮全量](full-tests-gaming-delta4-attempt1.log) / [失败对照](test-comparison-delta4-attempt1.json)，以及 [第二轮全量](full-tests-gaming-delta4-attempt2.log) / [失败对照](test-comparison-delta4-attempt2.json)。此前未改判据的桥专项通过记录也保留在 [HTTP 探针调整前专项](bridge-tests-delta4-before-http-harness-fix.log)。

随后仅稳定化 `test/test_web_bridge.py` 的负向传输探针：保留非零声明长度，先只发请求头，要求精确 `403 TOKEN_DENIED` / `403 ORIGIN_DENIED` / `413 BODY_SIZE`，并确认拒绝不派发操作；合法请求仍发送完整 JSON，要求 200 与 camera 状态改变。若关卡移到正文读取后，探针会超时或取得不同错误而失败。没有吞异常、重试请求、跳过、放宽状态码或更改生产 Handler/令牌/PIN。该变化验证请求头优先拒绝，未修复或宣称修复生产服务器的 Windows 并发传输 10053。调整后上述两项重复各 10 次，**20 / 20 通过**，见 [http-guards-repeat-delta4.log](http-guards-repeat-delta4.log)。

从 `MicroCleaningVision` 目录执行：

```powershell
$env:PYTHONUTF8 = '1'
$pythonDelta4 = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
& $pythonDelta4 -B -m unittest discover -s test -p 'test*.py' -v
node --test webui/docs/test-components-delta1.mjs webui/docs/test-components-delta4.mjs
$env:MCV_QA_PYTHON = $pythonDelta4
node webui/docs/verify-loop-delta4.mjs
node webui/docs/compare-tests-delta4.mjs
```

浏览器复现沿用仓外 `%TEMP%/mcv-delta2-tools/node_modules/playwright` 和本机 Chrome；未新增依赖。浏览器脚本会重写截图与生命周期，并创建新归档 ID；如需再次正式交付，应同步验收中的归档引用与哈希。

### 开工基线、保护范围与证据边界

未修改代码的开工基线为 **882 项 / 279.567 秒，failures=6、errors=1、skipped=0**，见 [baseline-gaming-delta4.log](baseline-gaming-delta4.log)。[baseline-inventory-delta4.json](baseline-inventory-delta4.json) 保存修改前发现的 882 个测试 ID；[baseline-source-delta4.json](baseline-source-delta4.json) 将 521 个 tracked 条目的路径/类型/Git object/本机字节哈希绑定到固定 `baseCommit=e70cb66`。这 7 条失败标题与 Delta 3 最终记录相同，包括归档用例的两个 subTest。

基线采用用户指定的非 verbose 全量命令；Windows PowerShell 重定向生成 UTF-16LE BOM，中文过程输出在解码时已经失真，原始日志保留不改写。ASCII 摘要、FAIL/ERROR 标题与换行仍可解析，测试同集核对使用事先独立发现的 ID 清单。该限制及原日志 SHA256 写入对照 JSON 的 baselineLogMetadata。后续全量直接捕获 Python UTF-8 原始字节，避免重复丢失中文。

[compare-tests-delta4.mjs](compare-tests-delta4.mjs) 验证所有基线 ID 保留、仅新增桥测试、没有新增失败，逐项检查 393 个受保护 tracked 条目，以及桥 Server/Handler/main、令牌生成、PIN 分支、前端发送/PIN交互、tokens.css、其他字体声明。获准变化仅为桥、桥测试和 webui 文件；六份项目记忆、进度文档及 project_state.yaml 已阅读核对，按本轮更严格的文件白名单保留，Delta 4 事实集中写在本验收与 webui README 中。

最终对照还独立复核六张 PNG 的尺寸/哈希/布局元数据、八份生产源码哈希、两份原始归档哈希与完整 JSON、页面回读与桥状态精确一致，并再次按题定面积复算。上述证据均为 Mock 脚本面积，`evidence="synthetic_ui_scenario"`、`physical_effect_verified=false`。没有升级实测去除、实物闭环或真屏人工验收结论。

### 最终同集回归与交付结论

| 同环境完整运行 | 测试数 | failures | errors | skipped | 秒 |
|---|---:|---:|---:|---:|---:|
| 开工未修改代码基线 | 882 | 6 | 1 | 0 | 279.567 |
| 首次交付尝试，未通过新增失败门禁 | 886 | 6 | 2 | 0 | 277.540 |
| 原代码原判据复跑，未通过新增失败门禁 | 886 | 6 | 2 | 0 | 282.739 |
| 最终交付树，HTTP 负向探针稳定化后 | 886 | 6 | 1 | 0 | 271.711 |

最终日志为 [full-tests-gaming-delta4.log](full-tests-gaming-delta4.log)，机器可读对照为 [test-comparison-delta4.json](test-comparison-delta4.json)，比较器日志为 [comparison-tests-delta4.log](comparison-tests-delta4.log)。结果为 `mode="final"`、`finalAcceptance="PASS"`、`missingTests=[]`、`addedFailures=[]`、`removedFailures=[]`、`protectedPathsUnchanged=true`、`qa.available=true`。原 882 个 ID 全部保留，仅新增 4 个获准桥测试；最终 46 项桥测试全部通过。393 个受保护条目与额外 HTTP/令牌/PIN/字体不变量检查通过，白名单外差异为 0。

**新增失败 0；全量仍有原有 6 failures / 1 error，不能写成全量全绿。** 7 条标题与基线精确相同：旧 Tk jog 缺页两项，coverage 最小布局一项，archive lifecycle 两个 subTest，data retention 页脚一项，stepper jog 键盘事件一项。它们不属于本轮批准修复范围；两次 HTTP 失败尝试与测试传输调整均已保留并说明。这里的 PASS 表示 Delta 4 同集回归、规定口径及交付证据门禁通过，不升级任何物理效果或历史 Tk 验收。

本轮交付为一个本地 Delta 4 提交，最终 SHA 以 Git 与交付消息为准。未 push、未部署到微型电脑、未连接真实硬件；motion_gate、contracts、固件、JogController 本体、配置文件、PIN/令牌逻辑和 tokens.css 均未修改。

## Delta 5：退出防手滑，页面层与启动器层（2026-11-10）

本轮在游戏本 `D:\大创\repo-3d`、`feat/web-kiosk-ui`、干净的 `59ffc6c6d6494bbab01e50a762cda2ec009f554f` 上开工。范围只覆盖页面防手滑和仓库启动参数；Windows 边缘手势策略由 Muse 在微型电脑处理，未在本轮更改或复验。交付为一个信息包含 Delta 5 的本地提交，最终 SHA 由 Git 与交付消息确认；不 push、不部署、不操作真实相机、COM、电机、水泵或固件。

### 实现与边界

- `styles.css`：`html,body` 增加 `overscroll-behavior:none`；应用根 `mcv-shell` 增加 `touch-action:none`。现有全部 `overflow:auto` 区域显式设置 `touch-action:pan-y`、`overscroll-behavior:none`，包括左栏、日志抽屉、报告、调位面板、弹窗和竖屏外层容器。没有更改布局、设计令牌或字体声明。
- `app.js`：启动时 `pushState` 一个同 URL 状态；`popstate` 补回当前视图 URL，忽略浏览器后退。应用原来通过 hash 切换视图，这会创建历史项；本轮把应用内主动/自动切换改为 `replaceState`，让历史保护项始终处于当前视图。原来的视图守卫仍保留，断开组件时移除新增的 window 监听器。
- 根容器统一 `contextmenu.preventDefault()`，抑制浏览器右键/长按菜单。`holdStart`、`openPin`、`key`、PIN 编辑/提交分支和 `send` 与基线逐字一致；未改 PIN 校验、令牌、配置文件或桥。
- `launcher.py` 通读后只新增一行 `--overscroll-history-navigation=0`。原参数、端口和 `self.browser.poll()` 存活判据不变；没有引入部署副本的 profile/进程判据热修。

触摸行为依据是：浏览器把被触元素及祖先的 `touch-action` 求交集，检查到实现该手势的滚动容器为止。因此滚动容器自身必须显式保留纵向手势；只禁止应用根手势不能替代这一步。[MDN touch-action](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/touch-action)。实际滚动仍以下方浏览器输入证据为准。

### 开工基线与机器可读对照

开工第一项执行是在未改源码树运行用户指定全量命令（`MicroCleaningVision` 目录）：

~~~powershell
& 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe' -B -m unittest discover -s test -p 'test*.py'
~~~

结果为 **886 项 / 269.367 秒，6 failures / 1 error，skipped=0**。原始字节见 [baseline-gaming-delta5.log](baseline-gaming-delta5.log)，修改前独立发现的 886 个 ID 见 [baseline-inventory-delta5.json](baseline-inventory-delta5.json)。[baseline-source-delta5.json](baseline-source-delta5.json) 将 556 个 tracked 条目的路径、类型、mode、Git object 与本机文件 SHA-256 绑定到 `baseCommit=59ffc6c`。生产源码编辑前已成功写出 baseline-only 的 test-comparison 结果；最终同名文件包含基线与交付对照。

基线日志头是 UTF-8，Python 子进程在 Windows 默认输出 GBK；原字节完整保留，未将中文诊断文本损失转换。基线包装脚本最后按 UTF-8 显示日志时报解码错误，此错误发生在测试摘要和 `Exit code: 1` 已保存之后，不改变原测试结果。比较器以单字节无损解码解析 ASCII 摘要/失败标题，测试同集使用独立 ID 清单。交付日志使用 `PYTHONUTF8=1` 捕获子进程原始输出；没有注入测试夹具或替换旧测试逻辑。

原始日志保留运行器输出的行尾空格；暂存空白检查对源码、测试脚本和文档通过，原始 `.log` 不为排版重写。启动器首轮 PowerShell 捕获将正常 unittest stderr 包装成 NativeCommandError，原 [attempt1](launcher-tests-delta5-attempt1.log) 保留；随后直接捕获子进程 stdout/stderr 的最终日志为 8 项通过、退出码 0。

[compare-tests-delta5.mjs](compare-tests-delta5.mjs) 验证清单与基线 `git ls-tree` 逐项相同、所有基线 ID 保留、新增失败为零，并检查 **392 个白名单外 tracked 条目**、gitlink HEAD/index 与额外 PIN/发送/字体/令牌不变量。配置、`demo/web_bridge.py`、motion_gate、contracts、固件、JogController 和 tokens.css 保持。六份项目记忆、进度文档与 `project_state.yaml` 已阅读核对；按本轮更严格的文件白名单保留，Delta 5 事实只写入 webui 文档。

### 单元、组件和浏览器验证

| 验收项 | 实际结果 | 证据 |
|---|---|---|
| Node 组件测试 | **38/38，通过；fail=0、skip=0**。包含根 overscroll/touch-action、全部滚动区、启动保护项、连续后退、内部切页、自动路由、contextmenu、监听器清理 | [components-tests-delta5.log](components-tests-delta5.log)、[test-components-delta5.mjs](test-components-delta5.mjs) |
| 启动器专项 | **8/8，通过**；现有命令测试断言新参数恰好出现一次 | [launcher-tests-delta5.log](launcher-tests-delta5.log) |
| 浏览器后退 | **6 个场景 × 3 次真实 `history.back()` = 18 次**；每次观察真实 popstate，视图、URL、历史深度保持 | [browser-tests-delta5.log](browser-tests-delta5.log)、[lifecycle-delta5.json](lifecycle-delta5.json) |
| 内部导航与自动视图 | 工作页 → 空报告 → 首页 → 工作页可用且不增加历史深度；识别自动到全图审核、清洗到复检决策、完成到报告后也保留当前视图 | 同上 |
| 纵向触摸滚动 | Chrome DevTools `Input.dispatchTouchEvent` 真实浏览器输入；四处 `scrollTop` 均从 0 增加，见下表 | 同上 |
| 长按入口只验不动 | 模拟时钟并执行原 pointer 处理器：**3999 ms 无键盘；4000 ms PIN 键盘出现、12 个按键、密码输入为空**。无 `maintenance.*` 意图，不提交 PIN、不进入维护菜单 | 同上 |
| 右键/长按菜单 | 根内 cancelable contextmenu 的 `defaultPrevented=true` | 同上 |
| 工作页截图 | **1920×1080**，文档与根无横向溢出、无小于 44px 的可见按钮，已目视检查 | [work-1920x1080-delta5.png](work-1920x1080-delta5.png) |

| 触摸测试区域 | 测试视口 | clientHeight / scrollHeight | scrollTop 前 → 后（px） |
|---|---|---|---|
| 工作左栏 `.rail` | 1024×600 | 524 / 1534 | **0 → 205** |
| 全图审核左栏 `.panorama-rail` | 1024×480 | 286 / 443 | **0 → 157** |
| 日志抽屉 `.drawer` | 1024×480 | 424 / 982 | **0 → 205** |
| 完成报告 `.report-page` | 1024×480 | 424 / 1746 | **0 → 205** |

QA 使用本机 **Chrome 156.0.8078.80 headless**、本地 Mock 桥、仓外 Playwright；应用没有新增运行依赖。滚动用真实浏览器触摸输入事件，长按只替换浏览器时钟；没有直接注入页面业务状态。每份 QA 证据保存八份生产源码 SHA，截图 SHA-256 为 `1054ffa7f6b0c7b516b2ae2141d3f678156711a7e0361fd2442aa4cabe3d0463`，浏览器 pageErrors 为 `[]`。这不是物理触屏、人类操作或微型电脑现场验收，`evidence="synthetic_ui_scenario"`、`physical_effect_verified=false`。

首轮组件测试的两项失败来自测试替身的 hash 表达和 CSS 注释解析；原始 [attempt1](components-tests-delta5-attempt1.log) 保留，修正测试替身/解析后 38 项通过。浏览器前四次尝试分别暴露 QA 自发 popstate 额外增加历史深度、审核栏尚未溢出、清洗前日志不足以滚动，以及对原 PIN 输入框误加 readonly 假设；[attempt1](browser-tests-delta5-attempt1.log)、[attempt2](browser-tests-delta5-attempt2.log)、[attempt3](browser-tests-delta5-attempt3.log)、[attempt4](browser-tests-delta5-attempt4.log) 均保留。最终使用真实 history.back、实际产生溢出的视口/业务日志和原 password 输入属性验证，通过全部规定断言；这些 QA 调整未改生产代码或 PIN 逻辑。

### 最终同集回归与交付结论

| 同环境完整运行 | 测试数 | failures | errors | skipped | 秒 |
|---|---:|---:|---:|---:|---:|
| 未修改源码开工基线 | 886 | 6 | 1 | 0 | 269.367 |
| Delta 5 最终交付源码 | 886 | 6 | 1 | 0 | 276.557 |

最终使用同一解释器和 `discover -s test -p 'test*.py'`，增加 `-v` 保存逐项 ID，日志见 [full-tests-gaming-delta5.log](full-tests-gaming-delta5.log)。[test-comparison-delta5.json](test-comparison-delta5.json) 和 [comparison-tests-delta5.log](comparison-tests-delta5.log) 给出 `finalAcceptance="PASS"`、`missingTests=[]`、`addedTests=[]`、`addedFailures=[]`、`removedFailures=[]`、`protectedPathsUnchanged=true`；基线 886 个 ID 完整保留。

**新增失败 0，全量仍为原有 6 failures / 1 error，不能写成全量全绿。** 7 条标题逐项相同：archive lifecycle 两个 subTest、coverage 最小布局、data retention 页脚、jog 页面两项、stepper jog 键盘事件。本轮没有改动它们。这里的 PASS 表示 UI/启动器修改及规定同集门禁通过，不表示 Windows 策略、Edge 实际手势或物理效果已在微型电脑验收。

复现入口见 [webui README](../README.md#delta-5-退出防手滑与验证入口)。测试脚本会启动新的本地 Mock、更新本轮 QA 截图/生命周期并重新计算哈希；复跑后应同步本验收的测量和哈希。部署、部署副本 launcher 热修同步与现场手势复验继续由 Muse 执行。

## Delta 6：原 UI 加交互层（2026-11-10）

工作区为 **`D:\大创\wt-delta6` Git worktree**，分支 `feat/web-kiosk-ui-delta6`，起点 `ca6732221cf8c7632baade7c52dc69a029c17244`。开工确认工作树干净，第一项执行为指定解释器的完整 Python 基线。改动严格限定于 `webui/`；未修改主树、桥、启动器、JogController、运动关卡、共享合同、固件或 PIN 校验。最终只创建一个本地 Delta 6 提交；没有合并、push、部署或实物操作。

### 十二个落点与实现证据

| 落点 | 实际实现 | 验证入口 |
|---|---|---|
| 1 长按进度环 | 在既有封面/顶栏 Logo 内添加绝对定位 SVG，覆盖原热区外缘，不占布局空间；4 秒视觉进度与原 4000ms 计时并行，撤回为 2600ms。状态重绘后续接已走的视觉进度 | 组件测试；封面中间态截图；浏览器 3999/4000ms PIN 门槛 |
| 2 视图切换 | hash 视图进场 420ms 透明度淡入；旧视图立即替换；相同视图的状态刷新不重新播放入场。未采用题目可选的轻缩放，减少截图终态的栅格化差异 | 原历史保护组件测试及真实 history.back 回归 |
| 3 主按钮 pending | 以原 action/args 绑定请求，复用按钮并附加绝对定位 spinner、aria-busy 与禁用；状态刷新后继续显示；请求结束清理；同按钮在途请求去重 | 真实 camera.open 回执延迟场景，同时核对两处相机按钮；成功/拒绝组件测试 |
| 4 数字工具 | `motion.js` 的 `rollNumber`、数值快照与中断清理，仅改变文本；工作页 X/Y、脉冲账本、微调与复检接入；终态恢复原始精确文本 | ease-out、中断、正负号/小数/后缀、减动效组件测试；桥状态与 DOM 对照 |
| 5 审核反馈 | 按钮、目标行、标记共用 120ms 下沉/描边/透明度 transition；保留原纳入/排除与选中状态 | 全图审核真实点选；已纳入 4/5 终态；无新确认框 |
| 6 纳入计数 | 并入数字工具，400ms | `data-roll-key` 与计数终态 |
| 7 微调长按 | 按下先调用原单步处理函数，400ms 后每 90ms 尝试同一函数，不积压在途请求；松手、移出原按键、取消、失焦、隐藏与退出微调均停止；键盘激活仍是一格 | 假时钟与 Shell 接线测试；浏览器长按后 ΔX=+0.50mm/+160步 |
| 8 Δ/预估 | 并入数字工具，400ms；原账本、偏移与修正后预估仍取原桥字段，提交前账本不变 | 对位/确认页成对截图；原数值源断言 |
| 9 复检数字 | 均值与逐目标显示率均为 700ms；不改变 raw rate、display rate 或判定 | 浏览器均值 85%，逐目标 100/97/42/100%；与桥返回字段完全一致 |
| 10 逐行落位 | 行序保持原 included_ids；30ms 间隔，220ms 淡入上移，状态文字随后淡入；同一轮重绘不重复落位 | 行索引/时长组件测试；浏览器逐行终态 |
| 11 报告轮次/日志 | **现有轮次记录和日志没有折叠结构。采用题目允许的替代实现：切换进入报告页时，标题和内容 220ms 淡入落位。** 动画位于内容元素，保留原卡片几何；未新增折叠控件或改变内容 | 报告成对截图，`reportFallback.collapsibleRounds=false` |
| 12 统一弹窗 | 共享 overlay/dialog keyframes：背景淡入，面板 0.96→1，420ms 进场、273ms 退场；旧退场回调不会移除后来打开的新模态 | PIN 进场态截图、关闭测试、共享 keyframes 组件测试 |

长按连发没有自动武装。真实浏览器按住方向键 700ms 时，第一次单步已进入原运动确认，之后受待确认/武装门禁阻止；确认后原武装被消耗，ΔX 为 160 步。**这证明连发不会跨过一次武装/一次确认，并不声称可凭一次武装连续移动。** 独立假时钟测试验证在单步处理函数持续允许时，调用时刻为 0、400、490、580ms，并验证松手和拒绝后停止。没有新增运动端口或账本规则。

新增 `--dur-micro:120ms`、`--dur-short:220ms`、`--dur-long:420ms` 和进/退场曲线。其余题定时长均由这三项派生，CSS 新 transition/animation 引用令牌，无 `transition:all`。嵌套热区只让实际按下的元素下沉，标记保留原居中平移。减动效时关闭本轮缩放、上移和数字滚动，直接显示真实终值并执行 150ms 透明度反馈。没有新增成功 toast/弹窗。

基线中普通禁用按钮透明度为 `.42`，不可用方向键为 `1`（保留原背景暗化）；按本轮明确要求统一为 `.55` 并禁用 pointer-events。这属于本轮指定的静态例外，原颜色与布局未修改。数值与动画节点不改变数值来源。入场动画结束后清理动画类，恢复原样式，避免持有完成的透明度/transform 帧。长按 SVG 在未按住/撤回时 `display:none`，不占布局或参与静态绘制。

### 基线来源与范围核验

基线命令（工作目录 `MicroCleaningVision`）：

~~~powershell
& 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe' -B -m unittest discover -s test -p 'test*.py'
~~~

[baseline-gaming-delta6.log](baseline-gaming-delta6.log) 为 **886 项 / 344.821 秒，6 failures、1 error、0 skipped**。启动基线时整棵树干净；基线末段开始了 `webui/` 的并行实现，Python/demo/test 等受保护源码在整个过程中保持原字节，不能表述为“基线全过程工作树始终干净”。原始 PowerShell UTF-16LE 捕获保留；中文子进程诊断已受终端解码影响，机器比较使用 ASCII 摘要/失败标题与独立发现的 ID。

[baseline-inventory-delta6.json](baseline-inventory-delta6.json) 保存 886 个 ID；[baseline-source-delta6.json](baseline-source-delta6.json) 绑定 ca67322 的 577 个 Git 树条目及本机哈希。[compare-tests-delta6.mjs](compare-tests-delta6.mjs) 检查精确同集、失败差集、394 个白名单外受保护条目、historyTrap 原字节块及原 4000ms/12px 条件。六份项目记忆、进度日志及 project_state 已阅读核对；按本轮更严格的范围不在 `webui/` 外更新，事实集中记录于本节。

前四次最终全量出现 `RuntimeError: main thread is not in main loop` / `Tcl_AsyncDelete: async handler deleted by the wrong thread`，没有完整 Ran 摘要；原始 [attempt1](full-tests-gaming-delta6-attempt1.log)、[attempt2](full-tests-gaming-delta6-attempt2.log)、[attempt3](full-tests-gaming-delta6-attempt3.log)、[attempt4](full-tests-gaming-delta6-attempt4.log) 均保留，不计为通过。退出码以无符号形式为 2147483651，PowerShell 也会显示对应有符号值 -2147483645。前两次为 verbose 输出，第三次为原非 verbose 命令，三次均启用了 UTF-8 子进程捕获；第四次已恢复开工环境与 PowerShell 捕获。不能据此认定输出编码是原生退出的原因。没有修改测试、注入夹具或更改 Tk 生命周期规则；最后又在所有浏览器 QA 关闭后，单独执行相同原命令。

### 浏览器截图与复现入口

浏览器使用本机 Chrome headless、仓外现有 Playwright 和本地 Mock 桥；启动参数 `--disable-gpu` 仅用于本轮截图重放的渲染一致性，没有写入生产启动器。无实物相机、串口、泵或电机。业务状态通过原 UI/原 HTTP 意图产生。对照页从 Git 直接读取 `ca67322` 的前端资产，同一个桥、同一个 revision 和同样的视图分别渲染基线与 Delta 6；不直接注入业务状态。

七组成对截图的入口为 [interactions-delta6.json](interactions-delta6.json)：封面、工作页、全图审核、微调对位、微调确认、复检、报告。每组核对元素矩形、字体、颜色、边框和文案；时间显示单独识别为动态字段。ca67322 正是本轮 Delta 5 基线，另保留原 [Delta 5 工作页截图](work-1920x1080-delta5.png)；历史截图的时钟/采集时刻不同，因此精确像素门禁使用本轮重放的同状态基线。

中间态另见 [长按进度环](cover-hold-mid-1920x1080-delta6.png)、[PIN 进场](pin-enter-1920x1080-delta6.png)、[按钮 pending](button-pending-1920x1080-delta6.png)。PIN 只验空密码输入和显示门槛，没有提交 PIN 或打开维护菜单。浏览器生命周期与意图均标记 `evidence=synthetic_ui_scenario`、`physical_effect_verified=false`，不代表人工真屏或清洁效果验收。

~~~powershell
$env:MCV_QA_PYTHON = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
node --test webui/docs/test-components-delta1.mjs webui/docs/test-components-delta4.mjs webui/docs/test-components-delta5.mjs webui/docs/test-components-delta6.mjs
node webui/docs/verify-interactions-delta6.mjs
node webui/docs/verify-gestures-delta6.mjs
& $env:MCV_QA_PYTHON -B webui/docs/compare-pixels-delta6.py
node webui/docs/compare-tests-delta6.mjs
~~~

脚本复跑会生成新的 Mock 运行目录、截图及 JSON 哈希，应同步最终证据记录。最终完整回归使用原始 `discover -s test -p 'test*.py'`；[final-inventory-delta6.json](final-inventory-delta6.json) 独立发现最终测试 ID，逐项与基线清单比较，运行日志中的 Ran 数量必须与清单一致。基线与最终 Python/test 源码另有逐字节保护核验。

### 当前软件与截图验收结果

组件合跑 **61/61 通过**，其中 Delta 6 新增 23 项，见 [components-tests-delta6.log](components-tests-delta6.log)。覆盖原 Delta 1/4/5 有效组件集及本轮令牌、长按环、数字中断与终态、逐行延迟、弹窗、pending 幂等、连发时钟和全部停止/门禁接线。无跳过。

本轮 [browser-interactions-delta6.log](browser-interactions-delta6.log) 的交互场景通过；[browser-gestures-delta6.log](browser-gestures-delta6.log) 与 [lifecycle-delta6.json](lifecycle-delta6.json) 记录 6 个场景×3 次真实 history.back 共 **18 次**保持当前 URL/视图/历史深度，四处实际触摸滚动通过。两份浏览器 JSON 的 pageErrors 均为 `[]`。减动效进场为 150ms、transform=none，结束后 opacity=1。

七组成对页面的 DOM 矩形、字体、CSS 配色、边框和文案精确相同；原 styles.css 静态规则前缀与 ca67322 原字节一致，已有 tokens 的值未更改。**这不等于 PNG 每个 RGB 字节完全相同。** [pixel-comparison-delta6.json](pixel-comparison-delta6.json) 和 [pixel-tests-delta6.log](pixel-tests-delta6.log) 保留严格零容差的实际差异；剔除批准的禁用透明度区域和动态时钟区域后，仍有 200 个像素存在 1–2 的单通道差值，故严格像素门禁是 **`REVIEW_REQUIRED`，没有记为 PASS**。

| 同状态页面（1920×1080） | 原始变化像素 | 透明度/时钟例外外的变化像素 | 剩余最大单通道差 |
|---|---:|---:|---:|
| 封面 | 0 | 0 | 0 |
| 工作页 | 49320 | 0 | 0 |
| 全图审核 | 0 | 0 | 0 |
| 微调对位 | 71535 | 34 | 1 |
| 微调确认 | 54 | 54 | 2 |
| 复检 | 93 | 0 | 0 |
| 报告 | 112 | 112 | 2 |

额外 `opacity-control` 图片仅作诊断：在真实 Delta 6 DOM 上逐个恢复基线实际 opacity，再截图；正式 `after` 图片始终使用批准的 55%。控制图本身也记录了不同合成路径的 RGB 舍入差值，未拿控制图代替实际运行画面，也未通过扩大颜色容差把差值变成零。严格 PNG 门禁尚待 ark 复核，不能宣称“所有验收完成”。

### 最终同集回归与交付结论

| 完整运行 | 测试数 | failures | errors | skipped | 秒 |
|---|---:|---:|---:|---:|---:|
| 开工基线 | 886 | 6 | 1 | 0 | 344.821 |
| 浏览器 QA 关闭后的最终独占运行 | 886 | 6 | 1 | 0 | 311.670 |

最终完整日志为 [full-tests-gaming-delta6.log](full-tests-gaming-delta6.log)，机器对照为 [test-comparison-delta6.json](test-comparison-delta6.json)，比较器日志为 [comparison-tests-delta6.log](comparison-tests-delta6.log)。**886 个 ID 完全相同，addedFailures=[]、removedFailures=[]、missingTests=[]、addedTests=[]；新增失败 0。** 原有 6 failures/1 error 的完整标题逐项相同，未修改或绕过它们。最后一次没有并行运行浏览器 QA，完成了完整摘要；前四次原生退出仍单独保留。

394 个白名单外受保护条目通过字节核验；Delta 5 historyTrap 原代码块、原 PIN 打开方法、4 秒/12px 条件、原静态 CSS 前缀及既有主题令牌值检查通过。[evidence-integrity-delta6.json](evidence-integrity-delta6.json) 核验两次浏览器运行的 **18 份源码哈希和20张截图哈希**，pageErrors=[]，无实物效果升级。

机器结果区分 `pythonComparison="PASS"` 与 `finalAcceptance="REVIEW_REQUIRED"`。组件与 Python 同集门禁已通过；**严格 PNG 门禁仍未通过，不能把本轮标成全部验收完成。** 比较器写出全部结果后，以非零退出码保留该门禁。交付是指定分支上的一个本地 Delta 6 提交，最终 SHA 见 Git/交付消息；没有合并、push、部署、真实硬件操作或白名单外改动。

## Delta 7：补标形状编辑器

QA 日期：2026-11-11。基线 `64e028395e8047c1822466b90899e7f7ae42862f`，交付分支 `feat/web-kiosk-ui-delta7`。本轮为 Mock 软件闭环；无真实相机、串口、运动、喷洗或算法接入。功能、完整回归及证据绑定已完成，**严格视觉结果保留 `REVIEW_REQUIRED`，由验收方复核，不写成全绿。** 最终单一提交 SHA 见 Git/交付消息；没有合并、推送或部署。

### 范围与实施

用户在续跑裁决中明确批准 `demo/web_bridge.py` 为唯一 `webui/` 目录外例外，并明确采用 T6 的旧脚本残留比例。其余运动/点动安全链、launcher、PIN、Tk 版和共享模块未改。开工工作树/分支/HEAD、项目 AGENTS、六份项目长期记忆、进度日志与 `project_state.yaml` 已核对；按本轮更严格的文件范围，公共项目记忆/日志不在目录外改写，事实集中记录于本节。

- 新 `annotation` 视图位于现有壳内，沿用原顶栏、回退样式、420ms 视图过渡及 Delta 6 弹窗/按钮配方。审核页补标入口先进草稿，人工目标账本及详情提供“改形状”；完成才发送保存意图。新目标分配新 T 编号，改形保持编号、账本槽位和纳入决定；取消不写账本，脏草稿先确认。
- 工具为定心拖半径圆、外接框矩形/椭圆、逐点多边形和自由描边。多边形可点绿色首点或按“闭合图形”；成形后自动切入改点。顶点拖动、边中点加点、620ms 且移动在 8 CSS px 容差内长按删点、最少 3 点、内部整体平移、圆心/半径和四角手柄均可撤销/重做。
- 自由描边先以 Douglas–Peucker `eps=2.2` 图像 px 简化，超过 48 点时逐步提高同一简化器阈值至满足预算。拖点/描边有 2.6 倍当前缩放的圆形放大镜与十字线；支持按钮、滚轮、双指缩放及平移，默认适图。所有轮廓存原图 px，缩放/平移只改变视图。
- 面积读数复用 `rollNumber`。新控件至少 56px，画布 `touch-action:none`、`overscroll-behavior:none`，Delta 5 history/手势防护保留。SSE 更新保留画布/草稿与指针；桥重启或阶段退出时离开编辑。有效未抬手笔迹在按 Esc 时先稳定到草稿再确认，继续编辑不会丢失轮廓。图片未加载或失败时不允许绘制/完成；自交轮廓即使鞋带值非零也不能保存，但可拖点修正。

主要实现为 `annotation.js`、隔离的 `annotation.css`、纯几何 `shape-geometry.js` 与桥端 `shape_bridge.py`；壳/页面/账本在既有 `app.js`、`pages.js`、`loop.js` 接入。原 `styles.css`、`tokens.css` 的开工工作树字节与 Git blob 均保持不变。

### 几何、单位、会话与归档

`target.annotate` 只在原审核门禁内提交人工轮廓。桥端校验有限数、图像边界、正面积、自交、矩形/椭圆外接框、人工来源及字段互斥，校验完成前不改目标。圆保存 `shape/cx/cy/r` 且没有 `points`；矩形/椭圆/多边形保存 `shape/points` 且没有圆参数。面积、中心和坐标由桥计算，不采信客户端提交的面积或目标字段。

四公式为圆 `πr²`、矩形 `w×h`、椭圆 `π(w/2)(h/2)`、多边形鞋带公式。现有全景元数据 `1200×800 px ↔ 30×20 mm` 给出面积换算 `px²×(30/1200)×(20/800)`，未另造尺度常量。**这是既有 Mock 场景坐标映射，不是实物相机标定。** 原 Delta 4 没有独立面积标定函数，不宣称沿用了一个不存在的实现。

旧目标不迁移。实际旧 `target.add` 只记录 `gx/gy` 和脚本面积，图上的圆环是固定大小的 UI 按钮，不含半径。没有轮廓的旧人工目标进入编辑时明确要求重画；取消保留原数据，不从圆环或脚本面积反推半径。有旧 `cx/cy/r` 的解析圆可兼容读取；只有旧脚本字段时保留原 `area_before`。专项直接读取了原 Delta 4 JSON，确认 T6 仍返回 150 且没有添加几何字段。

新几何进入桥会话和原报告 `targets` 归档结构，不另造归档版本。完整 Edge 验证逐字段核对桥状态与本机 JSON、编号/槽位、圆和点列互斥、账本/详情/报告面积。报告新人工几何的编号下增加面积小行，属于 §3 数据显示要求；不把这种新状态宣称为与旧报告逐像素相同。

### T6 新旧面积与叙事

旧 `MOCK_AREA_BEFORE["T6"]=150`、第一轮 `MOCK_AREA_AFTER[0]["T6"]=98` 为 Delta 4 硬编码脚本面积，**没有定义为物理 mm² 或真实像素测量**。第二轮表中 T6 缺项按原规则取 0。表本身、`_area_verdict`、`PASS_RATE=90`、轮次和未达标判定均未改。

新几何人工目标使用 `after = 几何 before × (该轮脚本 after / 原脚本 before)`；旧无几何目标仍走旧路径。复洗仍以原始清洗前面积为分母。以下数字来自本次真实运行的 Mock QA，不是实物污染真值：

| T6 项目 | 旧脚本值 | 本次 QA 桥/归档值 |
|---|---:|---:|
| 首次新建保存面积 | 150（历史脚本尺度） | 23.20312017246771 mm² |
| 原位改形后的清洗前面积 | 150（历史脚本尺度） | 22.171868998714793 mm² |
| 第一轮残留面积 | 98 | 14.485621079160332 mm² |
| 第一轮残留比 | 98/150 = 0.6533333333333333 | 0.6533333333333333 |
| 第一轮原始率 / 显示 | 34.66666666666667% / 35% | 相同 |
| 第二轮残留面积 / 率 | 0 / 100% | 0 mm² / 100% |
| 第一轮全体平均原始值 / 显示 | 74.61661129568105% / 75% | 相同 |
| 第二轮未达标子集平均原始值 / 显示 | 98.0952380952381% / 98% | 相同 |

账本、详情和报告按 JS 几何重算的原值为 `22.171868998714785`，与 Python 桥差 `7.105427357601002e-15 mm²`，三处显示均为 `22.172 mm²`；记录浮点来源差异，不改脚本凑数。精确对照见 [t6-area-comparison-delta7.json](t6-area-comparison-delta7.json)。[annotation-report-delta7.json](annotation-report-delta7.json) 与桥报告字段完全一致，计数为识别/处理/残留 `5/5/0`，SHA-256 为 `fccac9794eff4d30f7cc6d2d14268b5f937847dbb4d40ac8b79b53af81bf26c3`。

### 实跑测试与完整回归

| 集合 | 实际结果 |
|---|---|
| 开工完整 Python 基线 | 886 项，304.308 秒，6 failures、1 error、0 skipped |
| 既有 Mock Bridge 专项 | 46/46 通过，13.791 秒 |
| 新增 Bridge 新建/改形/拒绝/归档/去重专项 | 9/9 通过，1.933 秒 |
| 纯几何与旧归档兼容 | 16/16 通过 |
| Delta 5/6 与 Delta 7 Node 组件合跑 | 38/38 通过，0 skipped |
| 完整 Edge 编辑→入账→改形→两轮清洗→归档 | 1/1 场景通过，64.339 秒，integration=PASS |
| Delta 5/6 真实浏览器手势 | 原断言通过，18 次后退、4 处触摸滚动，3999/4000ms 维护入口门槛通过 |
| 编辑视图后退与取消 | 6 次真实后退、脏确认、未抬手描边 Esc 后继续编辑保留轮廓，取消不写账本 |
| 最终有效 Python 全量 attempt4 | **886 项，305.640 秒，6 failures、1 error、0 skipped** |

浏览器为 Headless Edge `157.0.4341.42`，1920×1080、DPR=1、Mock 桥，`pageErrors=[]`；未输入或提交 PIN。真实触摸滚动分别为 `0→205 / 157 / 205 / 269px`。这些是实际浏览器输入验证，不是人工触屏手感验收或真实清洁闭环。

基线前两次 verbose 运行曾因 `Tcl_AsyncDelete` 原生退出，第三次原非 verbose 命令才取得完整基线。上一阶段最终全量的三次尝试同样在摘要前退出；日志均保留，旧 nonverbose 日志不能可靠还原完成数和确切测试位置，相关字段如实为 `null`，不冒充通过。本次按用户裁决继续原命令，attempt4 取得完整 `Ran 886 tests` 和终态摘要，native crash marker 为 null；exit 1 来自原有 6F+1E，不是新的解释器崩溃。

逐次位置/计数/退出码/原始日志 SHA 见 [full-tests-runs-delta7.json](full-tests-runs-delta7.json)，有效原始日志为 [full-tests-gaming-delta7-final.log](full-tests-gaming-delta7-final.log)，与 `attempt4` 同字节。没有修改测试、夹具、GC、Tk 生命周期或依赖来绕过崩溃；浏览器在全量前关闭，运行准备阶段有少量像素证据收尾，未将这段准备过程声称为严格零并行。

[最终比较 JSON](test-comparison-delta7.json) 与 [比较器日志](comparison-tests-delta7.log) 记录：**886 个 ID 逐项相同，addedFailures=[]、removedFailures=[]、missingTests=[]、addedTests=[]，pythonComparison=PASS，fullSuiteCompleted=true。** 原 6F+1E 标题逐项相同，未放宽或修补它们。393 个白名单外受保护条目、桥内受保护方法块、Delta 5 history/PIN 原代码块、4000ms/12px 条件、原静态 CSS/令牌字节均通过保护检查。目录外仅批准的 `demo/web_bridge.py` 有改动。

### 截图与严格视觉结果

指定四张图齐全：[编辑器空态](annotation-empty-1920x1080-delta7.png)、[多边形绘制中含放大镜](annotation-polygon-drawing-1920x1080-delta7.png)、[改点态](annotation-edit-1920x1080-delta7.png)、[完成回审核页且新目标入账](annotation-completed-review-1920x1080-delta7.png)。

另外以 Git `64e0283` 的 9 份既有资产，采用同一页面/上下文/桥状态，固定 Date、停动画后等待 1000ms，生成 10 组基线/当前主配对。RGB 单通道容差始终为 **0**，主指标保留全图原始差异，不减去批准区：

| 页面 | 全图变化像素 | 最大单通道差 |
|---|---:|---:|
| 首页 | 0 | 0 |
| 空工作页 | 0 | 0 |
| 空报告 | 0 | 0 |
| 点动页 | 0 | 0 |
| 无人工目标的 T1–T5 审核 | 0 | 0 |
| 非零偏移微调对位 | 0 | 0 |
| 微调确认 | 0 | 0 |
| 复检 | 15 | 3 |
| 无人工几何的完成报告 | 0 | 0 |
| 新人工几何 T6 选中审核 | 26152 | 238 |

前九屏 DOM/矩形/字体/颜色/文案快照均相同。复检的独立两次 fresh 基线 `64e0283→64e0283` 控制为 0 像素、最大差 0，因此**尚不能把主配对的 15 个像素确定归因为渲染抖动**。不以“差很小”代替零差异，保留 `REVIEW_REQUIRED`。

第十组单独通过合法 `target.annotate` 保存多边形 `[[675,460],[720,460],[720,490],[675,490]]`，1350 px² / 0.84375 mm²，基线与当前前端读取同一已保存状态。批准的入口/面积行及必要卡片重排矩形并集内有 25786 个变化像素；矩形外 366 个、最大差 19，全部在 `x=27..392,y=625` 的一条 T6 底分隔线。原因是追加控件使原按钮不再匹配 `.review-target:last-child`，原 1px 底边框开始显示；这不是微小渲染抖动。没有扩大批准区吞掉该线，精确矩形、56px 重排、原因与图像均见 [逐项视觉说明](pixel-review-delta7.md)、[配对记录](pixel-pairs-delta7.json)、[严格比较](pixel-comparison-delta7.json)，由验收方复核。

[完整性记录](evidence-integrity-delta7.json) / [日志](evidence-integrity-delta7.log) 核验 **42 份源码绑定、27 张 PNG 的 SHA/尺寸，以及新归档 SHA，全部通过**。27 张含 4 张编辑链路、1 张手势、20 张主配对、2 张独立基线控制。完整链路/手势均有 14 份截图前的源码清单；像素轮初始漏采入口文件的后验绑定如实记录于 `entrySourceCheck`：实际双读散列相同、修改时间早于全部截图，不声称此前已经采集。复现脚本已加入真实截图前后入口一致性断言。

旧阶段 `EDITOR_ONLY/NOT_RUN` 记录、旧截图/失败数、首轮全量崩溃和源清单未齐时的运行都保留为 `attempt*` / `resume-before`，不用于当前 PASS 结论。映射与原字节散列见 [旧编辑证据清单](resume-before-evidence-delta7.json) 和 [旧像素证据清单](pixel-resume-before-manifest-delta7.json)。

### 复现与交付边界

在 `MicroCleaningVision` 目录、指定 venv 与既有仓外 Playwright/本机 Edge 下运行：

~~~powershell
$env:MCV_QA_PYTHON = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
Remove-Item Env:MCV_EDITOR_ONLY -ErrorAction SilentlyContinue
node --test webui/docs/test-components-delta5.mjs webui/docs/test-components-delta6.mjs webui/docs/test-components-delta7.mjs
& $env:MCV_QA_PYTHON -B -m unittest discover -s webui/docs -p 'test_*_delta7.py' -v
node --test webui/docs/test-editor-delta7.mjs
node webui/docs/verify-gestures-delta7.mjs
node webui/docs/verify-pixels-delta7.mjs
& $env:MCV_QA_PYTHON -B webui/docs/compare-pixels-delta7.py
& $env:MCV_QA_PYTHON -B webui/docs/verify-evidence-delta7.py
& $env:MCV_QA_PYTHON -B -m unittest discover -s test -p 'test*.py'
node webui/docs/compare-tests-delta7.mjs
~~~

保存已有证据后再复跑；像素采集脚本拒绝覆盖主图，重新运行会产生新的场景时间/归档及哈希，须同步完整性记录。`run-full-delta7.py` 可连续保留崩溃尝试直到完整摘要，执行的测试命令仍是原 discover；已有完整摘要后不应为追求全绿修改旧失败。

最终机器状态为 **pythonComparison=PASS、editorIntegration=PASS、finalAcceptance=REVIEW_REQUIRED**。软件闭环和同集回归已经完成；尚未完成的是验收方对上述明确像素差异与真触屏手感的人工验收，不是把视觉门禁改成 PASS。依续跑裁决创建题定单一提交后停在该分支等验收，不合并、不推送、不部署。

## Delta 8 — 形状上图、流程回路与单目标处理台（2026-11-13）

施工起点 `feat/web-kiosk-ui@f85ab0486dca49a973fa8edccd30c0000528f224`，未改代码时工作树干净；基线完成后创建 `feat/web-kiosk-ui-delta8`。改动仅在 `webui/` 和已批准的 `demo/web_bridge.py`。没有操作实物、接入真实泵、修改运动安全链本体、固件、launcher、PIN 或 Tk 版。所有清洗/点喷/图像证据均为 **MOCK / synthetic_ui_scenario / physical_effect_verified=false**。

### 改动与流程

- `target-shapes.js` 将 Delta 7 保存的图像像素 geometry 渲染为 SVG polygon / rect / ellipse / circle；工作实时图、审核全图、复检全图共享 `viewBox="0 0 1200 800"` 与图像映射。圆保留实际半径；没有 geometry 的目标仍用圆点。未判定橙色、达标绿色、残留红色；选中轮廓加粗并显示 Delta 7 几何面积，保留点击选择和 ✓/! 徽标。
- `flow.js` 在工作、审核/复检、报告、处理台提供同一五步导航。第 4 步无数据时禁用并显示原因；点击第 2/4 步分别显式进入审核/复检模式。自动完成新一轮后清除旧显示模式，回到本轮复检。复检补「← 工作页」。
- done 审核保留只读清单、选中查看和逐目标入口，不能更改已完成轮次的纳入/排除集合。报告逐目标行展示当前 `latest` 的残留、清洗率和最新来源；底部按当前未达标集合显示「逐个处理未达标」与既有 `recheck.rewash`。
- 新内部路由 **`treatment` / `mcv-treatment`** 与 annotation 同级，以 `registerPage(..., internal=true)` 注册。从复检、报告或 done 审核的「详情 / 处理这个 →」进入，保存来源视图及审核/复检显示模式，可返回原页。被排除目标、尚无复检的目标仅显示详情。
- 补标草稿离开沿用 Delta 7 放弃确认并记住真实目的页；原人工微调离开先提示，再走原核对/提交或撤销流程。处理台存在尚未用于点喷的偏移时，离开须确认；确认仅结束本次喷点参考，已完成脉冲位移不丢账、不自动反向。停止后可结束处理台上下文返回工作页复位，STOP 本身不被清除。

### history、归档与不可变轮次

每个目标增加 `history` 数组与 `latest` 副本。第 0 条为清洗前状态（`round=0, kind="initial", rate=0, passed=false`），UI 显示未判定。后续每个脚本轮次、点喷、单目标复检各追加一条。主要结构：

~~~json
{
  "round": 1,
  "sequence": 2,
  "source": "处理台点喷",
  "kind": "处理台点喷",
  "area_before": 210,
  "area_after": 36.60000000000001,
  "rate": 82.57142857142857,
  "rate_display": 83,
  "passed": false,
  "area_unit": "mock_script_area",
  "evidence": "synthetic_ui_scenario",
  "physical_effect_verified": false,
  "distance_mm": 0.05,
  "reduction_fraction": 0.7
}
~~~

来源只使用 `脚本轮次 / 处理台点喷 / 单目标复检`。点喷另保存 `nozzle_mm / reference_mm / initial_offset_mm / delta_mm / ledger_delta_mm`，可回查坐标与命中档。geometry 面积标为 `mm2`，仍属于 Mock 场景尺度；旧脚本目标标为 `mock_script_area`，页面明确注明不是标定 mm²，未从脚本面积倒造半径。

报告生成时保存带 history 的 `report_*.json`。生成后人工操作不改写原文件及 `state.rounds / state.report` 快照；另以原子替换方式更新 `session_state.json`，保存当前 targets/history/latest、原 rounds/report、当前 recheck 和无帧 URL 的 panorama 元数据。`Bridge.load_report(path)` 仅允许本次输出目录内、协议/Mock 类型合法的 report/session 归档，返回副本；不恢复控制器、武装或位置。旧归档无 history 时，`normalize_target_history` 按其 rounds/per_target（必要时 verdicts）补清洗前及脚本轮次记录，不虚构人工操作。读档、畸形文件拒绝与旧档回填均有专项测试。

人工操作重算当前目标判定并更新当前复检逐目标行及待复洗集合；已生成轮次的平均率、纳入集合、逐目标轮次记录和报告汇总不改写。报告顶部历史结论与当前目标行可能不同，目标表已明示这一差别。

### 点喷与位移规则

`target.enter {id}` 建立查看上下文，`target.leave {}` 结束上下文；`target.spray {id}`、`target.recheck {id}` 严格验证参数、目标存在且已纳入、至少有一次脚本复检、当前目标上下文及 busy/stopped/参考有效性。只有 leave 作为纯上下文退出允许在已停止后执行；点喷、单目标复检继续拒绝。点喷函数不调用泵、串口或运动通道。

| Mock 初始偏移 | ΔX mm | ΔY mm（图像向下为正） |
| --- | ---: | ---: |
| T3 | +0.45 | −0.30 |
| T6 | −0.38 | +0.22 |
| 其余目标 | 0 | 0 |

参考点为 geometry 形心，无 geometry 时为记录 gx/gy。每次进入以当时原位置账本为基点，`喷点=参考点+初始偏移+微调累计`。位移仍由原 `jog` → JogIntent → 武装一次 → 原确认框 → 单条上限链执行；处理台没有独立位移账本。显示层将原账本 Y 向上转换成图像 Y 向下：`delta_mm=(ledger_dx,-ledger_dy)`。档位 0.05/0.2/1 mm 对应现有名义 320 步/mm；长按复用 Delta 6 首步立即、400 ms 后 90 ms 尝试器，每步仍需独立武装和确认，不自动续授权。

| 喷点距参考点 | 本次残留乘数 | 本次去除比例 |
| --- | ---: | ---: |
| ≤0.10 mm | 0.30 | 70% |
| ≤0.30 mm | 0.60 | 40% |
| 更远 | 0.90 | 10% |

偏移表和分档常量集中在桥端并注明 Mock；仅用 `1e-12` 解决包含边界的浮点表示误差，不扩大分档。清洗率仍使用原 `_area_verdict` 公式、未取整判定及桥端唯一 `PASS_RATE=90`。未知位置须人工对位归零才可点动；失效喷点距离显示「—」，不能冒充零偏差。点喷/复检成功不弹 toast，判定徽标变绿。

### 前后图数据来源与呈现

处理台使用 **同坐标 SVG 面积重建裁切**，不是相机前后照片。左右共享由原 geometry 边界加留白计算的 viewBox；左图取 history 第 0 条，右图默认 `latest`，也可选择任一历史条。深色残留限定在原轮廓内部，按 `area_after / area_before` 决定保留面积：矩形线性裁切，圆/椭圆用解析面积积分，多边形用半平面裁切面积并二分求截线，凹多边形同样保持在原轮廓内。无 geometry 的目标只用原全图的示意椭圆，不保存为真实轮廓。喷点十字叠加使用相同图像映射。

原全景帧继续沿用脚本生成方式，人工点喷不会把旧帧伪称为新实测影像；人工残留变化通过处理台重建裁切和各页最新数值/判定呈现。该限制已在处理台文案与本节明确记录。

### 自动化、像素与正式截图

完整机器证据集中于 [test-comparison-delta8.json](test-comparison-delta8.json)，最终原始全量输出见 [full-tests-gaming-delta8-final.log](full-tests-gaming-delta8-final.log)。基线 886 项、6 failures + 1 error，原始日志/失败集在仓外 `D:\大创\delta8-evidence`，comparison 内保留摘要、SHA256、精确失败集与 886 个测试 ID。前三次改后全量发生 Tk `Tcl_AsyncDelete` 原生崩溃，没有完整汇总，未计为 PASS；崩溃 attempt 日志均留在仓外，不进入提交（其中第三次仅去掉 verbose，测试集合未变）。核对基线捕获配置后主动中止尚未完成的第四次，保留其 56.288 秒日志；随后按基线 -v、PYTHONUTF8=1、stdout/stderr 分别 PIPE 配置重跑；第五次仍发生 Tcl 原生崩溃，下一次关闭所有浏览器场景后串行执行，不修改测试或 GC。最终同集结果及 addedFailures 以 comparison 的完整运行实测为准。

- 第 6 次独占全量完整执行 **886 项 / 298.030 秒 / 6 failures + 1 error**，失败/错误标题与基线相同；测试 ID 清单、`addedFailures=[]` 及保护文件检查由 comparison 脚本再次核对。此前四次 Tcl 原生崩溃（attempt 1/2/3/5）及一次主动中止（attempt 4）均单独记录，不计为通过。
- Delta 5/6/7/8 与处理台组件联合 **57/57**；新增桥端 **12/12**；Delta 7 Python **25/25**；既有 bridge **46/46**。
- 真实 headless Edge 新闭环 **1/1**：三处四种 geometry 节点/点位及老圆点；实际路由变更；done 不可编辑纳入；T3 对位与确认；未使用对位离开守卫；喷后 history 与报告最新来源；原脚本两轮固定数字；停止后返回且 STOP 保持。处理台主内容区 `pan-y / overscroll:none` 的真实 CDP 触摸拖动产生了实际滚动。历史卡不再建立无必要的嵌套 overflow 容器，避免其在无溢出时截断父容器滚动；历史横向选择条独立使用 pan-x，根手势策略不变。
- T3 初轮残留 122，左移 0.4、下移 0.3 后偏差 0.05 mm，近喷后 36.6、82.57142857%；单目标复检追加第二条人工记录。再近喷后 10.98、94.77142857%，绿徽标。T6 初始偏差约 0.4391 mm，乱喷 98→88.2，仅削减 10%。未人工处理的两轮均值仍显示 **75% / 98%**，T6 **35%→100%**。
- Delta 7 真浏览器编辑整合 **1/1**，62.045 秒；18 次实际 history.back、4 区 CDP 触摸滚动、3999/4000 ms 长按门槛、PIN 12 键与无提交边界通过；`pageErrors=[]`。旧脚本重写的 9 个旧证据先备份仓外再恢复 HEAD 原字节，未重复提交。

像素脚本 `verify-pixels-delta8.mjs` 从不可变 f85ab04 获取旧静态资源；同一 Mock 桥、相同状态散列、1920×1080、DPR1、固定 Date、静态动画下配对。逐 RGB 通道容差 **0**，保留原始变化像素数；另记录批准区域的 selector、前后真实矩形和原因，不将区域内差异改称零差异。11 个检查点结果如下（精确矩形、散列及逐项原始统计见 comparison）：

| 检查点 | 原始变化像素 | 批准外变化像素 | 原因 / 结论 |
| --- | ---: | ---: | --- |
| 首页 | 0 | 0 | PIXEL_IDENTICAL |
| 空工作页 | 513605 | 0 | 流程条与其下 rail/stage/deck 高度重排 |
| 空报告 | 171829 | 0 | 流程条占位、标题与空提示下移 |
| 点动页 | 0 | 0 | PIXEL_IDENTICAL |
| 带形状审核 | 1232061 | 0 | 流程条、原模式栏、轮廓及清单布局 |
| 带形状工作页 | 1426193 | 0 | 流程条、轮廓、工作网格高度变化 |
| 补标编辑器 | 0 | 0 | PIXEL_IDENTICAL |
| 人工微调 | 1425430 | 0 | 顶部流程条使原对位视图高度缩小 |
| 复检 | 1357581 | 0 | 流程条、返回按钮、逐目标处理入口与 rail 重排 |
| 完成报告 | 807964 | 0 | 流程条、最新行/来源/详情入口、未达标行动区 |
| done 审核 | 1250987 | 0 | 只读清单复活与逐行动作、流程条及轮廓 |

本轮没有批准外像素差异需要标 `REVIEW_REQUIRED`；新增流程条引起的原有内容重排是批准变化，不宣称原图逐像素一致。人工真触屏手感仍未验收，不转成自动 PASS。

正式场景截图 8 张（均为 1920×1080）：[审核轮廓](qa-delta8-review-shapes.png)、[复检返回与流程](qa-delta8-recheck.png)、[done 审核](qa-delta8-done-review.png)、[报告行动区](qa-delta8-report-actions.png)、[处理台微调](qa-delta8-bench-adjusting.png)、[点喷后](qa-delta8-bench-sprayed.png)、[达标后](qa-delta8-bench-passed.png)、[详情前后比对](qa-delta8-detail-comparison.png)。另保留 11 张 `qa-delta8-pixel-*.png` 当前视图用于上述对照；基线配对图和过程日志在仓外。

### 复现、证据瘦身与剩余边界

在 `MicroCleaningVision` 下使用指定 venv、已安装的仓外 Playwright 与本机 Edge：

~~~powershell
$python = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
& $python -B -m unittest discover -s test -p 'test*.py' -v
& $python -B -m unittest discover -s webui/docs -p 'test_bridge_delta8.py' -v
node --test webui/docs/test-components-delta5.mjs webui/docs/test-components-delta6.mjs webui/docs/test-components-delta7.mjs webui/docs/test-components-delta8.mjs webui/docs/test-bench-components-delta8.mjs
node --test webui/docs/test-treatment-delta8.mjs
node --test webui/docs/test-editor-delta7.mjs
node webui/docs/verify-gestures-delta7.mjs
node webui/docs/verify-pixels-delta8.mjs
node webui/docs/test-compare-delta8.mjs
~~~

生成 comparison 前须先将完整全量输出写入题定 final 日志；对比脚本要求仓外基线 manifest/inventory/log、像素结果与新闭环结果均存在，并验证原文件保护、historyTrap/PIN、旧全局 CSS/交互令牌/编辑器/微调文件以及面积公式/Jog/HTTP 门禁。重跑截图会改变场景时间与散列，需同步重建 comparison。

提交证据仅包含本节 acceptance、本单 comparison、最终完整全量日志、19 张正式截图及新增测试/验收脚本；崩溃 attempt、旧套件复跑日志、重复截图、基线图与原始基线日志留盘备查，不进提交。自动化均是软件 Mock 证据；真实影像/物理清洗效果、G0 与真实触屏人工操作为 **NOT_PERFORMED**。读档不恢复运行状态。交付为题定一个本地提交，停在 `feat/web-kiosk-ui-delta8` 等人工验收，不合并、不推送、不部署。

Delta 8 最终机器门禁：**pythonComparison=PASS、browserLoop=PASS、editorIntegration=PASS、pixelReview=APPROVED_CHANGE**。实测 `addedFailures=[]`、`removedFailures=[]`，886 个测试 ID 完全相同；392 份范围外文件的原始 SHA256 未变，旧阶段 docs 证据（除本次追加的 acceptance）未改。19 张最终 PNG 的尺寸和 SHA256 已与场景/像素记录逐一核对。人工验收仍为 NOT_PERFORMED，等待用户在本分支验收。

## Delta 9 — 滑动对位子页与触摸滚动审计（2026-11-13）

施工起点为游戏本 `D:\大创\repo-3d` 的干净 `feat/web-kiosk-ui@d832b26ac79076797d9b5dfbc610ce86906887ed`；已从该提交创建 `feat/web-kiosk-ui-delta9`。按本单及续跑裁决实施，范围只有 `webui/` 与 `demo/web_bridge.py`。根/项目 AGENTS、六份长期记忆、进度文件及本文件 Delta 5–8 已阅读核对；按本单白名单不改共享记忆、进度文件或 project_state。没有修改运动关卡、JogController、固件、launcher、PIN、Tk 版，也没有真实相机、串口、电机或泵操作。

### 实现、坐标与覆盖来源

- 新增 `slide-align.js / slide-align.css`。处理台原归零/武装行右侧空位增加「滑动对位」入口，使用绝对定位，不移动原点动盘；原上下左右/对角按键、档位、武装与确认行为保留。`app.js` 在处理台内挂载 `mcv-slide-align`，不注册新路由。背景处理台暂时 inert，顶栏停止仍可用；关闭后重绘原处理台，使用同一位置与目标 history。
- 子页左侧 stage 复用 Delta 8 `targetCropSVG` 的轮廓与残留重建，视窗改为参考点中心的 X/Y 各 ±3 mm；继续明确「面积重建裁切 · 非相机照片」。geometry 坐标与原全景 `1200×800 px ↔ 30×20 mm` 相同；无 geometry 的 stage 沿用原示意椭圆，未从脚本面积倒造真实轮廓。
- X 在 stage 下方、Y 在右侧，图像 X 向右、Y 向下。橙段为 geometry 边界的轴向投影；有 `radius_mm` 时使用记录半径，无 geometry/半径的旧目标使用明确标注的 **±0.15 mm 示意点范围**，不把脚本面积或 UI 椭圆当成实测半径。两轴每 0.5 mm 一格，共 13 个刻度。
- 金色喷点、覆盖圈及到两轴的投影虚线使用同一预览坐标。覆盖半径唯一事实源为桥端 **`SPRAY_COVERAGE_RADIUS_MM = 1.2`**，注释为 Mock 名义足迹、待实测替换；通过状态 `spray_coverage_radius_mm` 下发，前端没有另一份半径常量。标题区和 stage 均显示「喷水覆盖 Ø2.40 mm · 模拟值待实测」。参考点是否在圈内由当前距离与半径比较，清洗是否达标仍取 Delta 8 的原判定，两者在页面分别显示。
- 桥端只有常量与状态字段两处新增。最终比较器对整个桥 AST 作归一化检查：仅去掉这两处后，必须与 d832b26 完全一致。因此脚本轮次、初始偏移、点喷分档、面积/阈值、history、HTTP/令牌、点动与确认实现均保留。

### 预览、松手提交与原人工确认

续跑裁决将「松手即落账」改为 **松手提交、原人工确认后落账**。子页没有第二份执行位置账本；本地数据只是未批准的目标预览。

1. 未武装、未知位置、只读目标、忙碌、停止、参考失效或断线时，轨道和旋钮拒绝输入，原因与处理台点动盘相同。初次进入默认当前轴 X；拖哪条轴就切到哪条，也可按 X/Y 切换旋钮作用轴。
2. 轨道与旋钮采用 Pointer Events、`setPointerCapture`、本地 `touch-action:none`。移动事件收集本地坐标，按 `requestAnimationFrame` 合并，同一帧更新标记 transform、喷点/覆盖圈、投影线与两位小数读数；没有逐帧写 left/top。轨道点按同样指定目标位置，只改变该轴。
3. **整次手势合并为松手时的一条增量请求**，拖动中发往桥的 jog 为 0 条。松手才按原 `steps_per_mm=320` 四舍五入到整步，随后调用原壳 `send('jog', {dx,dy,steps})` 与原确认框。图像 Y 增量在意图层取反后进入原账本。标记终点的量化误差上限为半步，即 0.0015625 mm。
4. 拖动到确认完成期间，状态明确为「待确认」，并同时显示 **账本现值 · 偏移 mm** 与 **预览目标 · 偏移 mm**。新的拖动、点喷、单目标复检与完成出口均禁用，显示「位置未落账」；壳的发送入口也拒绝点喷/复检，不能靠直接触发按钮处理器绕过。
5. 原人工确认取消、超时或拒绝后，预览回读原账本位置，不发送反向补偿。确认完成才将画面与桥账本对齐。失焦、隐藏、pointercancel 和丢失捕获取消未提交拖动；SSE 更新复用同一子页实例，不拆掉捕获节点。
6. 旋钮按解包后的连续角度换算，**一圈 = 0.5 mm**。轨道窗口固定 ±3 mm；旋钮可继续旋转，超出窗口时明确提示，轴标记停在边界，精确目标仍在读数中，stage 按原固定视窗裁切。长增量按桥下发的原单条上限分段，第一段之后保持「待确认」，必须由人按「重新武装并提交下一段」再发原 arm/jog，且该段再次人工确认。撤销剩余预览保留已确认的账本位移，不自动回退、不自动续授权。

点喷与复检仍调用 Delta 8 的 `target.spray / target.recheck`。纯预览不写 history 或判定；人工点喷新增来源「处理台点喷」，单目标复检新增来源「单目标复检」，既有 rounds/report 快照不改写。覆盖圈只是 Mock 名义几何范围，不改变原 ≤0.10 / ≤0.30 mm 点喷分档。

### 真实 Edge 手势与渲染测量

新增 [组件测试](test-components-delta9.mjs) 与 [实际浏览器场景](test-slide-align-delta9.mjs)。浏览器为 headless Edge **157.0.4341.46**，1920×1080、DPR=1、原 Mock HTTP 意图；最终场景 **44.7912 秒、1/1 通过，pageErrors=[]**，12 份生产/测试文件的前后 SHA 一致。

| 验收项 | 实测结果 |
| --- | --- |
| 两轴实际渲染长度 | X **720px**，Y **720px**，相对较长者差 **0%**；stage 同为 720×720px |
| 初次打开、尚未交互的投影 | X 标记 414px，Y 标记 324px，对应 T3 初始 +0.45 / −0.30 mm |
| X 固定距离拖动 | 120px = 1mm；24 次输入/逐 rAF 采样，每帧应走 5px，最大跳变 5px；预览终点误差 **0mm** |
| Y 固定距离拖动 | 90px = 0.75mm；24 次输入/逐 rAF 采样，每帧应走 3.75px，最大跳变 3.75px；预览终点误差 **0mm** |
| 同帧与布局 | 喷点/覆盖圈同组坐标、读数与另一轴不变性逐帧核对；轨道矩形与页面 scroll 均保持不变 |
| 真实触摸取消 | CDP Touch 输入等待实际 pointermove 收讫后采 rAF，并记录 coalesced 坐标；命令端点误差约 **1.44e-15mm**，确认取消后回到账本，未反向移动 |
| 旋钮一圈 | 实际鼠标旋转 360°，当前轴位移 **0.5mm**，确认后账本一致 |
| 未武装与未决状态 | 轨道/旋钮拒绝；未决时新拖动/点喷/复检被拒，原因可见；直接调用壳发送入口亦不产生请求 |
| 超原单条上限 | 实际鼠标 126 圈、1008 次 move，63mm = 20160 步；意图严格为 **arm → jog 20000 → confirm → arm → jog 160 → confirm**；中间停等，无自动续提交流程 |
| 开关、点喷与记录 | 关闭回 treatment 路由且位置保持；点喷新增正确来源，单目标复检与达标呈现通过，rounds/report 深等保持 |
| 右栏三键可见 | 点喷/复检底边 899.58px，完成键底边 963.58px，均在 1080px 视口内，按钮高度至少 44px |

正式五图均为原尺寸 1920×1080，未重采样，已目视检查：[处理台入口](qa-delta9-treatment.png)、[子页初始态](qa-delta9-slide-initial.png)、[拖动中待确认](qa-delta9-slide-dragging.png)、[点喷后](qa-delta9-slide-sprayed.png)、[覆盖内且目标达标](qa-delta9-slide-covered-passed.png)。截图保留生产动效：无确认请求时先等待确认遮罩移除，再等待 850ms；处理台图另断言没有 mcv-confirm，避免把退场动画当成正式静态图。

### 全视图触摸滚动审计

[新增审计脚本](test-touch-scroll-delta9.mjs) 在真实 Edge 中逐个渲染 home、work、review、recheck、report、jog、人工微调、annotation、treatment 和滑动子页，并补微调确认态、日志抽屉与原确认弹窗。每种状态检查 1920×1080 与 1024×600，共 **26 个检查点、214 次候选元素检查，violations=[]、pageErrors=[]**，耗时 28.873 秒。22 份源码/测试文件审计前后 SHA 一致。

候选枚举使用真实 computed overflow auto/scroll 或 scroll 尺寸超界；实际横/纵溢出逐轴要求对应 pan。对于没有当前溢出的声明式容器，要求至少允许一个原生 pan 方向，避免将 overflow-x:auto 连带计算出的 overflow-y:auto 错认成纵向用途。负控验证双轴溢出 + touch:none 会被检出；无溢出 touch:none 也失败，而无溢出 pan-x 正控通过。另保存到最近滚动容器为止的祖先策略供诊断，不把容器外的壳 touch:none 误当成否决。

精确豁免与理由如下，普通 dialog、工具栏、子页 body/sidebar 不在豁免内：

| 豁免面 | 测试选择器 | 理由 |
| --- | --- | --- |
| 补标画布及绘图承载区 | `mcv-annotation .annotation-viewport` 及绘图子节点 | JS 接管绘制、平移和缩放 |
| 全景图平面及绘制内容 | `.panorama-plane` 及图层子节点 | JS 图面交互与裁切，不承担原生滚动 |
| 本单两轴轨道 | `mcv-slide-align .slide-axis-track[data-axis]` 及标记 | Pointer Capture 接管局部拖动 |
| 本单旋钮 | `mcv-slide-align .slide-knob` 及其内部节点 | JS 连续角度输入，原生 pan 会中断旋转 |
| 模态遮罩本身 | `#modal > .overlay`，**不含其 dialog 子节点** | 遮罩阻挡背景，无原生滚动用途；dialog 单独受审计 |

实际发现并修复 **1 处**触摸 opt-in 漏项：报告页 `.d8-report-target-section` 在 1024×600 下 clientWidth=1002、scrollWidth=1012，横向溢出 10px，原 `pan-y` 不允许横向滑动。仅在新增样式末尾补 **`touch-action:pan-x pan-y`**，保留表格尺寸与原滚动布局；旧 styles.css/delta8.css 不改。审计另发现子页监听器变量与 HTMLElement.hidden 内建属性冲突，已改为 visibilityListener；最终页面异常清零。早期驱动失败、异常场景和未完整绑定源码的结果留仓外，不计作正式 PASS。

### 零容差像素结果与待复核项

[像素脚本](verify-pixels-delta9.mjs) 从固定 d832b26 的 Git tree 取得全部 **17 份**既有前端 JS/CSS/HTML；同一 Mock 桥状态、固定 Date、禁动画、1920×1080/DPR1 配对 13 个检查点，前后源码 SHA 相同、pageErrors=[]。RGB 通道容差始终为 **0**。唯一批准图像区域是处理台新增入口按钮的实际矩形，不扩大区域吞掉其他变化；新增子页无旧页对照。

| 检查点 | 原始变化像素 | 批准外像素 | 批准外最大通道差 | 结论 |
| --- | ---: | ---: | ---: | --- |
| 首页、空工作页、空报告、jog、带形状审核、带目标工作页、annotation、微调 align、recheck、done 审核（10 屏） | 各 0 | 各 0 | 各 0 | PIXEL_IDENTICAL |
| 处理台 | 4388 | 0 | 0 | APPROVED_CHANGE，仅入口按钮 |
| 微调 confirm | 89 | 89 | 2 | **REVIEW_REQUIRED** |
| 完成报告 | 141 | 141 | 2 | **REVIEW_REQUIRED** |

微调确认页的 DOM 几何/字体/配色/边框/文案完全相同；报告页仅审计批准补开的目标表 touch-action 不同，几何/字体/配色/边框相同。230 个批准外像素集中在模式栏、确认卡与报告卡圆角附近，通道差 1–2；尚不能据此确定成因，不能当成零差异。微调 align 与 report 的独立 baseline→baseline 控制均为 0 像素，只用于诊断，不替代主配对。严格像素脚本因此保留退出码 1 和 REVIEW_REQUIRED，交由验收方复核。

完整原始配对、控制、差分图与 DOM 在仓外 `D:\大创\delta9-evidence\pixels-delta9-2026-11-13T07-34-33-778Z`；逐项矩形、SHA、像素统计进入本单 comparison。首轮像素采集中途源码改变，已按源码保护判作无效尝试，未采用为正式验收。

### 基线来源与回归证据纪律

沿用本次开工已完成的正确基线，**未按续跑重跑基线**：在 `repo-3d\MicroCleaningVision`、指定 venv、`-B -m unittest discover -s test -p 'test*.py' -v`、PYTHONUTF8=1、stdout/stderr 分别 PIPE 下完整执行 **886 项 / 284.127 秒 / 6 failures + 1 error**。基线原始日志 SHA256 为 `50f7370987b62c3555b6c8237df7b78f59e2dce253530d75cf7025248db3b8c4`；日志、独立 ID 清单与源码 manifest 位于仓外 delta9-evidence 的 `baseline-gaming-delta9.log / baseline-inventory-correct.json / baseline-source-correct.json`。开工两次无效尝试（首轮捕获路径错误、第二轮误在 wt-web-kiosk 跑 865 项）单独保留/注明，未混入此基线。

Delta 5–8 既有真实浏览器回归已按原断言完成：处理台 Delta 8 **1/1、51.094 秒**，Delta 7 编辑器完整集成 **1/1、61.437 秒**，独立 Delta 5/6/7 手势回归 **16.250 秒、exit0**。编辑器没有内部调用独立手势脚本，两者均实际执行。重跑前备份并核验 393 份旧 docs，过程中重写的 16 份证据另存仓外，再 finally 原字节恢复；最终 393 份与基线 SHA 再核验，失败项为空。未修改或放宽任何旧测试。

### 最终同集结果、复现与交付边界

| 集合 | 实际结果 |
| --- | --- |
| 开工有效基线（续跑未重跑） | 886 项，284.127 秒，6 failures / 1 error / 0 skipped |
| 最终独占全量 | **886 项，257.360 秒，6 failures / 1 error / 0 skipped**，完整摘要，未出现原生崩溃 |
| Delta 5/6/7/8/9 Node 组件联合 | **64/64**，含本单新增 7 项 |
| Delta 7 桥/几何 Python | **25/25** |
| Delta 8 桥 Python | **12/12** |
| 新滑动子页实际浏览器 | **1/1**，44.7912 秒，pageErrors=[] |
| 新触摸审计 | **26 检查点 / 214 元素检查**，violations=[]、pageErrors=[] |

[test-comparison-delta9.json](test-comparison-delta9.json) 与 [最终全量原始日志](full-tests-gaming-delta9-final.log) 给出 **pythonComparison=PASS、addedFailures=[]、removedFailures=[]、missingTests=[]、addedTests=[]**，886 个测试 ID 逐项一致。原 6 failures/1 error（含 archive 两个 subTest）的标题逐项保持，没有修改 Tk 测试或夹具来凑全绿。392 份白名单外文件、393 份旧 docs、既有样式/令牌/编辑器/微调/形状渲染/点动组件原字节、historyTrap/PIN 原代码块、桥端整体 AST 保护均通过。最终全量的生产源码 SHA 与最终 QA/比较时的生产源码一致。

在 `MicroCleaningVision` 下复现本单专项与改后全量（浏览器 QA 结束后再独占执行全量）：

~~~powershell
$env:MCV_QA_PYTHON = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
node --test webui/docs/test-components-delta5.mjs webui/docs/test-components-delta6.mjs webui/docs/test-components-delta7.mjs webui/docs/test-components-delta8.mjs webui/docs/test-bench-components-delta8.mjs webui/docs/test-components-delta9.mjs
node --test webui/docs/test-slide-align-delta9.mjs
node --test webui/docs/test-touch-scroll-delta9.mjs
node webui/docs/verify-pixels-delta9.mjs
node webui/docs/test-compare-delta9.mjs --full
node webui/docs/test-compare-delta9.mjs
~~~

比较器绑定固定 d832b26 开工清单，在题定单一提交前生成最终比较；`--full` 是改后全量，不执行基线。`--reuse-checks` 仅允许文档/完整性收尾时复用**生产源码 SHA 完全相同**且日志 SHA 已核对的通过结果，不在源码变更后复用。旧浏览器脚本会重写历史 docs，复跑前须先按固定清单备份、保留本轮重写副本、最后恢复原字节；本单已完成此步骤。新 QA 会更新五张正式图与仓外场景/像素结果，重跑后须同步最终 comparison，不把不同轮次的图片/源码 SHA 混用。

提交证据只有本节 acceptance、本单 comparison、最终全量日志、五张正式 PNG 与新增测试/验收脚本；基线、失败尝试、组件/专项过程日志、像素配对/控制/差分、旧证据备份与本轮重写副本留在仓外 `D:\大创\delta9-evidence`，不进入提交。comparison 内保留其 SHA、精确数值与路径。源码之外没有部署副本改动。

最终全量日志保留原始字节与运行器空白；仅暂存该日志时使用命令级 `core.autocrlf=false`，不修改任何持久 Git 配置。提交前核对索引中日志的 SHA256 与 comparison 完全一致，避免换行转换破坏原始证据；源码与文档仍按仓库原换行规则暂存。

最终机器结果为 **pythonComparison=PASS、slideInteraction=PASS、touchScrollAudit=PASS、legacyRegressions=PASS、pixelReview=REVIEW_REQUIRED**。待验收方复核的具体视觉事项是上述微调确认页 89 像素与报告页 141 像素；不放宽容差、不宣称严格像素全绿。真实触屏手感、实测喷水足迹/物理定位与真实清洗效果均为 **NOT_PERFORMED**。按题定信息创建一个本地提交后停在 `feat/web-kiosk-ui-delta9` 等验收，不合并、不推送、不部署、不操作真实硬件。


## Delta 9.1 — 双指同滑、用户提交与点喷刷新（2026-11-13）

施工起点为游戏本 `D:\大创\repo-3d` 的干净 `feat/web-kiosk-ui@7ae8fe871574a3de57b43db1fe1a61700474868b`，工作分支 `feat/web-kiosk-ui-delta91`。开工已阅读根/项目 AGENTS、六份项目记忆及 Delta 8/9 和续跑裁决；按本单白名单不改公共记忆、进度文件或 project_state。原范围为 `webui/` 与 `demo/web_bridge.py`；用户续跑明确增加 `demo/jog_panel.py / demo/manual_jog.py` 两份最小兼容接口扩展。未改其他核心、运动关卡、固件、launcher、PIN 或 Tk 页面，未连接或操作真实硬件。所有处理数据仍为 **MOCK / synthetic_ui_scenario / physical_effect_verified=false**。

### 三修与预览/账本边界

1. **双指独立**：`SlideAlign.drags` 按 pointerId 保存手势，每轴最多一个指针，X/Y 可并发；旋钮独占单指针。松开一轴只释放该轴捕获，另一轴继续；pointercancel/lost capture 只恢复该手势开始时的轴预览，不抹掉另一轴。仍按 rAF 更新两轴标记、喷点/覆盖圈、投影与读数，不拆掉捕获节点，不逐帧写 left/top。
2. **用户提交**：拖动、点按轨道和旋钮只累积预览，松手不发 jog、不出现原确认框。右栏「确认移动」在零增量时禁用；点击后才把两轴累计增量同时量化到整步，合成一条原 jog 请求。未提交时为「待提交」，提交后为「待确认」；账本现值与预览目标继续并列。有任何未落账预览时，点喷/复检、关闭和导航均被拦截并显示原因，壳发送入口同样拒绝。已提交时拒绝新手势。
3. **撤销**：未提交的「撤销」直接回读账本，没有运动请求；原确认取消、拒绝或超时也回读账本。长增量按每轴上限分段，已完成段先与两轴账本同时核对，余段仍待确认；只有点击「重新武装并提交下一段」才发下一组 arm/jog。撤销余段保留已确认位移，不自动反向或续授权。
4. **喷后刷新**：按最新 history/latest 身份重建 stage 的证据 SVG 子节点，连同 residual ratio、cut-x、轮廓判定色一并更新，保留原喷点/投影和轨道节点。右栏新增残留面积、清洗率、来源、明确成功提示；壳的拒绝/网络错误同时进入子页持久反馈。结果放在动作按钮上方，1080p 内可直接看到；点喷、复检与完成按钮仍可见。喷水本身不改变位置，故偏差读数按当前账本重绘后仍可能保持不变，不能把偏差不变解释成喷水未执行。

### 获批的最小每轴步数接口

- `JogIntent.axis_steps: tuple[int,int] | None = None` 是两个轴的**非负步数幅值**；方向仍用原 dx/dy。None 完全保留「方向 + 共用 steps」；旧 sink 调用不增加关键字参数，旧调用点、Tk 代码和旧测试均未改。
- 非 None 必须为长度 2 的不可变 tuple，元素为非 bool 的非负整数，非零步数必须与非零方向对应，且 `max(axis_steps) == steps`。`JogController.jog(..., *, axis_steps=None)` 在原武装消费之后校验新字段；无效值拒绝并保持一次性武装语义。原 `steps > MAX_PULSE_STEPS` 条件、确认回调、资源锁、执行器和 finally 均保留，因 steps 为最大轴数，原上限仍约束每轴。
- Mock 桥仅为 active treatment 且无原人工微调上下文的请求接受 JSON `axis_steps: [x,y]`，转换为 tuple 后进入同一 sink。其他旧 jog 不带此字段。原确认框使用原 `plan_display_lines`，从实际 MOVEXY 展示两轴方向、步数、毫米和账本前后值，没有另造确认框。
- 指定实例 **图像 X −0.40 mm / Y +0.30 mm → 128 / 96 步**，请求为 `dx=-1, dy=-1, steps=128, axis_steps=[128,96]`；图像 Y 在意图层取反。真实 Edge 意图严格为 **arm → jog → confirm**；确认前账本 `(0,0)`，确认后 `(-128,-96)`，两轴分别对齐。原确认行实际显示「X 轴反向 128 步（≈0.40 mm）」与「Y 轴反向 96 步（≈0.30 mm）」。
- 比较器从固定基线完整 AST 构造上述唯一批准增量，再要求三份模块完整相等；不通过跳过整个方法放行变更。PASS 表示原授权/确认/上限/执行代码保持，不是物理运动验收。

### 点喷“无效果”的复现与定位

在未改生产源码的旧版上，按两条真实 HTTP/Edge 路径取证：直接点喷，T3 残留 **122 → 109.8**；随后旧版逐轴对位、原确认落账后点喷，残留 **109.8 → 32.94**。两次都新增来源「处理台点喷」，宽度确实随残留变化，因此**本机未复现桥端没有执行，也不能将根因写成子页一直持有打开时旧快照**。

可稳定复现的反馈缺口是：子页没有残留面积/清洗率/本次操作结果，未跨达标阈值时右栏喷前喷后文案完全相同；原 SVG 更新只同步 width 与 residual ratio，`data-cut-x` 仍停在旧值，未完整同步证据呈现。更远档只减少10%，配合小目标与不变文案，用户无法可靠判断操作是否生效。旧状态与逐项数据保留在仓外 `reproduction-old.json`，未把旧请求成功改写成失败。

最终场景用新提交时机覆盖同两条路径：直接点喷 **122 → 109.8（47.7142857%）**；X −0.40 / Y +0.30 合成确认后偏差 **0.05 mm**，点喷 **109.8 → 32.94（84.3142857%）**。逐次断言 stage 实际 PNG 有变化、width/ratio/cut 与原 `targetCropSVG` 重算一致、数值/判定/来源立即刷新、history 恰好增加一条；关闭子页后处理台最新图与读数一致。额外复检来源为「单目标复检」，再次近喷 **32.94 → 9.882（95.2942857%，达标）**。故意请求另一个目标触发原 HTTP 拒绝，原因「请先进入这个目标的处理台」在子页可视区域内可见，history 不变。原 rounds/report 深等不变，点喷分档与 PASS_RATE 未改。

### 自有测试断言的修订清单

- `test-components-delta9.mjs` 原分段测试由“单轴方向 + 数量”改为向量及每轴截断；余段和取消断言改用两轴目标/expected，同时保留每段独立 arm/确认。新增双指同时更新、松一指另一指继续、单指取消只恢复本轴、仅显式提交发送128/96、两轴分别超限后的160/480余量、撤销余段不逆向等断言。最终本文件 **12/12**；原门禁、geometry、旋钮角度、壳发送拦截仍保留。
- 旧 `test-slide-align-delta9.mjs` 入口转发到新规范场景，避免旧“松手自动提交”断言继续与获批行为冲突。新 `test-slide-align-delta91.mjs` 将松手后“已发 jog/待确认”改为“0请求/无确认框/待提交”，将一圈旋钮和126圈长增量的发令检查推迟到点击确认移动；之后原 arm/jog/confirm 纪律保持。
- 新场景增加真实 CDP 两触点、共享24个运动帧、两轴同时运动时间窗、各轴端点误差≤0.02 mm；部分抬X后，Y保持原 pointerId 继续移动，不允许用新 pointerdown 冒充连续拖动。该 Edge 的部分 touchEnd 传要结束的 X 点，事件轨迹明确验证 X pointerup 与原 Y 延续。
- 新场景强化了两条点喷路径：原始 stage 像素变化、SVG几何重算、读数、history、处理台一致性、成功/拒绝提示在1080p可视范围内；提示按实际下一rAF采样。正式截图先等确认罩和临时 toast 退出，保留生产动效。
- 新 `test_jog_axes_delta91.py` **10/10** 覆盖128/96单条/一次确认/双轴账本、取消零串口写入、无回调不自批、20000/19999边界、任意轴超限拒绝、畸形字段消耗武装、未知位置/标定门禁和旧 sink 调用兼容。原 `test_manual_jog.py` **25/25**，文件原字节未改。
- 新触摸审计复用 Delta 9 的精确豁免和方向规则，增加子页待提交/待确认各两视口，最终 **30个检查点**。Delta 5/6/7/8 的所有套件原字节保留，由带备份恢复的顺序运行器复跑，不修改旧断言。

### 真实浏览器、正式截图与严格像素

Edge **157.0.4341.46**，headless，1920×1080、DPR1，业务全部来自本机 Mock 意图。最终滑动场景 **1/1，pageErrors=[]**。双指24帧的 X 端点误差 **0 mm**，Y **1.7763568394002505e-15 mm**；两个轴的实际 pointermove 时间窗完全一致，重叠 **2447.900000035763 ms**。不是先后两次单轴输入。长旋钮仍实际输入126圈/1008次move，63mm对应 **20000 + 160** 步，两组 arm/jog/confirm，中途不自动续授权。

三张正式图均为原始1920×1080 PNG，已目视检查：[双指拖动态](qa-delta91-slide-dual-drag.png)、[待提交态](qa-delta91-slide-pending.png)、[点喷后刷新态](qa-delta91-slide-sprayed.png)。结果和拒绝提示直接可见；点喷/复检底边不超过976.54px，完成键不超过1040.54px，触摸按钮至少44px。

像素对照固定 **7ae8fe8** 的全部旧 root JS/CSS/HTML，业务状态、时间、视口和DPR相同；既有13检查点**无批准变化区域，逐RGB容差为0**，新增子页不做旧页对照。初轮复用页面的surface采样出现圆角/按钮边缘微差；随后同资产 baseline→baseline 也出现50像素差异，证明该采样流程自身不重复，不能将它直接归因为产品回归或任意挑一对相同图宣称通过。

最终采样对基线/当前对称使用原字节资源路由，每次新页面，先观察初始 HTTP/SSE 两次 accept 完成，再导航；等待字体、图片、数字滚动和活动动画稳定后双rAF，使用 **CDP Page.captureScreenshot / fromSurface=false 的原始视口PNG**。没有重采样、图像改写、通道阈值放宽或扩大遮罩。主配对预先固定，另做关键检查点双方自身重复性控制，控制也必须0；所有失败配对和诊断标为仓外非正式证据保留。

**像素最终结果：13/13主配对均PIXEL_IDENTICAL，原始变化像素/批准外像素/最大通道差全部为0；点动、微调align、微调confirm、报告、处理台5个检查点的基线/当前双方重复性控制共10组也全部为0。19份旧静态资源均绑定固定Git版本，47次渲染的初始状态/字体/动画就绪条件均核验通过。** 精确逐项原始统计、DOM绘制属性、初始accept时序、来源SHA和所有控制图散列见 comparison 与仓外像素记录。

### 基线、最终同集与交付

开工全量只执行一次，本次续跑**没有重跑基线**。位置固定为本项目，指定venv，`-B -m unittest discover -s test -p 'test*.py' -v`，PYTHONUTF8=1，stdout/stderr 分别PIPE捕获原始字节：**886项 / 291.780秒 / 6 failures + 1 error**。SHA256为 `6fc8ff120725005cabb4b347c42ee4aeb3f1a8cc4602c6731aae298b67838f1a`；原日志、失败集、886个ID与开工源码manifest在仓外 `D:\大创\delta91-evidence`。

| 验证集合 | 最终实测 |
| --- | --- |
| 改后独占全量 | 886项 / 288.738秒 / 6 failures + 1 error / 0 skipped；完整摘要，无原生崩溃 |
| Python同集对照 | PASS；addedFailures=[]、removedFailures=[]、missingTests=[]、addedTests=[]，886个ID逐项相同 |
| Delta 5/6/7/8/9 组件联合 | 69/69（原5–8的57项 + 修订/新增9的12项） |
| Delta 7桥/几何、Delta 8桥 | 25/25、12/12，旧套件原字节未改 |
| 每轴步数专项 | 10/10；原点动核心25/25 |
| 新滑动子页实际浏览器 | 1/1，pageErrors=[] |
| 触摸滚动审计 | 30个检查点 / 298次候选元素检查，violations=[]、pageErrors=[] |
| 旧浏览器回归与证据恢复 | 处理台1/1（51.714秒）、编辑器1/1（64.926秒）、独立5/6/7手势exit0（16.456秒）；406份旧docs恢复核验通过，16份重写副本保留仓外，failures=[] |

[test-comparison-delta91.json](test-comparison-delta91.json) 与 [最终全量原始日志](full-tests-gaming-delta91-final.log) 是最终机器对照。最终实测390份范围外文件、403份旧docs证据原字节不变，原historyTrap/PIN片段和三份核心/桥模块的精确AST增量保护通过；生产源SHA与最终全量、场景、触摸、像素和旧回归一致。旧docs重写副本先留仓外，再finally原字节恢复并核验。原失败/错误不靠修改Tk测试、夹具或扩大豁免掩盖。

复现（工作目录 `MicroCleaningVision`，浏览器场景完成后再独占跑全量）：

~~~powershell
$env:MCV_QA_PYTHON = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
node --test webui/docs/test-slide-align-delta91.mjs
node --test webui/docs/test-touch-scroll-delta91.mjs
node webui/docs/verify-pixels-delta91.mjs
node webui/docs/run-legacy-delta91.mjs
node webui/docs/test-compare-delta91.mjs --full
node webui/docs/test-compare-delta91.mjs
~~~

最终comparison在HEAD仍为7ae8fe8、本轮待提交改动已完成时生成，随后才创建题定单一提交；专项可独立重跑，重跑正式截图后须重新绑定证据。比较器同时运行原5–8及修订9的组件、原7/8桥和新每轴专项；`--reuse-checks`只允许同生产SHA且日志SHA一致的文档/完整性收尾。最终全量日志保留原始字节，只在暂存该日志时用命令级 `core.autocrlf=false`，不改持久Git配置；索引日志SHA必须与comparison一致。

提交证据限定为本节acceptance、comparison、最终全量日志、三张正式PNG和新增/修订验收脚本；原始基线、失败/中间尝试、专项日志、旧docs备份/重写副本、所有像素配对/控制/差分留仓外。首轮场景通过后发现侧栏结果不够显眼，已调整并重新绑定源码截图；其间QA的top/y属性误用、提示读于rAF前等失败亦保留，不作为正式PASS。另将通用QA辅助器产生的21个本轮运行目录、176份原始产物移到仓外runtime-output；逐文件SHA核验通过，原路径→仓外路径清单在runtime-output-relocation.json。首轮改后全量进程壁钟253.422秒时发生Tk原生Tcl_AsyncDelete崩溃，无完整摘要，原始退出码/日志/SHA保留，未计为PASS；随后按原命令重跑，未改测试、顺序、Tk或GC。没有部署副本改动。

最终机器门禁：pythonComparison=PASS、slideInteraction=PASS、touchScrollAudit=PASS、legacyRegressions=PASS、pixelReview=PASS。真实人工触屏手感、实际喷洗足迹/清洁效果、物理定位仍为 **NOT_PERFORMED**。按题定消息创建一个本地提交后，停在 `feat/web-kiosk-ui-delta91` 干净工作树等验收，不合并、不推送、不部署。

## Delta 10 — §0 首跑与盘点记录，§2.2 停点待裁决（2026-11-13）

**状态：STOPPED_PENDING_DECISION；本节是开工盘点与停点记录，不是 Delta 10 功能验收通过。**

开工仓库 `D:\大创\repo-3d`，工作树干净，`feat/web-kiosk-ui@180ee22819ac50a568213d95d0322efc99a2fb1e`。已从该尖端建立 `feat/web-kiosk-ui-delta10`，HEAD 未改变。本轮完整读取根/项目 AGENTS、六份项目记忆，并核对相关源码、历史验收和测试。主线程判断与独立子代理盘点已经交叉核对；按本单硬边界未改公共记忆、进度文件、project_state 或点动核。

### §0 改前全量：完整首跑与捕获限制

- 命令：`D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe -B -m unittest discover -s test -p test*.py -v`。
- cwd：`D:\大创\repo-3d\MicroCleaningVision`。完整首跑使用 PowerShell 字符流重定向，未显式设置 PYTHONUTF8，中文 traceback 路径出现乱码；保存的流字节不能宣称为 Python 原始 UTF-8 输出。
- 完整首跑结果：**886 项 / 262.685 秒 / 6 failures + 1 error / 0 skipped**，退出码 `1`。状态为 **COMPLETE_WITH_CAPTURE_LIMITATION**；原有失败仍为失败，没有改测试、顺序、Tk 或 GC 来凑全绿。后续两次严格字节捕获均原生崩溃，故严格捕获的完整基线尚未取得，不能把 §0 全门禁写作 PASS。
- 与 `test-comparison-delta91.json` 的 `inventory.final` 独立对照：**886 个发现 ID 按顺序全等**、发现错误 0、missingTests=[]、addedTests=[]。不是从 verbose 日志猜测测试清单。
- 失败/错误标题（含 archive 两条 subTest）与 Delta 9.1 的 `final.failureSet` 逐项全等：**addedFailures=[]、removedFailures=[]**。这表示改前基线与上一版相同，**不代表尚未执行的改后验收**。
- 两次字节捕获重试及最终核对中，`850` 份 Git 跟踪文件 SHA256 全等，changed=[]；首跑与重试间 Git 工作树均干净。首跑没有单独持久化其前后哈希，不伪称持有该证据。首跑 stderr 保存文件 SHA256：`f2fd35de914fd86f4d95dc18feb791e8f239de7ac708c5ebc65bfb28a070da96`；流文件、独立清单、源码哈希与重试元数据均在仓外 `D:\大创\delta10-evidence`，以 `baseline-results.json` 为本轮事实索引。

保持的七条失败/错误标题：

- `ERROR: test_connect_only_page_disabled (test_jog_panel.JogPageTkTests.test_connect_only_page_disabled)`
- `FAIL: test_explicit_legacy_options_and_three_view_layout_at_minimum_size (test_coverage_panel.CoveragePanelTests.test_explicit_legacy_options_and_three_view_layout_at_minimum_size)`
- `FAIL: test_mock_page_arms_and_jogs_to_320 (test_jog_panel.JogPageTkTests.test_mock_page_arms_and_jogs_to_320)`
- `FAIL: test_own_tk_key_events_repeat_stop_and_close (test_stepper_jog.TkTests.test_own_tk_key_events_repeat_stop_and_close)`
- `FAIL: test_real_tk_archive_success_failure_and_controls_remain_visible (test_archive_lifecycle.ArchiveLifecycleTests.test_real_tk_archive_success_failure_and_controls_remain_visible) (fail=False)`
- `FAIL: test_real_tk_archive_success_failure_and_controls_remain_visible (test_archive_lifecycle.ArchiveLifecycleTests.test_real_tk_archive_success_failure_and_controls_remain_visible) (fail=True)`
- `FAIL: test_real_tk_user_must_confirm_and_footer_stays_visible (test_data_retention.RetentionTests.test_real_tk_user_must_confirm_and_footer_stays_visible)`

过程尝试全部保留：首跑 verbose 只抽取到 873 个 ID，其 `baseline-comparison.json` 字段提取不完整，不能作为正式比较结论；主线程后来以独立 discovery 清单补齐并验证了 886 个 ID。第二次按 `PYTHONUTF8=1`、双 PIPE 原始字节重采，发生 `Tcl_AsyncDelete: async handler deleted by the wrong thread`，没有完整摘要，保存在 `attempt-2-native-crash/`，标记 INCOMPLETE；初版捕获器未在解析前持久化子进程退出码，该退出码 UNKNOWN，外层解析器退出 1。第三次按原命令重试，也无完整摘要并出现同类原生崩溃，退出码 **2147483651**，251.390 秒，元数据/原始双流保存在 `baseline-attempt-20261113-203113/`。两次重采都不计 PASS；不通过改变 Tk、GC、旧测试或顺序消除崩溃，本轮停止继续重试。

### §0 点击移动盘点（撤除尚未开始）

检索口径：检查整个项目的 JS/HTML 与 Python 运行源码，搜索 `mcv-jog-pad`、`data-action="jog"`、`createStepRepeater`、`JogIntent`、`intent_for_direction`、`Button`、`press_direction`，再沿事件分派与 sink/controller 调用确认是否能提出运动。旧测试和文档中的历史描述单独核实，不能据此虚构存活控件。核对清单如下：

| 页面/位置 | 控件及触发方式 | 实际调用 | 结论 |
| --- | --- | --- | --- |
| 单目标处理台 `treatment.js` 的 `#treatment-pad` | 8 方向按钮，点击及按住重复 | `components.js:23` → `app.js` pointer/repeater → `jogStep` → `send('jog')` → `Bridge.submit` → `_jog` → sink/controller | 在指定撤除范围，尚未撤 |
| 主流程人工微调 `adjust.js` 的 `#adjust-pad` | 8 方向按钮，点击及按住重复；粗/细步长选择 | 同一组件/分派，选用 adjustment sink；确认修正再更新主账本 | 在指定撤除范围，尚未撤；有下述无目标功能停点 |
| 独立手动点动页 `pages.js:34-43`，注册 `#jog`（`:112`） | 8 方向真实点动按钮；点击请求移动 | 同一 `mcv-jog-pad` → `jogStep`（独立 gear）→ 既有 jog 安全链 | 额外实际入口，不能漏盘；若撤，须纳入改动页面与新像素基线 |
| 组件展示 `pages.js:93` | 3 个方向盘样例，包含禁用样例 | `demo:true` → `data-action="demo"` → 本地演示反馈 | 不提出 jog、不移动账本；若要求连样例外观也撤，组件展示页亦须纳入新像素基线 |
| `demo/stepper_jog.py:323-358` | 启用按钮及键盘 WASD | 启用仅 arm，移动由 KeyPress 触发 | 没有点击方向移动按钮，不按点击移动控件误删 |
| `demo/jog_panel.py`、`demo/manual_jog.py` | 无头意图/适配层与 controller | JogIntent → sink → controller | 不是 UI 控件；无需为本次盘点改核 |
| 旧 Tk 工作台 `station_window.py:354` | 当前仅 cover/detection/review/monitor/results 五页 | 未装配旧 Tk 点动页 | 不把旧 `test_jog_panel` 对缺失页面的期望当成现存按钮 |

滑动轴点击/拖动与旋钮仅修改本地预览，不是旧八方向点击挪步入口；旋钮本单明确要求撤除，但尚未施工。确认移动/原人工确认、停止、人工归零（重记参考）按各自语义核对，不作为方向点动按钮误删。完整原始盘点留在仓外 `inventory.md`。

### 已触发的停点与待裁决边界

1. **§2.2：扫描前、无污渍编号的平台微调没有替代去处。** `web_bridge.py:409-433` 的 `_adjust_enter` 明确接受 idle/live 等阶段，target_id 可以为 None；`adjust.js:30` 显示“当前无选中目标 · 可先建立参考点”。`test_web_bridge.py:206-235` 的既有用例在未扫描状态移动、确认修正并回到 idle。删除该页点动后，§1/§2 所要求的“仅带污渍编号进入同一微调页”无法覆盖这个既有功能。不能编造污渍编号、静默删功能或擅自加无目标例外。**按施工单停点，等待裁决。** 建议明确允许独立的无目标滑动平台微调模式，或明确批准取消这项旧能力。
2. **§2 全部撤除与 §5 像素分类：独立 #jog 页还未被列为改动页面。** 它确有能发 jog 的按钮，Delta 9.1 像素集也包含 jog；按“全部点击点动撤除”修改它，会使其不能按未改页面零差异验收。需要明确把 #jog 纳入本单改动页面并生成新基线，或明确豁免它；不能保留隐藏/禁用的真实 jog 控件却报告全撤。Gallery 方向盘样例是否也要撤，须以“实际运动控件”与“示例外观”的明确口径处理。
3. **§4 五动作适用范围：整个 Web 界面与单污渍人工处理不是同一业务范围。** 现有 `app.js:98-104` 通过 `/api/intents` 提交页面动作；`web_bridge.py:852-1052` 接受相机/扫描/审核/脚本清洗/复洗/确认/停止/维护等动作，例如 camera.open、detect、clean、recheck.rewash、confirm、stop。这些不是所列五个动作中的任何一个。若五动作约束全 Web，则 §5 主流程功能无法保留；若仅约束单污渍人工处理，需明确保留原主流程接口。建议五动作限定后者，并将移动的 arm/confirm 定义为同一个提交移动动作内、受令牌约束的分阶段契约；具体名称/字段仍待范围裁决后实现和契约测试，当前没有创建空壳接口文档或后门端点。

上述问题已向用户发出三项裁决请求。等待期间只做 §0 取证及本节记录，没有实施后续生产改动。尚未发现完成 Web 方向盘撤除必须改点动核的证据；不以推测扩大文件范围。

### §6 当前验收结果与代码量

| 验收项 | 当前结果 |
| --- | --- |
| 改前全量与 Delta 9.1 同集、失败标题一致 | 首跑 886 项/6F+1E、失败标题一致；独立 886 ID 全等。COMPLETE_WITH_CAPTURE_LIMITATION，严格字节捕获完整基线尚未取得；改后全量 NOT_PERFORMED |
| 新增/修订组件联合测试 | NOT_PERFORMED，未开始功能施工 |
| 点击移动全部盘点 | COMPLETE；逐项撤除及撤后全仓检索 NOT_PERFORMED |
| Edge CDP 鼠标双击/触摸双点/单击不跳页 | NOT_PERFORMED |
| 五动作契约与离开/重进/刷新/重启恢复 | NOT_PERFORMED |
| 新版全页面防滑审计与像素验收 | NOT_PERFORMED；不能沿用旧版 PASS 冒充本单验收 |
| 实物定位、喷水、清洁效果、人工触屏手感 | NOT_PERFORMED |

本轮仓库改动仅续写 `webui/docs/acceptance.md`：**生产代码 0 行，测试代码 0 行，文档为本节追加行；仓库内新文件 0 个**。原始日志、基线、首跑局限、原生崩溃、独立清单/哈希及临时工具均在 `D:\大创\delta10-evidence`，不纳入将来的提交。本单没有修改/删除点动核、建立空壳接口、合并、推送、部署或操作实物。没有创建收尾提交；分支仍停在 180ee22，待裁决后完成全部工作再按要求作单一提交。

## Delta 10 续跑完成 — 正式滑动微调、撤点击移动与接口定版（2026-11-13）

本节替代上一节“停点待裁决”的当前状态；保留首跑、捕获局限和两次 Tk 原生崩溃的历史，不将其改写为全门禁通过。用户已正式批准：无目标滑动模式作为编号例外；独立 #jog 和组件展示方向盘一并撤除、纳入新像素基线；五动作只约束人工处理，原主流程其他动作保留。已接受首跑 **886 项 / 262.685 秒 / 6 failures + 1 error** 为本单基线，本次没有重跑改前全量。

施工与收尾分支为 `feat/web-kiosk-ui-delta10`，父提交 `180ee22819ac50a568213d95d0322efc99a2fb1e`。仅修改 `webui/` 和 `demo/web_bridge.py`；点动核 `demo/jog_panel.py`、`demo/manual_jog.py` 原字节保持。没有合并、推送、部署、连接串口/相机或操作实物。当前证据是 Mock 软件集成与真实 Edge 像素，不是物理清洁/定位验收。

### 页面、状态与安全链

`slide-align` 已注册为独立正式页面，纳入全页面清单与审计；五步流程条不增加第六步。清洗页双击污渍与处理台“滑动微调”都只携带编号进入同一页，进入时调用桥的 enter 读取。无目标入口明确携带 null，处理台上一个目标仍为 T3 时也不会误回退到 T3；新增路由回归实际执行 Shell.click 验证了这一点。

正式页保留 X 下、Y 右、两轴同尺寸与 ±3 mm、喷点虚线投影；覆盖半径从桥 `SPRAY_COVERAGE_RADIUS_MM=1.2` mm 读取，标注“模拟值待实测”。旋钮与 X/Y 切换从 DOM、CSS 和事件逻辑删除。无目标页只有平台网格/位置/移动，没有污渍、点喷、复检或虚构结果。

两指使用不同 pointerId 独立拖动，松手只留下本地预览；确认移动才把 X/Y 同时量化为整数步。每段走一次性武装、原人工确认与既有控制器；单轴绝对值最多 20000 步，长位移逐段重新武装/确认，禁止自动续授权。撤销本地预览不移动平台；取消剩余分段保留已落账段。主流程原临时账本、确认修正、逐步反向撤销和归零/失效恢复保留；确认态、cancelling 或非法移动请求会拒绝并解除武装，不能借新接口跳过原关卡。

桥持久化目标/历史、每目标参考、账本序号及原主流程临时账本/不等轴反向意图。Mock 重启只恢复已完成且与位置文件一致的记录；不恢复武装、确认、令牌或在途操作，文件对不上仍返回未知。未进入人工接口的旧主流程仍保留“重启后位置未知”，原 46 项桥回归通过。页面不在 localStorage 保存第二本位置或清洗账；localStorage 仍只用于原显示缩放。

### §0 / §2 盘点与撤除逐项对应

| 原入口 | 原调用 | 本次结果 |
| --- | --- | --- |
| 处理台 #treatment-pad，8 方向点击/长按 | shared pad → jogStep → jog → 原 sink/controller | 整块撤除；左全目标清单（编号/残留/状态/喷次），右摘要、滑动入口与完整历史；本页喷/检入口撤除 |
| 主流程 #adjust-pad，8 方向点击/长按及步长组 | shared pad/repeater → adjustment sink | 撤除，改按当前 ID 或 null 进入滑动页；原审核/确认/撤销链保持 |
| 独立 #jog，8 方向真实按钮 | shared pad → jogStep → 原 sink/controller | 撤除，改为位置、无目标滑动入口、原归零与停止 |
| Gallery 三组方向盘（含禁用样例） | demo 本地反馈，不发送 jog | 外观样例一并撤除，其余组件保留 |
| 旋钮及 X/Y 切换 | 本地角度预览 | 全部撤除；轨道双指保留 |

源检索命令完整记录在比较材料 controls：在整个仓库 JS/HTML/Python 运行源码搜索 `mcv-jog-pad`、jog 的 data-action、adjust/treatment pad 的 id、slide-knob 和 data-slide-axis；匹配为 **0**。历史 docs、测试断言与生成 output 不作为运行控件；无头控制器、WASD 启用键、未调用的重复器工具及旧 CSS 选择器不是存活按钮，不误删。另在全部 **40** 个页面/视口检查点直接计数 DOM，含隐藏和禁用节点，`retiredControlCount=0`；不是只搜可见按钮。

### §3 真实 Edge 指针输入与恢复

双击判定使用 pointerdown/pointerup：`DOUBLE_TAP_WINDOW_MS=360`、`DOUBLE_TAP_DISTANCE_PX=24`、`TAP_MAX_DURATION_MS=280`、`TAP_MOVE_PX=12`。同编号、同 pointerType、时间/距离都满足才进入；单击仅选中。移动超阈、滚动、取消或多指进入时作废候选，不 preventDefault 接管整页滚动，也不依赖 dblclick 事件。原 Back guard、维护长按/PIN、焦点/失焦与防手滑代码继续存在。

真实 Edge CDP 已完成鼠标双击、触摸双点、单击不跳页，进入的编号正确，双击前后位置、落账序号与全目标历史保持。双指同滑的每帧两轴均前进，松手没有提交；随后真实按钮提交、原确认框确认才落账。离开重进按编号、页面刷新、新桥进程使用同一输出目录读回，位置/序号/目标历史/偏差投影逐项一致。重启证明确认旧监听已停止，PID 集合和 session SHA 均变化，不把旧进程的响应当恢复。

点喷与复检由微调页真实点击：残留 **1.3136046082210122 → 1.182244147398911**（当前距离对应 ×0.90），面积/清洗率/轮廓 ratio 立即与新历史一致；复检追加“单目标复检”；错误目标请求显示“请先进入这个目标的处理台”，全部历史和位置不变。其余距离档及边界由 Python 旧/新专项验证。真实整机重启与硬件效果均为 **NOT_PERFORMED**，没有把进程恢复写成物理反馈或整机实验。

### §4 五动作契约

定版见 [interface-delta10.md](interface-delta10.md)：唯一人工处理端点 `POST /api/treatment`，版本 `mcv-treatment-v1`；精确请求 `{protocol,request_id,action,args}` 与返回 `{protocol,request_id,action,status,data}`。动作仅 enter/move/spray/recheck/state；move 内部分 arm/submit/confirm 阶段，submit 为有符号 x_steps/y_steps，confirm 带原确认编号与布尔答复。enter/state 的 null 只返回平台位置与账本四字段；目标状态包含位置、偏差、残留、清洗率、判定与完整历史。文档机读字段表由契约测试逐层核对类型、字段集合和必填，错误输入原子拒绝。

脚本轮次 / 处理台点喷 / 单目标复检三个来源名与旧历史不改。未来接真流程/真电机替换桥后实现，动作、字段与安全链契约保持；安全语义写在文档里。原相机、扫描、审核、脚本清洗、复洗、全局归零、停止与维护属于用户裁决保留的主流程接口。

### §5 / §6 最终验证

| 门禁 | 结果 |
| --- | --- |
| 改后全量（与接受基线同集） | **886 项 / 278.150 秒 / 6 failures + 1 error**；addedFailures=[]、removedFailures=[]；886 ID 按顺序全等、missing/addedTests=[] |
| Node 组件联合 | **75/75 PASS**；Delta 5/6/7/8/bench8/修订9/新增10页面及路由 |
| Python 桥/几何联合 | **57/57 PASS / 11.463 秒**，包括本单契约子集；不将重叠用例相加 |
| 五动作契约 | **10/10 PASS / 4.059 秒** |
| 真实 Edge 输入、即时反馈与恢复 | PASS，pageErrors=[]，前后生产 SHA 相同 |
| 防滑与旧控件 DOM | **40 检查点 / 150 元素，violations=[]，全 DOM 旧控件数 0** |
| 未改页面像素 | 下表全部 raw=0、RGB 通道容差=0；每张实图非空校验通过 |
| 改动页面 | 9 份新页面/状态基线与两张最终操作图，仅保留最终材料 |

脚本未人工处理路径逐项保持：第一轮 T1=120→0/100%，T2=86→3/97%，T3=210→122/42%，T5=64→0/100%，T6=150→98/35%；总显示75%。第二轮 T3=8/96%、T6=0/100%，总显示98%。判定仍用未取整率，点喷乘数 ≤0.10mm×0.30、≤0.30mm×0.60、更远×0.90；初始 T3(+0.45,−0.30)、T6(−0.38,+0.22)，其余0，桥常量与旧回归共同证明。报告返回、复检决策及未达标续洗入口保留。

未改页面配对：固定 180ee22/current 精确资源、同一 Mock 桥状态、固定 Date、1920×1080、DPR1、禁止动画、原始 PNG 不重采样；DOM 与状态另存仓外，不扩大批准变化区域。

| 检查点 | 变化像素 | 最大通道差 | 结论 |
| --- | ---: | ---: | --- |
| home | 0 | 0 | PIXEL_IDENTICAL |
| report-empty | 0 | 0 | PIXEL_IDENTICAL |
| detect | 0 | 0 | PIXEL_IDENTICAL |
| monitor | 0 | 0 | PIXEL_IDENTICAL |
| review-empty | 0 | 0 | PIXEL_IDENTICAL |
| review-shapes | 0 | 0 | PIXEL_IDENTICAL |
| annotation | 0 | 0 | PIXEL_IDENTICAL |
| recheck | 0 | 0 | PIXEL_IDENTICAL |
| report | 0 | 0 | PIXEL_IDENTICAL |
| done-review | 0 | 0 | PIXEL_IDENTICAL |

改动页面的新基线：

| 页面/状态 | 最终 PNG |
| --- | --- |
| work-empty | [qa-delta10-new-work-empty.png](qa-delta10-new-work-empty.png) |
| jog | [qa-delta10-new-jog.png](qa-delta10-new-jog.png) |
| gallery | [qa-delta10-new-gallery.png](qa-delta10-new-gallery.png) |
| slide-platform | [qa-delta10-new-slide-platform.png](qa-delta10-new-slide-platform.png) |
| main-adjust-align | [qa-delta10-new-main-adjust-align.png](qa-delta10-new-main-adjust-align.png) |
| main-adjust-confirm | [qa-delta10-new-main-adjust-confirm.png](qa-delta10-new-main-adjust-confirm.png) |
| work-targets | [qa-delta10-new-work-targets.png](qa-delta10-new-work-targets.png) |
| treatment | [qa-delta10-new-treatment.png](qa-delta10-new-treatment.png) |
| slide-target | [qa-delta10-new-slide-target.png](qa-delta10-new-slide-target.png) |

清洗页新增的是指针双击入口，形状绘制不改；处理台改为指定两栏；主流程对位去方向盘而保留确认环节；#jog 改无目标入口；Gallery 撤方向盘示例；正式微调以页面布局替代弹层并撤旋钮，无目标不画虚构污渍。两轴等长的浏览器量测见 comparison 的 interaction.checks.dualPreview.rects。

第一轮 fromSurface=false 返回黑白空帧，已标 INVALID_EMPTY_CAPTURE，不能当零差异。改为 fromSurface=true，逐图验证 uniqueRGB≥32、nonGrayPixels≥100 后才采纳。其后默认渲染路径的圆角微差在 BB/CC 自身控制也能复现，所有失败/诊断保留仓外；正式通过的固定协议及控制结果见 comparison.pixels，不量化、不改 CSS 圆角、不重采样、不挑相等帧，不把源码/机制推断当本机结果。

正式协议统一用于基线和当前资源：Edge 启动参数 `--disable-gpu`、`--disable-skia-runtime-opts`、`--disable-partial-raster`、`--num-raster-threads=1`；每次 render 固定读回四次，前两次为预热，第三张作测量、第四张作独立稳定性控制，任意非零即拒绝本轮，不按相等结果自适应挑帧。最终共 **45** 组第三/第四读回全部为 0，detect/review-shapes/recheck/report 的 **8** 组 BB/CC 自身控制全部为 0；同轮十对正式 BC 也全部为 0。每次读回均有 SHA 与彩色实图校验。另一次正式尝试因维护模式 120 秒自然到期，被状态一致性守卫拦截，标记 INCOMPLETE_MAINTENANCE_TIMEOUT；最终夹具在 Gallery 采集后使用原 continue 退出维护，固定桥状态后重采，没有修改产品时限。

### 新增/修订测试与复现

新增测试/工具文件逐个点名：`qa-delta10.mjs`、`run-components-delta10.mjs`、`test-components-delta10-pages.mjs`、`test-components-delta10-routing.mjs`、`test-delta10.mjs`、`test-touch-scroll-delta10.mjs`、`test_interface_delta10.py`、`verify-pixels-delta10.mjs`、`test-compare-delta10.py`。新增接口文档 `interface-delta10.md`；最终比较 `test-comparison-delta10.json`、最终原始日志 `full-tests-delta10-final.log`，以及上表 PNG/最终两张操作图属于文档/证据。

修订 test-components-delta6/8/9 与 test-bench-components-delta8：旧点击重复器、盘挂载、处理台喷控和旋钮角度测试改为撤除断言与新入口/历史/无目标/预览安全语义；其他原断言保留。`test-slide-align-delta9.mjs`、`test-slide-align-delta91.mjs`、`test-touch-scroll-delta9.mjs`、`test-touch-scroll-delta91.mjs`、`test-treatment-delta8.mjs` 的旧弹层/旋钮/处理台点喷用例从当前集删除，文件改为导入新版集成/全页面审计的兼容入口，不留必然失败的活动用例。原始源码、旧/新SHA及被替换用例名清单保存在仓外 retired-test-sources/，Git父提交仍完整保留；五入口 node --check 通过。

<details><summary>组件联合逐个用例（75 项）</summary>

1. `residual crops solve the original contour area, including a concave polygon`
2. `before and current crops share coordinates and change only residual area from the ledger`
3. `treatment page keeps stain evidence on the left and history entry on the right without jog or spray controls`
4. `navigation keeps the actual destination while guarding a draft or an unfinished adjustment`
5. `invalidated distance stays unknown and bench page exposes no legacy spray or jog controls`
6. `formal microadjust page has its own identity and no overlay or rotary input`
7. `target mode keeps bridge coverage, projection and manual operations without mutating bridge reads`
8. `no-target mode renders only platform references and never fabricates contamination or manual target actions`
9. `treatment has one row per target, shot counts and the unchanged three history sources`
10. `treatment removes every retired movement, arm, zero, spray and recheck control`
11. `main-flow adjustment keeps zero, confirmation and exit while entering slide by ID or null`
12. `two axis pointers retain independent previews and never submit on release`
13. `unequal step vector, per-axis cap and explicit next-segment submit remain unchanged`
14. `page CSS uses the same axis size without a fixed overlay, knob or retired treatment-pad selectors`
15. `slide.open preserves explicit null beside a residual target and passes an explicit target ID`
16. `CSS disables overscroll and root gestures while every existing scroller keeps pan-y`
17. `startup adds exactly one same-URL guard and repeated Back retains the active view`
18. `all normal navigation stays usable without growing browser history`
19. `automatic loop routing replaces the URL and Back cannot undo it`
20. `root contextmenu is canceled and disconnect removes the window history trap`
21. `motion tokens exist, transitions reference tokens and no transition-all is introduced`
22. `all shared click targets get 1px press and disabled elements are opacity-only with no hit testing`
23. `hold SVG is a hidden absolute overlay and shell wires visual start and cancellation to existing hold`
24. `rollNumber uses ease-out frames and preserves exact authoritative final formatting`
25. `rollNumber cancellation and overlapping updates never restore an obsolete value`
26. `reduced motion exposes final number immediately and uses a 150ms opacity fade`
27. `numeric snapshot and rerender use displayed values without mutating the authoritative dataset`
28. `replacing a view cancels every old numeric frame and leaves its displayed snapshot stable`
29. `recheck stagger is 30ms per index, 220ms per row, with status fade after landing`
30. `modal entry/exit recipes share keyframes and the existing report structure gets entry motion`
31. `shell drops direction repeat handlers without changing hold or transport boundaries`
32. `pending button restores its prior disabled state and removes the spinner after receipt`
33. `pending updates are idempotent and never enable an unrelated disabled button`
34. `snapshot ignores numeric count suffixes instead of merging included and total values`
35. `rendered recheck metadata preserves source order, rates, verdicts and 700ms durations`
36. `shell pending guard rejects duplicate dispatch and cleans up on success or failure`
37. `main adjustment offers only the slide entry, including an explicit null target`
38. `shell removes direction repeat dispatch while retaining the separately tested hold feedback`
39. `slide controls have no rotary knob implementation`
40. `completion cleanup releases only the finished recipe and keeps row entry until its status fade finishes`
41. `circle: known analytic image area and existing panorama dimensions give the same mm²`
42. `rect: known analytic image area and existing panorama dimensions give the same mm²`
43. `ellipse: known analytic image area and existing panorama dimensions give the same mm²`
44. `polygon: known analytic image area and existing panorama dimensions give the same mm²`
45. `concave polygons and either contour orientation retain the same positive area`
46. `rectangles and ellipses use the full bounding box without depending on drag direction`
47. `freehand simplification removes sub-epsilon wobble and preserves the real corner`
48. `dense freehand contours stay within 48 vertices and retain circular area within 3 percent`
49. `legacy manual target starts a redraw without inventing a radius or migrating its source record`
50. `a nonzero shoelace area does not make a crossing contour a valid simple polygon`
51. `SVG nodes preserve each recorded shape and real image-space dimensions`
52. `work, review and recheck render the same polygon in the panorama coordinate system`
53. `initial history stays orange while latest adjudication selects red or green and keeps its badge`
54. `latest values prefer the bridge history over an immutable scripted recheck snapshot`
55. `legacy coordinates remain valid when only the original percentage position is recorded`
56. `five-step workflow contains exact routes, explicit review modes and a visible recheck reason`
57. `done review freezes inclusion editing and retains usable per-target treatment plus work exit`
58. `recheck has a work exit and explicit mode remains navigable after report generation`
59. `empty review and recheck screens retain the same workflow and usable return`
60. `report rows use the latest source and exact residual while scripted round summaries stay frozen`
61. `report actions select the first included unresolved target and disappear when all pass`
62. `work and existing adjustment keep the shared workflow and use the slide entry without a jog pad`
63. `new scrolling and shape styling preserve gesture policy and Delta 6 motion tokens`
64. `all original movement gates keep the same visible reasons, including once-only arming`
65. `geometry projection uses the recorded image map; legacy scripted areas never imply a radius`
66. `vector segments cap each axis independently and invert image Y only at intent conversion`
67. `no-target slide mode has platform sliders but no target or spray and recheck actions`
68. `over-cap preview requires a new explicit arm and confirmation before its second segment`
69. `cancelled original confirmation restores the sole ledger without a reverse movement`
70. `pending position blocks spray and recheck before the HTTP transport, with a visible reason`
71. `two different pointers accumulate axes concurrently; releasing one leaves the other active and sends no jog`
72. `pointer cancellation restores only its own axis to its prior preview and never cancels the other pointer`
73. `only explicit submit quantizes the accumulated vector and sends one 128/96 request`
74. `two over-cap axes retain their independent remainders and never auto-arm the next segment`
75. `discarding remaining segments preserves the already confirmed ledger without reverse requests`

</details>

<details><summary>本单契约逐个用例（10 项）</summary>

1. `test_contract_each_axis_cap_and_each_segment_requires_new_arm_and_confirmation`
2. `test_contract_enter_state_platform_exception_returns_only_four_fields`
3. `test_contract_reentry_and_new_bridge_restore_position_sequence_and_history`
4. `test_contract_rejected_confirmation_does_not_move_or_increment_ledger`
5. `test_contract_request_fields_types_and_unlisted_actions_are_rejected`
6. `test_contract_target_move_spray_recheck_and_all_fields_match_document`
7. `test_main_adjust_confirm_and_cancelling_reject_new_moves_and_consume_arm`
8. `test_main_adjust_restored_unequal_intent_can_cancel_back_to_original_ledger`
9. `test_main_adjust_unequal_axes_survive_process_restart_then_original_commit`
10. `test_unentered_script_two_round_numbers_remain_75_then_98`

</details>

在 MicroCleaningVision 下复现（先关闭浏览器 QA，再独占全量；不运行改前基线）：

~~~powershell
$env:MCV_QA_PYTHON = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
node webui/docs/run-components-delta10.mjs
& $env:MCV_QA_PYTHON -B -m unittest discover -s webui/docs -p 'test_*delta*.py' -v
node --test webui/docs/test-delta10.mjs
node --test webui/docs/test-touch-scroll-delta10.mjs
node webui/docs/verify-pixels-delta10.mjs
& $env:MCV_QA_PYTHON -B webui/docs/test-compare-delta10.py --full
& $env:MCV_QA_PYTHON -B webui/docs/test-compare-delta10.py
~~~

所有原始基线、两次 Tk 崩溃、失败尝试、诊断控制/差分/DOM、过程双流、退役测试原字节与临时工具均在 `D:\大创\delta10-evidence`。提交仅保留最终材料。最终全量的 6F+1E 仍明确失败，不等于全测试全绿；PASS 指本单无新增/移除失败和新增功能门禁。真实人工触屏手感、实机定位、喷水/清洁效果及整机重启均未验收。

原始全量日志按原始 CRLF 与诊断空白保存，Git 暂存 blob 与仓外原始捕获 SHA 一致；源码/手写文档通过 `git diff --cached --check`，该检查明确排除原始日志，避免为格式检查改写证据字节。

代码量拆分（新增/删除行，二进制另计）：生产 10 文件、+346 / −130 行；测试/验收工具 18 文件、+1075 / −707 行；文档/最终证据 15 文件、+23596 / −0 行（另含 11 个 PNG 二进制）。文档计数包含最终比较 JSON 和原始全量日志；不将它们计入生产代码。

以单一提交停在 feat/web-kiosk-ui-delta10 等验收，不合并、不推送、不部署。

# 交付复核 · 2026-12-15 上位机集成

**可交 Muse 离线复跑和现场准备，尚未部署。** 本次目标是让操作者完成从标定到样品报告的流程。未验证机械精度、真实成像和显影效果。现场换版、复验与回退请遵循 [Muse 交接](DEPLOY-MUSE.md)，由 ark 放行。未合并 main，未改变固件、泵、现场启动项或机械参数。

## 版本与合并审查

唯一交接分支 `integration/kiosk-loop-20261215`。起点 `31b454be70e52b61bb4de90e4b07102e1b676f7a`，最终应用代码 `b6f9e86d70d8783d29a7b8b30d9b0ccb87e751b6`。完整交付以包含本页和 [SHA-256 清单](SHA256SUMS) 的同名远端提交为准。不要检出单个开发分支用于部署。

| 分支 | 审核的末次提交 | 集成内容 |
| --- | --- | --- |
| feat/kiosk-calibration-scan-loop-20261215 | 7df9ba6924b22a576c0fa103fbb73c653032930f | 桥接、运行范围与定位版本 |
| feat/kiosk-maintenance-exit-20261215 | 5cce759535bd9a8ae1b994eb00883c27728e94c9 | 退出与启动方式，复核子进程关闭结果 |
| feat/kiosk-xy-wizard-20261215 | 14eef18438071366b2715b8914000032eb276fc2 | 采集、留出复测、原图校验、方向冲突处理 |
| feat/kiosk-guided-ui-20261215 | 76fd9e831baeab3ff452500133b63fb79643d265 | 多页标定、实时预览、对焦峰值与回看 |

总控按提交复核后合入独立集成分支。后续修订 `b82696d` 绑定扫描请求时的相机、供电和行程，并补充撤销说明。`b6f9e86` 补齐定位版本的方向、实际相机配置核验和关窗提示。运行以下命令可核对完整历史及生产代码版本。

```powershell
git log --first-parent --oneline 31b454b..HEAD
git diff --exit-code b6f9e86 HEAD -- MicroCleaningVision/demo MicroCleaningVision/microcleaning MicroCleaningVision/tools MicroCleaningVision/webui MicroCleaningVision/test
git diff --exit-code 31b454b HEAD -- MicroCleaningVision/firmware
```

## 使用与证据

| 主张 | 操作与限制 | 对应证据 |
| --- | --- | --- |
| PIN 退出 | 原来独立桥缺少启动器控制文件。现在空闲时可直接请求退出服务。受管方式核验本次专属浏览器关窗结果。忙碌或未解锁拒绝，若窗口仍在，按提示手动关闭 | [两种启动方式](EXIT.md) · [假进程与 HTTP 复验](REVIEW.md) |
| 标定有独立操作页 | 维护菜单进入 XY 标定。录入设备与参照物，完成专用 Z 对焦，按 X、Y 分别核对行程和采集。复核两轴结果，另行决定是否应用。换样后重新对焦 | [采集说明](CALIBRATION.md) · [准备](ui/800x480-prepare.png) · [X 轴](ui/800x480-plan-X.png) · [复核页](ui/800x480-verify.png) |
| 标定有必要且可追溯 | 将图上距离换成各轴步数，需要每像素长度、每毫米步数和方向。纹理法沿用光学尺度，不能独立校验绝对比例。两遍拟合，第三遍留出复测。模拟无法批准或应用。实拍需确认量测再确认应用。应用或回退后撤防，位置参考失效 | [版本校验](../../MicroCleaningVision/demo/xy_profile.py) · [集成反例](../../MicroCleaningVision/test/test_loop_integration.py) · [独立复核](REVIEW.md) |
| 可观察焦点变化 | 扫描起点和标定都复用自动对焦。粗扫寻找峰值，精扫及回焦，展示当前读数与历史峰值，可在结束后回看。显示高度依赖开环账本 | [800×480](ui/800x480-progress.png) · [1920×1080](ui/1920x1080-progress.png) · [七点变化与四次峰值位置](AUDIT.md) |
| 扫描可看画面且只需同意整次轨迹 | 首次运动前核准本轮扫描，画面来自当前相机缓存，取证请求新帧。独立演练的 35 格扫描收到一次确认和 34 段移动。各段仍查武装、供电、位置与限位，人工点动、其他定位、X 和 Y 采集不借用授权 | [小屏](ui/800x480-scan-live.png) · [大屏](ui/1920x1080-scan-live.png) · [首帧与发令边界](audit/summary.json) |
| 六步流程与实物分开 | 起点对焦、固定 Z 扫描、标点、微调、模拟喷洗复检、保存报告。演练覆盖低置信度分支、记录恢复和存储故障。标定焦点不复用到样品 | [演练与截图](ui/README.md) · [三条演练记录](ui/results.json) |

### 为什么方向要单独核验

反向移动也能得到稳定的步/mm。举例，目标在画面中心右侧约 33 像素，视野向右移时同一个目标应该往屏幕左侧靠近中心。如果图像反而右移约 33 像素，偏差会变成约 66 像素。早期集成版在这两种情况下都能应用。修订版在实拍每遍回程前检查方向，冲突就停止、不自动回程、不改变电机方向、不给出可用候选。应用、读回及回退也检查画面方向和配置。相关数值为独立合成反例，见[修正前后对照](REVIEW.md)。

## 离线验收结果

| 检查 | 本轮结果 | 复核入口 |
| --- | --- | --- |
| Python 定向回归 | 38 模块，689 主项和 110 子项通过，失败、错误、跳过均为 0 | [用例目录](python-targets.json) · [逐项结果](python.json) |
| 双尺寸交互与模拟桥 | 全拦截页面 7 个通过条目，另有标定、六步主流程、兼容流程三条演练。各轴各取 18 帧，均为合成图像 | [页面动作](ui/browser.json) · [结果](ui/results.json) |
| 手动、限位、全屏与触控回归 | 7 个脚本共 48 项通过，未跳过 | [Node 机读摘要](ui/controls.json) |
| 第一组独立反例 | 33 项和两个浏览器尺寸通过 | [报告](AUDIT.md) · [反例](audit/checks.py) · [结果](audit/summary.json) |
| 第二组独立反例 | 方向、相机配置、受管退出三项修订后 8 项通过 | [报告](REVIEW.md) · [脚本](audit/release_checks.py) · [结果](audit/release.json) |

各组独立计数，不累加宣称覆盖率。部分验收为了触发实拍专用分支，在临时进程替换相机类型，产物仍为合成测试。即使代码路径标记 real_scan 也不能证明实拍。未校验实际驱动、帧率、画质、功能性急停或真实位移。相机参数指纹和人工设备编号也不保证检测到换镜头。

早期独立审核发现 PIN 超时、相机中断、行程变化、缺原图和首帧失败等反例。修复后复验，保留两份审核报告，不沿用旧通过数。曾中断一轮同线程回调重入的假板测试，改为模拟时钟到期。浏览器一度被操作系统拒绝启动，扩展受管路径时测试又误用了独立模式的菜单断言。两种启动方式现分别核对权限。以上中断、失败及修订前的运行都未计入最终结果。各组分开执行，独立临时目录与锁，最终代码差异核对以本页列出的应用提交为准。

## 复跑

使用含基线历史的干净 Windows 检出。准备项目 Python 依赖、pytest、pyserial、OpenCV、NumPy、PowerShell 7、Node、Playwright 和 Chromium。本次使用 Python 3.12.4、Node 24.15.0、Playwright 1.62.1、Chrome。若 Playwright 不在项目 node_modules，需将 MCV_PLAYWRIGHT_PATH 指向包目录。MCV_QA_BROWSER 可指定现有 Chromium 可执行文件。复跑无需设备和现场 PIN，不下载依赖。

在仓库根目录执行完整离线复验。

```powershell
python -B -X utf8 acceptance/loop-1215/replay.py
```

仅校验交付清单用 `--verify-only`。按需选择 `--part core`、`--part python`、`--part ui` 或 `--part audit`。结果写入临时目录，旧证据保持不变。入口先比对相对基线变化的 Git 原始对象，清单自身除外，不以 Windows 换行后的文件字节计算。Python 启动时断言串口打开与枚举都被替换。浏览器仅访问本机模拟服务或拦截请求。复跑中止时保留终端报错及临时输出，任何未完成项均不得判为通过。

## 改动量

按 `git diff --numstat --no-renames 31b454b HEAD` 分类，二进制图片不计文本行。应用生产 24 个文件，新增 1601 行、删除 154 行。应用测试 9 个文件，新增 1125 行、删除 6 行。验收脚本、文档及机读结果另列，见 [分类清单](changes.json)。统计文件与 SHA 清单自身单列，避免循环计算。

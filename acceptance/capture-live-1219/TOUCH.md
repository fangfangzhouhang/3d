# 2026-12-19 · 正式触屏接入与采集交接

## 开工检查点

ark 批准将新版接回正式项目，首页分为「正式显影」和「数据采集」。触屏分支 `integration/kiosk-focus-layout-20261215`，开工 `c78b65f4eacc63b62773cca20b4236d21ab62be3`，原应用 `5952fa7`，开工时工作树干净。同日原版模拟基线覆盖武装、电源与 Z 限位 104 个后端用例，另有两种横屏的全屏和状态响应。旧原型、旧版测试均不能替代接入后复验。共用进度由工作台总调度在根目录 `context/INTEGRATION.md` 和四件套统一维护。这里仅记录触屏具体入口、接口与验证。

## 本轮实施范围和边界

- `MicroCleaningVision/webui/` 的 pages、app、live-view、manual-control、dataset-capture-panel、six-step 与必要组件及样式。首页分流，保留正式流程和实时预览，复用 XYZ、全屏、照明、对焦、停止。状态只来自原桥的 `/api/state`、`/api/events`，动作经 `/api/intents`。断流、过期、故障和会话变化时不能沿用旧的可动状态。授权、确认、限位、供电和停止链不得弱化。
- `MicroCleaningVision/demo/` 的 web_bridge、capture_store、dataset_capture 及配套本机选片与收发模块。普通照片、未勾选、移除、待重拍和未发送原件仅在本机。明确发送后冻结，后台发布，按回执核对，重启可恢复。不影响报告。工作台由另一分支负责。禁止从采集页隐式发起运动。
- 接收基线 `exp/llm-preannotate@c5a481d2986c5451722a55ae1abab0d3800e9cbe`。`archive_dir` 指向 MCV-Captures 根。v1 的 `dataset_inbox/<group_id>/<分类>/` 仅含本次选择的整组，`dataset_receipts/<submission_id>.json` 验证 schema、组号、提交号、UTC、数量、照片名和原始哈希。无回执不得显示已收。接收与人工审核分开。
- `webui/qa/`、`test/` 与 `acceptance/capture-live-1219/` 验证。用完全拦截的界面和模拟板注入状态，隔离目录拍五选三，检验断线、重启、错误与重复回执、自动归档旁路和无图。测试不得触达真实采集库。
- 本次只做软件接入和模拟验证。禁止接设备、枚举物理串口、实拍、机械动作、供液、烧录或部署。注射泵仍未接入。软件授权与脉冲账本不证明硬件使能或物理位置。阶段六待 ark 另行安排现场验收。目标文件不改，不合并 main。

## 阶段接口 · 12 月 19 日

入口位于 `MicroCleaningVision/tools/kiosk/launcher.py`，原启动器默认使用同目录 `kiosk.json` 和现场本机 `kiosk.local.json` 覆盖。部署时应由负责人核准 `--real`、串口、成像、供电与 Z 限位配置，本轮禁止实机启动。控制桥为 `demo/web_bridge.py`，仅本机回环。`capture_dir` 是独立的本机采集目录，不能落在共享根中。`archive_dir` 是双方约定共享根的绝对路径，与报告 `run_archive_dir` 分开。没有可用共享根时界面必须如实显示本机或等待。

本阶段对接合同（开发中，验收结论以后文为准）：

- 原 `mcv-web-v1` 的 `POST /api/intents` 继续使用唯一 request_id、Origin/Host 与 X-MCV-Token。保留 `dataset.open/capture/close`。新增 `dataset.edit` 传 group_id、file 和修改字段 selected / removed / retake / role / notes / category，`dataset.send` 传 group_id 及 files 数组，`dataset.retry` 仅传 group_id。关组是本机动作，发送为独立确认动作。
- `GET /api/capture/groups` 和 `GET /api/capture/photo?group_id=...&file=...` 同样要求本机会话令牌。前者返回 groups 和 archive_enabled，每组含登记、photos、state、submission_id、received_at 和 reason。后者只提供登记内原图。上传 UI 轮询状态，不需要操作员搬运 ZIP 或选取回执。工作台读取共享根的 v1 整组，回执在同一共享根。
- 桥端复验计划使用 `MicroCleaningVision/test/test_capture_live.py` 及 `test_capture_selection*.py`，界面复验计划用 `webui/qa/test-capture-picker.mjs`、`test-z-soft-limit.mjs` 和 `test-live-fullscreen.mjs`。后端必须使用临时目录、串口阻断与相机替身。请等待下文实测记录后再使用。
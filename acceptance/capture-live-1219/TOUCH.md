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
## 可复用的纯软件联调入口

正式 HTTP 入口已由 `MicroCleaningVision/test/test_capture_live.py` 在独立临时文件夹验证。串口打开、串口枚举、SDK 加载和 OpenCV 物理摄像头全部阻断，使用 PoweredF407 和带 SIMULATION ONLY 水印的合成帧。Bridge 和 Server 为正式代码，127.0.0.1 随机端口。没有连接实际设备。独立联调可从 MicroCleaningVision 目录执行以下命令，使用新的 TEMP 子目录，避免复用外部 pytest 记录。

```powershell
$env:PYTHONPATH="$PWD\..\acceptance\power-focus-1214;$PWD"
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$t=New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString()))
$env:TEMP=$env:TMP=$env:TMPDIR=$t.FullName
python -B -X utf8 -m pytest -q -p no:cacheprovider test/test_capture_live.py
```

同一测试进程中可从 test 目录导入 `isolated_bridge, five_pick_three, wait_for`，复用以下片段。正式模式的配置、有效参数和全套硬件替身见 isolated_bridge。请只传 pytest 新生成的 tmp_path，禁止把现场数据根目录传入。

```python
share = tmp_path / "MCV-Captures"
share.mkdir()
with isolated_bridge(tmp_path, monkeypatch) as api:
    gid, names, sid = five_pick_three(api)
    wait_for(lambda: api.group(gid)["state"] == "published")
    store = Store(share / "cured_uncured_v1", allow_simulated=True)
    store.ingest(share)
    wait_for(lambda: api.group(gid)["state"] == "received")
    assert api.group(gid)["submission_id"] == sid
```

上段最后两行必须使用支持登记摘要的新收件器。双方同步在 v1 workbench 新增 metadata_sha256，按不含 workbench 的登记及按 file 排序的 sidecars 生成规范 JSON 后计算 SHA-256，新提交的 received 回执必须逐字回显。仅旧在途组兼容无摘要回执。无回执且共享整组确实丢失时按同号和原清单限频重发，不覆盖冲突。触屏端正式 HTTP 三项首测已通过，含断网、重启、无相机、模拟隔离、令牌和旁路核查。端到端收件待双方新版联合复验。

## 正式接入 · 可供双方复验的现行接口

触屏分支在共同检查点 6b36023 之后实现，工作台复验固定使用 `exp/llm-preannotate@f4bd9f285b0dadacd715717e1fbe800ccbe7e882` 的 store.py。实机版仍由 tools/kiosk/launcher.py 的 Supervisor 启动 demo.web_bridge，浏览器打开回环地址根页。模板 tools/kiosk/kiosk.json 端口 8765，部署覆盖只读同目录的 kiosk.local.json。仅配置 `--real`、有效本地维护凭据和明确板卡串口后才进入实机模式。当前验收只用测试替身，禁止在现场直接跑本页测试以外的启动程序。

- 微型电脑的 `capture_dir` 与输出、运行时目录必须是本机独立固定盘，放在所有同步库以外。UNC、映射网络盘、SUBST 或无法确认的卷均不得作为本机保存根。采集目录不合规时回退到通过校验的本机默认目录，默认根不合规时拒绝启动。模板未配置共享根时原件只留在本机。模拟目录为独立的 mock-camera-captures。
- `archive_dir` 是微型电脑对应的 MCV-Captures 共享根。工作台电脑使用同一共享根下的 cured_uncured_v1；由其唯一写服务生成回执。不把 archive_dir 指向 dataset_inbox、工作台索引、报告目录或临时库。未选、移除、待重拍和普通“仅拍单图”不发布。报告仍走独立的 run_archive_dir。
- 相机实拍能力沿用当前程序规格。在新鲜的实机模式相机帧上取灰度预览 PNG，长边最多 1024 像素。原件指程序落盘的这一份 PNG，保留原字节及 SHA-256。并非传感器全分辨率，不得直接套用原生像素标尺。预览放大、旋转和亮度效果不改落盘文件。相机缺帧、模拟替代帧、供应端连续 3 秒未给出新样本时禁拍，静态物体连续产生相同画面仍可拍。实机界面 5 秒收不到有效状态或心跳即按离线处理，不能靠心跳恢复授权，重连后重新取状态。
- 本机选片清单现返回 selection_sha256。正式触屏确认发送时传 group_id、count 和该摘要，服务端在同一互斥区核对照片、勾选、角色、备注、分类等清单，并重新枚举每一张入选原件。任何变动需重核，本次不关组不发布。短列表旧客户端仍兼容 files 参数。全桥 8192 字节上限保留。只传摘要不会省略共享组中的逐图清单。
- 工作台支持登记摘要的 v1 合同已复验。核对和接收页均显示批次短号（组号尾六位）、完整组号及照片。时间按本机时区显示，UTC 原值仍在回执和时间详情内。状态从本机、已发送等待、已发布待确认到工作台接收或需处理，只有匹配回执可确认接收，人工审核另计。

以下为仓库根目录的一键双端演练，依赖 Python、项目依赖、pytest，以及已在本机 Git 对象库存在的工作台提交。输出路径必须为仓库外未使用的新目录。去掉 `--http-only` 会额外复验软限位、武装、供电、停止、启动配置、相机、报告隔离与选片等。脚本不拉代码、不启动现场程序、不写实际共享目录。没有指定 --receiver 时两项真收件器测试跳过，不能算完成双端复验。

```powershell
$out=Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString())
python -B -X utf8 acceptance/capture-live-1219/replay.py --out $out --http-only --receiver f4bd9f285b0dadacd715717e1fbe800ccbe7e882
Get-Content -Raw (Join-Path $out 'exchange.json')
```

## 完工复验

正式产品 8b549e1a8382ebd8dfb631db22856945edffb419 已推送并回读。应用源码之外的交付补充、验收结果和回放命令见 [DELIVERY.md](DELIVERY.md)。[拍五选三记录](exchange.json) 由当前真实收件器与隔离触屏桥生成。后端 309 项和 47 子项、浏览器 33 项均通过。全程禁用物理设备，未部署，未喷水。以本节和交付记录为最终状态，开工及接口阶段的“待复验”为历史记录。

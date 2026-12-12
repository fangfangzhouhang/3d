# b748f3d 基线审核

2026-12-12，fangfangzhouhang/3d，远端 main 与干净检出都是 b748f3d7f489eb739fb0a40815ee22520bbdc078（PR #48）。下文行号固定在此提交。高表示可能影响定位、判定或证据可信度，中表示局部错误或覆盖缺口，低表示提示、健壮性问题。合成图、临时目录、协议替身，只读核查安全层。未开设备。复现使用 Python 3.12、NumPy、OpenCV、Pillow、pyserial、pytest 和 Node 24。所有命令从 MicroCleaningVision 执行。

## 准入结论

四项可以独立开展离线工作。先各做一个地基修复提交，另交算法与测试。保留现行定位坐标、Z 执行适配器和模拟流程的授权边界。禁止把下面的实验结果作为实机参数。

| 任务 | 先修 | 隔离边界 |
|---|---|---|
| XY | XY-1、2、4，标识配置错误 | 由独立尺距及多帧位移解算，候选与已部署 kiosk 配置隔离。旧链 XY-5 不作真值 |
| 拼接 | S3、API-3 | 单独重建结果，失败按步数并报告原因。S5 逆映射未核验前不替代定位图 |
| 复检 | R1、2、3 | 旧脚本后图不可用作实测依据。从可比图像生成独立逐团账本，决策不派发动作 |
| 对焦 | API-1、2 | 已有冻结算法和内嵌入口。保留执行路径，另测自适应搜索及保存，不解除页面条件 |

## 安全相关，只读上报

- **G1 高，静态契约差异。** `firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md:50–51` 规定连接重建、BOOT 身份变化与位置未知处理。`microcleaning/control_system/serial/stage2_protocol.py:63` 校验身份格式，`serial/stage2_link.py:225–251,294–333`（同目录根 microcleaning/control_system）将识别结果化为布尔值，正常路径没有比较跨连接 BOOT、STATUS 和显式 DISARM。`test/test_f407_arm.py:80–105` 确切断言 HELLO、INFO、ARM 顺序，甚至覆盖重复授权状态查询，但不能证明重启失效。推断板卡单独重启时有沿用旧位置的风险。请控制负责人核对协议版本，独立验证同 BOOT 重连、异 BOOT 与未知位置场景。未改变任何安全代码。
- **G2 中，静态边界。** `microcleaning/control_system/safety/motion_gate.py:10–13,149–188,285–312` 有单段上限、位置未知、按策略校验标定、人工许可摘要和一次消费。leaves_soft_limits 是记录量，未作拒绝条件，符合文件声明。`demo/web_bridge.py:1460–1477` 的扫描行程拒绝仅在配置框存在时生效。建议将框是否配置与实际标定状态纳入现场核验，不能从预检通过推断无碰撞。
- **G3 高，证据限制，静态核查。** `demo/web_bridge.py:352–365,2306–2321` 处理主机持续武装、停止和位置失效。`microcleaning/control_system/serial/stage2_link.py:179–200` 的立即停止返回值只代表同连接写与刷新。`test/test_jog_stop.py:221–253,337–372`、`test/test_f407_arm.py:184–205` 用替身验证抢占、写锁、失败与取消。协议第 42 行 ESTOP 恒 UNKNOWN。软件回执和红绿测试无法证明硬件断能，建议保留独立现场验收关卡。

## XY 尺度、单位与调用方

以下定位相对 `MicroCleaningVision/`。扫描主链在配置有效时方向正确。桥取配置 `demo/web_bridge.py:218–221,822–830,1461–1463` → `demo/xy_scale.py:34–55` → `demo/xy_scan.py:95–102,135–153` 以 mm × 步/mm 量化各中心，按实取整的步数 ÷ 步/mm ÷ mm/px 计算偏移，定位时 `demo/web_bridge.py:1610–1615` 加坐标原点再乘回同一比例。未见把 Z 的 1000 用作 XY 或重复乘细分。下列例外说明换一个配置不能让所有路径自动一致。

| 编号、严重性和证据 | 定位、问题及证据 | 建议 |
|---|---|---|
| XY-1 高，离线复现 | `tools/kiosk/config.py:23–26` 对 local 做浅覆盖。只改 `scan.xy_steps_per_mm` 会连同基础 `scan` 的方向、重叠率和已设行程框一起替换。`demo/web_bridge.py:1457–1467` 对缺失行程框得到 None，只有存在行程框才检查各格。复现下例第一行输出仅剩尺度。模板 `tools/kiosk/kiosk.json:1` 自身默认为 null，问题出现在有自定义基础配置的部署。 | 仅对两侧均为对象的 scan 按键覆盖，显式 null 与缺省分开。测局部覆盖后行程预检仍保留原边界。 |
| XY-2 高，离线复现 | `demo/web_bridge.py:165,180–183,691–699` 的 mock 与 real 确认文案均到 `demo/jog_panel.py:224–241,274–275`，后者直接读默认值。配置 640 时 640 步按配置为 1.00 mm，弹窗却为 2.00 mm。这里只验证格式化结果，未执行运动。 | 让确认文本读取与快照相同的配置，回归检验 X/Y、Z 和默认值。确认、授权流程保持原样。 |
| XY-3 中，离线复现 | `demo/web_bridge.py:797–808,820–824,1461–1465,2154–2161,2702–2704` 同时配置顶层 500、scan 640 时，扫描拒绝，显示与采集元数据却静默按 320 估算，输出缺少配置错误标记。 | 给状态及归档显式标注配置错误，禁用可信毫米展示；不要把名义值写作已复核值。 |
| XY-4 中，离线复现 | `demo/xy_scale.py:62–68` 采用 Python 取偶，`webui/xy-scale.js:15–24` 用 JS Math.round。尺度 325 时头两档分为 32、162 步与 33、163 步。 | 统一正值档位的半步取整约定并测试小数尺度。 |
| XY-5 高，静态推断，限旧链 | `scripts/calibrate_motor_mm_per_px.py:30,363–386` 从旧 320 假设反推 mm/px，`scripts/center_object.py:30,188–189` 仍乘 320；`microcleaning/control_system/planning/stage2_geometry.py:31–42` 采用 `stage2_axes.py:28–30,52–65` 的 1600 × 1 ÷ 5。旧 `firmware/system_config/calibration/mm_per_px.json:6,15–18` 明示重建、X 约 17.01 µm/px，与 `demo/xy_scan.py:24` 的 0.2854 µm/px 差约 60 倍。桥仍在 `demo/web_bridge.py:192,293,769` 加载旧文件，但普通点动按 `demo/manual_jog.py:283–295` 直接派生步数，不能推断已发生 60 倍误动。 | 旧标定不能独立验证 XY。新算法用已知尺距解光学尺度，再用观测位移解每轴步/mm，独立存候选，隔离旧 JSON 和控制路径，待实机核验。 |
| XY-6 低，静态核对 | `demo/xy_scale.py:10` 的 Z 注释仍称待校准，`demo/workflow_focus.py:29,42` 的默认值、`webui/touch-knob.js:29–33` 的固定档位、`firmware/STM32F407ZGT6/USER/motion/motion_config.h:17` 的固件常量均与定版 1000 脉冲/mm 一致。另 `demo/web_bridge.py:1576–1579` 的乘 1000 是毫米转微米，`webui/touch-knob.js:15` 的 320 是延时。 | 修正成熟度注释并做跨端契约断言。不要把单位常数和协议上限当成 XY 尺度替换。 |
| XY-7 中，静态核对 | `test/test_scale_scan_guard_and_report.py:33–63,70–107` 验字面量、patch 全局值并重载模块，可以检出部分回归；第 96 行称覆盖 HTTP，但该段只取 snapshot。浏览器 `webui/qa/test-scale-scan-nav.mjs:122–153` 真跑 640 档、读数及预览，但走旋钮，未断言普通点动确认文字，预览仅断言大于 1300，未测配置合并和半步。 | 增加真实局部配置文件、确认文字和量化后的精确偏移回归，保留端到端既有断言。 |

离线复现 XY-1 至 XY-4。在基线的 `MicroCleaningVision/` 执行，仅读函数和临时文件。跳过桥构造，避免启动设备服务。期望观察到只剩 640、1.0 对 2.00、回退 320 与严格调用异常，以及两种半步结果。

```sh
python -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from tools.kiosk.config import load_config, local_config_path
from demo.web_bridge import Bridge
from demo.jog_panel import plan_display_lines
from demo.xy_scale import xy_step_presets
with TemporaryDirectory() as tmp:
    p = Path(tmp)/"kiosk.json"
    p.write_text('{"scan":{"xy_travel_box_steps":[-10,10,-10,10],"x_direction":-1}}')
    local_config_path(p).write_text('{"scan":{"xy_steps_per_mm":640}}')
    b = Bridge.__new__(Bridge)
    b._scan_config = load_config(p)[0]["scan"]
    print(b._scan_config)
    req = SimpleNamespace(lines=["MOVEXY 640 FWD 0 FWD"])
    print(640/b._xy_steps_per_mm(), plan_display_lines(req, {})[0])
    b._top_xy_steps_per_mm = 500
    print(b._xy_steps_per_mm())
    try:
        b._xy_steps_per_mm(strict=True)
    except ValueError as exc:
        print(exc)
    print(xy_step_presets(325)[:2])
PY
node --input-type=module -e 'import {xyGearsForScale} from "./webui/xy-scale.js";console.log(xyGearsForScale(325).map(g=>g.value).slice(0,2))'
```

## 扫描摆位与接缝

此节路径相对 `MicroCleaningVision/`。基线 `b748f3d`，离线调用计划、采集回调及原 PNG 写出路径。

| 编号与严重程度 | 证据与判断 | 建议 |
|---|---|---|
| S1 正常，实机方向待核 | `demo/xy_scan.py:95–106,124–156` 用物方视场 × (1−重叠率) 定中心间距，按绝对坐标量化为脉冲，再除以步/mm、除以 mm/px 并取整。默认 3 mm 第一行 X 步为 [0,226,451,677,902]，X 像素为 [0,2475,4938,7413,9876]。第二行 Y=151 步/1653 px，列从 4 回 0，使用物理列号计算 X。`demo/web_bridge.py:1457–1463,1510–1530,1541–1543` 将相机向右/下对应台账默认 +X/−Y，仅运动层加原点和方向，无重复换算。未见蛇形反排错误。**静态推断**，若镜像、旋转或轴向与配置不符，代码只灰度化，不能纠正。 | 后续用不对称标记验证两轴正负及相机朝向，保留原始步数和像素位置。 |
| S2 高，复现 | `demo/xy_scan.py:289–301,345–368,461–493` 只在名义位置按重叠宽度做线性羽化，未量图像错位、灰度趋势、置信度。下例两个图块实取偏移 +6 px、灰度 +20，虽无缺帧和空洞，接缝区平均绝对误差 26.3955 灰度级。默认一个 XY 名义步对应 10.95 px。**推断**，尺度误差、回程偏差及暗角会放大错缝或重影，缺少真图和运动实测，无法据此锁定实机成因。 | 用重叠区内容估计位移，拒绝无纹理、重复纹理和不可信匹配，明确标记步数回退，保留统计与原图。 |
| S3 中，复现与静态核查 | `demo/xy_scan.py:130–146,365–374,486–487` 允许零重叠。量化后相邻行距可超过图高，下例三帧均拍到，仍有 386 个透明像素。`demo/web_bridge.py:1803–1809` 仅按缺帧、停止判断 completed，静态可知该空洞不影响此状态。 | 记录空洞告警，报告区分采集完成与覆盖完整。无重叠时直接注明无法对齐，保持透明，禁止造像素。 |
| S4 中，静态核查 | `demo/xy_scan.py:264–266` 按计划原坐标裁图，`test/test_xy_scan.py:16–39,47–85,144–160` 真测顺序、PNG 标心和线性羽化，但无独立位姿扰动。`test/test_scan_workflow.py:37–63,81–103` 替换计划，用模拟台账检验符号，按同一计划生成帧，无法排除实机撕裂。 | 用独立真值和随机种子，加入偏移、照度梯度与拒识数据，按解码后的像素验证接缝。 |
| S5 高，集成约束，静态推断 | `demo/web_bridge.py:1551–1557,1609–1618` 把全图坐标加上画布原点，用统一步/mm 回算定位。若直接替换原图为局部平移后的图像但未做逆映射，目标步数会随视觉修正改变。 | 先输出独立的对齐结果，保留名义画布及回算链。待标定、真实图块和反向映射核验再考虑接入定位。 |

复现 S1–S3，在基线的 `MicroCleaningVision/` 运行。两次都用临时目录，不打开设备。

```bash
python -B - <<'PY'
from tempfile import TemporaryDirectory
import numpy as np
from PIL import Image
from demo.xy_scan import plan_scan, execute_scan
print([(t.column,t.x_steps,t.y_steps,t.left_px,t.top_px) for t in plan_scan(3,3).tiles[:10]])
scale=dict(frame_width_px=386,frame_height_px=258,pixel_pitch_mm=8*.0002854)
p=plan_scan(.9,.2,**scale)
ref=np.random.default_rng(48).integers(30,180,(258,p.width_px+6),dtype=np.uint8)
def shot(t):
    x=t.left_px+6*t.column
    return ref[:,x:x+386]+20*t.column
with TemporaryDirectory() as d:
    r=execute_scan(p,d,move_to=lambda t:True,capture=shot)
    with Image.open(r.panorama_path) as png:
        gray=np.array(png)[:,:,0].astype(float)
    print(r.manifest['missing_count'],r.manifest['uncovered_pixel_count'],
          np.abs(gray[:,309:386]-ref[:,309:386]).mean())  # 0 0 26.3954998
p=plan_scan(.1,1.3,overlap=0,**scale)
with TemporaryDirectory() as d:
    r=execute_scan(p,d,move_to=lambda t:True,capture=lambda t:np.zeros((258,386),np.uint8))
    print(p.row_offsets_px,r.manifest['missing_count'],r.manifest['uncovered_pixel_count'])  # (0,257,516) 0 386
PY
```

## 状态回读与复检

以下路径相对 `MicroCleaningVision/`。R1、R2 针对旧 Mock 场景。桥在 `demo/web_bridge.py:161-171,185-190,374-375,393-402` 只恢复 Mock 会话，写临时文件、flush、fsync 后替换。Real 不通过此文件接续，保存历史与恢复物理位置需要区分。采集组单独从 `demo/web_bridge.py:273-279` 恢复，工作流报告的同步重试另有重启测试 `test/test_workflow_archive.py:99-121`。

| 编号与严重度 | 文件与行号 | 问题、证据与建议 |
| --- | --- | --- |
| R1 中，离线复现 | `demo/web_bridge.py:231-236,283-313,378-389,1375-1400`，`webui/loop.js:118`，`webui/annotation.js:73` | 无参数 detect 的 Mock 回读保留复检记录，但丢弃返回的 SVG，且未存 step。复检重开后由 step 6、双帧可用变成 -1、双帧缺失，标注入口依赖 panorama.frame。带 artifact_id 的 mock_scan 另走 URL 恢复。建议回填两处 frame 及步骤，回归时真正关闭重开。 |
| R2 中，离线复现 | `demo/web_bridge.py:388,792-794,1015-1017,2393-2411` | reset 后保存把空全景 None 变成 {}。重启 camera.open 仍不满足预览条件（`webui/camera-view.js:16` 对 {} 判真，`demo/web_bridge.py:2452–2461` 仍会生成 Mock 帧），adjust.enter 抛 KeyError('range_mm')。建议保留空值并兼容已存的空对象。 |
| R3 高，离线复现 | `microcleaning/vision/verification.py:14,32-41`，`microcleaning/control_system/replay/replay_mcl.py:67`，`test/vision/test_vision.py:33-44` | 旧面积回放对前面积 0 给 1.0、STOP、NO_INITIAL_TARGET，后面积 -1 或 NaN 经 min/max 均变为 1.0、STOP、REPLAY_THRESHOLD_MET，可能误报。已有 100→10 正例测不到这些输入。建议先拒绝非有限、负数、零基线并转人工，保留回放 0.80 与正式逐团 0.90 的用途区分。 |
| R4 高，静态核查，功能缺口 | `说明文档/项目记忆/DECISIONS.md:56`，`demo/web_bridge.py:42-58,1894-1926,2527-2536`，`microcleaning/vision/roi_verification.py:292-308` | 桥有 90% 和按编号重试，但后面积来自 MOCK_AREA_AFTER，未列入脚本的编号默认残余 0，工作流复检沿用原图，明确标模拟。旧 ROI 已有空前景拒绝、当轮与累计面积。两者均不能替代真实前后图量测和金标准对照。建议另建逐团双判据及可重放账本，补喷仅输出建议。 |
| R5 中，静态核查，覆盖缺口 | `test/test_web_bridge.py:240-247,507-529`，`webui/docs/test_bridge_delta8.py:228-252`，`test/vision/test_roi_verification.py:91-105,258-285` | 旧桥测试确实检查了脚本两轮、报告未改和历史回读，但重启测试只看位置及会话号，未核验复检页面图源。旧 ROI 测试覆盖面积增长、边界、累计率和证据哈希。要补跨实例恢复、合成像素真值、90% 临界及金标准冲突。 |

### 离线复现 R1–R3

在 `MicroCleaningVision/` 下用安装了项目回归依赖的 Python 执行。只创建临时目录和默认 Mock。以下为基线输出，后续修复应改变异常结果。

```sh
PYTHONPATH=test python -B - <<'PY'
from test_web_bridge import BridgeTests, Bridge
from microcleaning.vision.verification import verify_area_change
from microcleaning.contracts import Observation, ExecutionReceipt
t = BridgeTests()
def reopen():
    t.bridge.close()
    t.bridge = Bridge(t.temp.name, config_path=t.config)
    t.addCleanup(t.bridge.close)
    return t.bridge.snapshot()
def show(s):
    print(s["phase"], s["step"], bool(s["frame"]), bool(s["panorama"].get("frame")), s["recheck"]["below_ids"])
try:
    t.setUp()
    t.send("camera.open")
    t.send("detect")
    t.idle()
    t.send("clean")
    t.answer()
    show(t.idle())  # recheck_decision 6 True True ['T3']
    show(reopen())  # recheck_decision -1 False False ['T3']
    t.send("reset")
    reopen()
    t.send("camera.open")
    print(t.bridge.snapshot()["panorama"], t.bridge._preview_active())  # {} False
    try:
        t.send("adjust.enter")
    except KeyError as e:
        print(e)  # 'range_mm'
finally:
    t.doCleanups()
o = Observation("o","t","now","f","img",1,1,1,(),"v")
r = ExecutionReceipt("a","mock","s","t",None,0,0,"c","i",True)
for initial, final in [(0,0), (100,-1), (100,float("nan")), (100,16)]:
    result = verify_area_change(task_id="t", pre=o, post=o, pre_area_px=initial,
                                post_area_px=final, receipt=r)
    print(result.removal_rate, result.next_route, result.reason_codes)
# 1.0 / 1.0 / 1.0 / 0.84，四次均 STOP，最后一项对应旧回放阈值
PY
```

## 桥、前端与 Z 对焦契约

下述路径以 `MicroCleaningVision/` 为根。复现使用默认 Mock、临时目录、合成帧和内存位置；Node 只渲染字符串，不代表实机可触达或点击验收。

**API-1 · 高 · 裸搜索能生成越界目标，已复现。** `demo/autofocus.py:135–155,173–192,290–306` 的窗口只由起点 ± 半窗组成，移动前只检查相对窗口、步长和行程。默认配置起点为 0 时请求 −100 µm，起点为 20000 时请求至 20100 µm。依据 `demo/xy_scale.py:10`、`microcleaning/control_system/planning/stage2_position.py:23–24`，当前 1 脉冲对应 1 µm。桥 `demo/web_bridge.py:1570–1608` 与适配器 `demo/workflow_focus.py:50–61,76–89` 另有完整窗口及脉冲边界保护，本次没有证明实机越限。建议搜索内核统一校验绝对区间，窗口越界在采样前拒绝，覆盖两端、量化和读回。原 `test/test_autofocus_frozen.py:133–162` 测了相对窗口与行程，漏了本例。

```sh
python -B - <<'PY'
from demo.autofocus import run_focus, FocusConfig
import numpy as np
class S:
    def __init__(self, z): self.z = z
    def position_um(self): return self.z
    def move_to(self, z): self.z = z; return z
    def capture_gray(self, _): return np.zeros((10,10), np.uint8)
for z in [0, 20000]:
    r = run_focus(S(z), FocusConfig.from_config())
    print(r['reason'], [m['requested_z_um'] for m in r['moves']])
PY
```

**API-2 · 高 · 焦点记录写失败仍展示成功，已复现。** `demo/web_bridge.py:1694–1719,1729–1735` 写入异常后仅附加 `record_error`，仍发布 `focused`、`Z_focus` 和 `attempt_id`；模拟流程检查焦点与微调关联，不验证记录存在。`webui/loop.js:150–155,177–186` 未展示保存失败。下方复现实得 `focused`、315 µm、`record=None`、`record_error=File exists`。建议保存失败发布失败态、清空可用焦点并提示核验路径，补磁盘故障回归。此问题与正常保存后是否恢复完整工作流独立。

**API-3 · 中 · 扫描异步失败可能卡在扫描态，已复现。** `demo/web_bridge.py:1497–1504,1537–1546` 先置 scanning 后写图和清单，`demo/xy_scan.py:423` 创建目录失败向外抛出，`demo/web_bridge.py:1078–1089` 只记录错误和清 busy，结果为 `busy=False, phase=scanning`。`webui/pages.js:46–53,58–71` 扫描态不显示预设，`demo/web_bridge.py:2466–2480` 只接收 live 的 detect 或 review 的 rescan。停止后复位仍有出口，无法从该态直接重试。建议捕获扫描失败，明确处理不完整记录与返回待扫描，保留已有停止状态，不自动重试运动。

API-2、API-3 共同复现，命令从项目目录执行，`test_workflow_focus` 仅借用合成目标和 Mock 确认辅助函数。

```sh
PYTHONPATH=test python -B - <<'PY'
from test_workflow_focus import _prepare_target, _pixels, Bridge, send, answer_until_idle
from pathlib import Path
from tempfile import TemporaryDirectory
for name in ['scans','focus']:
    with TemporaryDirectory() as tmp:
        b = Bridge(Path(tmp)/'out', config_path=Path(tmp)/'kiosk.json', timeout=6, tick=.01)
        try:
            (b.root/name).touch()
            if name == 'scans':
                send(b,'zero'); answer_until_idle(b); send(b,'camera.open')
                send(b,'arm',{'mode':'session'}); send(b,'detect',{'size_mm':3})
            else:
                t = _prepare_target(b,_pixels())
                send(b,'arm',{'mode':'session'}); send(b,'target.focus',{'id':t})
            s,_ = answer_until_idle(b)
            print(name,s['busy'],s['phase'],s['error'],s['target_focus'])
        finally:
            b.close()
PY
```

**API-4 · 中 · 对焦入口依赖扫描类型，渲染已复现，现场原因待验。** `webui/pages.js:41–55,85–92` 把“扫描合成全图”与“MOCK 全流程”分开，`webui/loop.js:29–35,156–165,184–191,254–273` 只在 review 且实机模式或 mock_scan 时渲染对焦卡。脚本演示下没有此卡；`demo/web_bridge.py:2466–2472,2498–2499,1588–1608` 的无参模拟 detect 也不走扫描分支。实机需要有效目标、相机、Z 下限位、完整窗口、坐标和持续武装，不能据卡片存在推断现场通过。建议明示流程差异，补从扫描到对焦卡的端到端回归，保持所有放行条件。原 `test/test_workflow_focus.py:34–64,80–106,111–151` 直接放入 panorama，覆盖 Mock 指令、目标变更失效及替身限位错误，不覆盖页面导航或扫描生成的真实坐标；`test/test_autofocus_frozen.py:41–67` 确实读取 PNG 并断言峰值误差和行程。

```sh
node --input-type=module <<'JS'
global.HTMLElement=class{}; global.customElements={define(){}};
const {reviewHTML,usesWorkflowWorkspace}=await import('./webui/loop.js');
for (const evidence of ['synthetic_ui_scenario','mock_scan','real_scan']){
  const s={mode:evidence==='real_scan'?'real':'mock',phase:'review',panorama:{evidence},targets:[]};
  console.log(evidence,reviewHTML(s,{workspace:usesWorkflowWorkspace(s)}).includes('data-action="target.focus"'));
}
JS
# Node 24.22.3 顺序输出 false、true、true。
```

**API-5 · 低 · 异步请求悬挂时同一按钮可能持久禁用，静态推断。** `webui/app.js:243–262` 发送 `/api/intents` 时的协议、令牌、请求 ID 与 `demo/web_bridge.py:36,2273–2281,2593,2723,2740–2747` 对应。常规非 2xx 的 `message/error` 会提示并在 finally 清理 pending；无超时的 fetch 若一直未返回，finally 也未执行。建议超时后先刷新状态、提示待核验，禁止自动重放控制请求。

## 基线重复性附记

第零步报告的六段脚本均已在干净的 b748f3d 复跑，结果与各节示例相符。完整回归的后续观察如下。这里保留首次失败以便区分历史问题与本轮改动。

- **T1 中，间歇性，原因待核。** Python 与浏览器并发的一轮基线中，`test/test_web_bridge.py:311–313,340–342` 在微调归零后遇到位置未知，`test/test_workflow_focus.py:82–94` 对焦状态得到 failed。相同测试在隔离 CPU 的原套件中通过（974 主测试、396 子测试）。`webui/qa/test-scale-scan-nav.mjs:211–217` 在一次扫描后读到 live，`webui/qa/test-touch-knob-bridge.mjs:173–176` 一次等待 known 超时，首轮 47/49，两项同版单独重试 2/2。推断时序或负载有影响，尚不足以确定根因。建议失败时留存经脱敏的状态、错误码和回执序列，将前置归零与扫描结果单独断言。不得通过放松产品门禁或跳过原断言消除失败。
- **T2 低，环境复现。** `test/data_learning/test_run_archive.py:35–41,235–239` 和 `microcleaning/data_learning/run_archive.py:128–137` 要求归档在仓外，源代码在可识别的仓内。云端 /tmp/.git 令默认临时目录被视为仓内，31 项失败。改 TMPDIR=/var/tmp 后仅解压源码又使仓库拒绝用例失去 .git 前提。建议在真实临时克隆执行，保留归档检查。
- **T3 中，环境复现。** `demo/run_package.py:89–115` 通过独立浏览器导出合成 SVG，`webui/qa/test-scale-scan-nav.mjs:315–321` 校验离线文件。系统 Chromium 156 的命令行截图超时，Playwright 打开测试自产的 file:// 报 ERR_BLOCKED_BY_ADMINISTRATOR。切换到 Playwright 1.62 配套 Chromium Headless Shell 151 后导出和离线校验通过。建议测试环境显式设置 MCV_IMAGE_BROWSER 和 MCV_QA_BROWSER 并检查浏览器版本。没有在仓库中替换截图、修改策略或调整断言。

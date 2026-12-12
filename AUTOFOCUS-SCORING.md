# 逐目标自动对焦 · 离线验收

基线 `b748f3d`，分支 `feat/autofocus-scoring`，2026-12-12。所有量化结果来自合成像素、虚拟位置、Mock 桥或既有串口替身。没有连接相机或控制板，没有验证实物焦点、机械回差、运行时长或页面触达。

**启用范围**　`FocusConfig.from_config({"search_mode": "adaptive"})` 显式启用自适应候选。旧桥仍调用无参配置，沿用冻结的 25 / 5 µm 搜索和拉普拉斯方差。现场启用前要用本机焦栈重新选参数和评分方法。旧页面在全流程扫描后才渲染对焦卡，默认脚本演示不会显示。本次没有新增页面或更改放行条件。

## 一键复现

在分支根目录执行以下命令。使用仓库原有视觉、串口依赖和 pytest，实测 Python 3.12.14、NumPy 2.3.5、OpenCV 4.14.0、pyserial 3.5、pytest 9.2.0。依赖清单见 `MicroCleaningVision/requirements/perception-opencv.txt` 和 `requirements/control-serial.txt`。

```sh
cd MicroCleaningVision && python -B -m pytest -q -s test/test_autofocus_scoring.py test/test_focus_guardrails.py test/test_autofocus_frozen.py test/test_workflow_focus.py --tb=short
```

实测 **70 通过**，环境的 anyio 插件有一条 pytest 弃用警告。`-s` 输出评分序列、噪声比较、绝对误差与收敛统计。临时目录由 pytest 管理，程序不扫描串口、不需要硬件。以下路径以 `MicroCleaningVision/` 为根。

## 合成验收

评分对象为 96×128 单通道 uint8 图像，7×5 像素棋盘格调制亮度，角落照度约为中心的 70%。依次施加高斯模糊 σ = 0、0.5、0.8、1.2、1.6、2、2.5、3、4 px。加噪组在模糊后逐帧独立加入标准差 12 灰度的高斯噪声，截断到 [0,255]，用 NumPy 的种子 0 至 31。每个相邻档严格递减才计一对。

| 评分方法 | 无噪首末值 | 无噪递减对 | 加噪递减对 |
|---|---|---:|---:|
| 拉普拉斯响应方差 | 14039.7 → 2.0 | 8/8 | 220/256 |
| Tenengrad，横纵 Sobel 梯度平方和的像素均值 | 121379.36 → 53.62 | 8/8 | 256/256 |

两种分数的量纲不同。此批噪声下 Tenengrad 的排序较稳，选作自适应初值。单像素交替棋盘等特殊纹理可能让 Sobel 梯度为零，须用真实目标对照。拉普拉斯方差在重噪下出现 36 次相邻不递减。

起点 400 µm，已知焦点相对偏移 −42.75、−28.25、−10.5、0、1.5、8.75、16.25、32、44.5 µm，分别向上和向下单向逼近。每套方法每类 18 例，共 72 次，全部给出焦点。两种方法在这些样本上的误差和步数相同。计数含回程、预置、最终逼近和复拍，帧数与移动指令次数分开统计，均无真实等待。

| 模型 | 每种方法的平均绝对误差 | 最大绝对误差 | 每次虚拟移动指令数 | 每次取帧数 |
|---|---:|---:|---:|---:|
| 散焦图，σ 为离峰距离 µm 除以 3 的像素数 | 0.3889 µm | 0.75 µm | 48–49 | 44 |
| 模拟高斯曲线，灰度振幅随 Z 变化，宽度参数 7 µm | 0.2778 µm | 0.50 µm | 48–53 | 44–48 |

模拟曲线仍逐帧生成图像并由生产评分函数计算分数。振幅为 `round(90 * exp(-0.5 * ((z - peak) / width) ** 2))`。本轮自定的单峰回归门槛为最大误差 ≤1 µm、≤64 次移动、≤50 帧，仅适用于上述样本。未用模拟结果推定实机定位精度。

**宽峰与采样相位压力测试**　Tenengrad，峰位从 352 µm 起每隔 0.75 µm，止于 448.75 µm，每档宽度各 130 例。宽度 2.55、7、18、38 µm 分别通过 130、130、129、111 例。合计 **500/520** 返回焦点，已返回的最大误差 0.75 µm。另 20 例大多是靠近搜索窗边界的宽峰，一侧分数下降不足 15%，返回 `coarse_relative_prominence` 且焦点为空。没有降低判据来补通过率。

**漏峰反例**　合成振幅 `50 G(412.5, 2.55) + 25 G(350, 6)`，其中 G 为峰值为 1 的高斯函数，两个参数分别为中心位置与标准差，单位 µm。冻结 25 µm 粗步曾在此例置信度 1.0 选中次峰 350；自适应档两种评分均选 412，误差 0.5 µm。置信度是所采样曲线的相对突出度，不提供跨越未采样峰的保证。

## 接口和失败语义

- `demo/autofocus.py` 的 `score_gray(gray, config)` 接受整图或配置中的 ROI。无效像素类型、空图或越界区域会失败。
- `run_focus(source, config, cancelled=...)` 使用原 `FrameSource` 接口。位置和步长为 µm，虚拟源提供 `position_um()`、`move_to(z_um)`、`capture_gray(settle_seconds)`。逐次记录 `samples`、`moves`、`travel_um`、`settings` 和自适应各轮 `refinements`。合成数据源见 `test/test_autofocus_scoring.py`。
- 先按 `stage2_position` 的 [0,20000] 脉冲与 `xy_scale.Z_STEPS_PER_MM` 的 1000 脉冲/mm 换算绝对范围。起点不足完整搜索窗即拒绝，默认自适应合法起点 [60,19940] µm。每次量化前后、每段请求前后、取帧后均查窗口。行程不足、回读失真、取消、平坦、边缘、竞争峰或末帧分数跌落时均不返回焦点。异常回读不写入有效位置。没有修改运动关卡、ARM 或急停链。
- 每轮找连续高分带，取其中心附近实测点，比较带外两侧突出度。根据上一轮步长和高分带宽共同确定下一轮步长，取整数 µm，限制在最小步长和精扫上限之间。宽度参数 4 与 38 µm 的合成曲线分别得到 6→2→1 和 6→3→1 µm。各轮同向取样，最终从同一方向重新逼近选中点并复拍。回放只取记录过的焦面，容差不超过本轮半步。稀疏焦栈可能直接报 `replay_plane_missing`。
- `save_focus(path, target_id, report, evidence="synthetic")` 接受已成功逼近并留有采样记录的离线结果，也支持 `evidence="offline_replay"`。同目录临时写入后原子替换 JSON，包含目标 ID、`Z_focus`、`z_focus_um`、`unit="um"`、完整曲线、证据类别和 `physical_effect_verified=false`。不同轮次应由调用方分配不同路径。无效结果不覆盖旧记录，写入错误抛给调用方。没有将候选写回机器位置。
- `demo/web_bridge.py` 的既有目标记录若保存失败，成功候选改发 `failed / focus_record_failed`，清除可用 Z 并提示检查存储。原有失败/取消原因保留。桥的后续会话恢复问题仍按审核报告单列。

以下示例从项目目录使用已有 B1 离线焦栈。B1 边车的 `stage_z` 单位为 mm，应确保同组文件坐标唯一、有完整窗口且精扫不缺层。

```python
from demo.autofocus import FocusConfig, ReplayFrameSource, run_focus, save_focus

config = FocusConfig.from_config({"search_mode": "adaptive"})
source = ReplayFrameSource("my_focus_stack")
report = run_focus(source, config)
if report["status"] == "focused":
    save_focus("output/offline/T1-attempt01.json", "T1", report, evidence="offline_replay")
else:
    print(report["status"], report["reason"])
```

## 参数整定与现场待验清单

`demo/autofocus_defaults.json` 提供基础配置，显式选择 adaptive 后加载 `demo/autofocus_adaptive.json`，最后应用调用方覆盖项。记录中的 `settings` 是生效配置。以下为待整定初值，既有上限、软限位与 `calibration_status` 保持约束。

| 参数 | 初值与整定办法 |
|---|---|
| `search_mode`、`score_method`、`roi_px` | 先对同一焦栈离线比较 frozen 与 adaptive、两种方法，选有细节且不会跨帧移出的 ROI，避开高光与暗角。整图默认 null，矩形为 x、y、宽、高，单位 px。 |
| `search_half_window_um`、`coarse_step_um` | ±60、6。按实测定位漂移和景深重新确定范围，用密集真焦栈按各相位降采样，检查窄峰及副峰漏检后再选粗步。 |
| `fine_half_window_um`、`fine_step_um`、`min_step_um` | 首轮精扫半窗至少 12，步长上限 3，下限 1。核对同向回读和图像重复性，无法分辨小步时提高下限。 |
| `refinement_ratio`、`samples_across_peak`、`refinement_padding_steps` | 2、3、2。用宽峰与窄峰比较缩步速度，增加带宽内采样要求可减小步长；按带外两侧下降程度调整留边。 |
| `peak_band_fraction`、`min_coarse_prominence`、`min_fine_prominence`、`min_final_score_fraction` | 0.97、0.15、0.03、0.90。用静态噪声、双峰、空白与真实目标重复数据比较误判率与拒绝率，验证末次逼近后复拍能发现偏移。 |
| `approach_direction`、`takeup_um`、`settle_seconds`、`frame_timeout_seconds` | up、5 µm、0.15 s、2 s。经另行授权后才能实测反向间隙、余振和新帧延迟。固定曝光、增益、照明并检查饱和。 |
| `readback_tolerance_um`、`replay_max_sample_offset_um` | 0.001、2.5。前者检查位置账本的一致性，后者根据焦栈实际间隔收紧，不能拿作机械重复定位精度。 |
| `max_samples_per_phase`、`max_refinements`、`max_move_um`、`max_travel_um` | 每轮 201 帧、最多 5 轮细化、单段 100 µm、累计 600 µm。先用模拟源核对总行程和帧数，超预算即停止。 |
| 既有外围参数 | `max_xy_step_pulses`、`max_xy_travel_pulses` 沿用桥预算；`max_views` 不参与 Z 精修。仅在替身测试里改变 `mock_peak_offset_um` 和 `mock_blur_scale_um` 以构造散焦。 |

实机待验还包括下限位和坐标参考、ARM 与停止响应、正反向回差、末帧稳定性、不同纹理与照度、磁盘写入失败提示、重启后记录可追溯性。应保留独立验证焦栈，分别统计失败、误焦和用时，不能只统计给出焦点的样本。

## 迭代留痕

| 顺序 | 实测与修正 |
|---|---|
| 1 | 基线叠加新回归 `test_focus_guardrails.py`，8 失败、2 通过。起点 0 和 20000 的裸搜索分别请求 −100 和 20100；临时存储路径冲突仍显示已对焦。 |
| 2 | 地基提交 `5e13829` 检查绝对窗口和回读、拒绝无记录焦点。新增回归与旧冻结、桥流程合计 33 通过。 |
| 3 | 两种评分、自适应、保存首版 21 通过，合并定向套件 54 通过。压力试验发现仅切模式沿用 25 µm 粗步时，宽度 7 的 130 例全被累计行程拦截。增加独立初值配置，保持原预算，原组复测 130/130，评分套件 21 通过。提交 `348e105`。 |
| 4 | 增加噪声、宽度、极端整数、坏记录和无效参数测试后 32 通过、5 失败。修复了空采样仍可保存、巨大整数溢出和最小步长等于粗步等情况。宽峰失败位置曾被测试假定必须偏离 ≥40 µm，实测 39.75 µm 已触发，改为逐帧核验真实边缘下降幅度，保持拒绝和成功数断言。 |
| 5 | 提交 `4c224b1` 的四个定向文件 70 通过，复现命令见上。未改变旧测试、固件和运动授权。 |

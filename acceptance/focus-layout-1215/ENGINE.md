# 起点附近对焦与低信心回位 · 离线算法记录

基线 `4d4bae31555ceaa540dc0451566ad62359694a12`，分支 `feat/kiosk-focus-recovery-20261215`。选择 `FocusConfig.from_config({"search_mode":"robust"})` 开启。无参配置仍是 frozen，原 adaptive 入口及旧结果的保存校验保留。产品是否选择新模式由桥决定。未连接、枚举或部署设备。

## 本次处理的问题

现场留有 200 µm 起点和 9 个粗扫分数，最高为 125 µm 的 13.8。105 µm 的 13.4 已进入 97% 高分带，左肩仅下降 2.90%。即便用曲线最低分 11.8 衡量，总降幅也只有 14.49%。这些数据不足以通过原来的两侧 15% 粗扫突出度。现场缺原帧，不知道更密的曲线、曝光波动、微小目标区域和真实机械位置。

`test_sparse_field_numbers_are_a_controller_probe_not_a_camera_replay` 用这九个数作分段线性插值，辅助通道也注入同值。新策略 35 次虚拟采样、累计 385 µm，回到 125 µm，保留 `low_confidence / fine_peak_at_sweep_edge`，焦点字段为空。这只检查搜索和回位逻辑。插值不增加真实观测，不能证明实机可恢复。

## 实现与拒绝条件

- `demo/autofocus.py` 沿用统一执行器。首帧在起点拍摄，进度为 0/0。其后按实际将要执行的非零移动更新当前阶段的已知段数，新增采样段时总数会增加。所有移动经过原读回、停止、单段和累计行程检查。初始位置仍须留足 ±100 µm，单段上限 100 µm，累计 600 µm，每阶段至多 201 帧。采用原方向与 5 µm 预置，未改变固件、授权、曝光、等待或限位。
- `demo/autofocus_robust.py` 首轮在 ±12 µm 内以 6 µm 间隔取样。近场近乎平坦时，先在间隙补 3 µm 样本，仍无方向则在原窗口分侧探测。外侧稀疏段见连续两次显著回落便结束该段，随后补查最佳邻域。存在上升趋势时只延展尚未取得下降证据的一侧或两侧。粗扫有竞争峰时保留拒绝权。精扫在高分带中心附近按 1 µm 取样，并在较远两肩用 3 µm 补点。预留安全回位行程，预算不足时跳过未开始的可选扫描。
- 大图以 25 个固定原生块、起点选择的至多 4 个细节块（各 112×112）和覆盖全幅的四分之一宽高图共同测量。细节块整轮固定。原生 Sobel 平方梯度与轻度平滑后梯度都要有峰。两侧还须观察到高频占比相对峰顶下降至少 1%，避免只改变亮度或对比度的峰。保留 97% 高分带、两侧 15% 粗扫及 3% 精扫突出度、至少 90% 回焦得分。补点可以提供漏采的峰值，合并曲线仍须达原粗扫门槛。
- 正式焦点须单向重新逼近，然后连续两次调用原取帧接口。两次都要通过主分、辅助分及空间结构签名比对。新帧来源和时序保障归取帧接口。离线 PNG 回放会重复读取同一文件，无法验证时序。保存前复核轨迹、阶段、观测与移动对应关系、两路判据和末帧。
- 仅光学低信心或未开始的可选段会触发行程预算内的回位。粗细两次支持、两侧均有下降且优于起点的弱峰可作回位候选，其余尽量回起点。记录 `recovery_target`、`recovery_z_um`、`recovery_verified`。复拍一致只表明与回位参考相符，`z_focus_um` 仍为空。停止、失电、撤权、限位、读回异常或取图失败直接退出，回程本身若受阻也不重试。
- 原因沿用 `coarse_` 或 `fine_` 加 `flat_curve`、`peak_at_sweep_edge`、`multiple_competing_peaks`、`relative_prominence`。另有 `coarse_unstable_texture`、`fine_inconsistent_peak`、`final_score_drop` 和 `final_score_unstable`。设备与授权异常保留原失败码。

## 同源合成对照

`test/test_focus_recovery.py` 的 `compare()` 使用 96×128 纹理，按离焦距离除以 1.5、3、18、30 生成高斯模糊，σ 上限 9 像素。峰偏移 −15、−8、−3、0、1.5、3、9、15 µm，双方向，共 64 个相同输入。误差仅统计返回焦点的用例，其余统计含拒绝。取帧数包含起点和验证，移动数含预置与回位。没有模拟电机和相机耗时。

| 模式 | 返回焦点 | 误差 ≤1 µm | 平均 / 最大绝对误差 µm | 帧数中位 | 移动中位 | 行程中位 µm | 离起点最远距离中位 µm |
|---|---:|---:|---:|---:|---:|---:|---:|
| frozen | 56/64 | 24/64 | 1.393 / 4 | 20 | 25 | 520 | 100 |
| adaptive | 64/64 | 64/64 | 0.0625 / 0.5 | 57 | 61.5 | 377 | 60 |
| robust | 64/64 | 64/64 | 0.125 / 1 | 27 | 28 | 135 | 24 |

这批数据中，robust 比 adaptive 少采样，宽峰误差略大。相比 frozen，robust 近场行程更短，同时多拍了若干帧。仅凭段数和行程不能推断实机墙钟时间。纯平场与起点严重离焦可能在局部产生同样信号，故允许有界远探，完全平坦的合成图仍会用到 26 帧、514 µm 并回起点。局部采样不保证发现所有远处竞争峰，极窄峰、方向回差、弱纹理、高光、噪声和运动模糊仍需实拍验证。

3088×2064 离轴反例在横坐标 400、纵坐标 300 放置 128×128 纹理，常规 25 个原生块全部漏掉目标。近峰由起点选区覆盖。远峰 125 和 128 µm 两例均从 200 µm 启动，前 10 帧完全无纹理，靠全幅层重新捕获，误差不超过 1 µm。均为人工合成。

本机 i7-14650HX、OpenCV 4.13.0 单线程，无 GPU。3088×2064 单通道 uint8 固定随机图，预热 8 次、测 80 次。签名修复后，细节块定位中位 5.32 ms、P95 5.69 ms，仅起点一次。逐帧评分中位 15.14 ms、P95 16.00 ms。计时仅包含计算，不含相机、采图等待、运动、页面与存储，不可外推到现场微型电脑。

## 独立审查后的弱纹理修正

独立复核在 `6603519` 发现，若每次取帧都重新生成 127–129 灰度的随机噪声，并随 Z 改变模糊强度，20 个种子里有 10 个误报成功。能量曲线可以复现，像素结构却不复现。旧实现先缩成 12×12 的 8 位图，微小灰度差被舍入，全部为零的签名反而相互吻合。

现在逐块去均值，用浮点面积平均保留亚灰度差。若区域平均完全抵消，则改看每格一个固定原生像素，采样位置跨帧固定。对每块取 0 和 1 的较少位数，再跨块相加。两帧总数中较小者必须大于零，异或位数不超过该值的一半。均衡图案最多允许 25% 的差异，稀疏图案按实际特征收紧。全零、全一或仅由均匀块拼成的签名不能证明一致。运行时复拍和离线保存共用这一检查。九点插值用例仍回到 125 µm 且无有效焦点，其签名没有图像依据，故 `recovery_verified=false`。

新测试 `test_independent_quantized_noise_with_smooth_z_response_is_not_a_target` 用 5 个幅度及各 20 个相同编号的种子生成 100 组独立逐帧噪声，结果均为低信心。其中原反例的 20 组有 10 组在末帧结构验证拒绝，另 10 组在更早的光学判据拒绝。`test_persistent_detail_survives_a_flat_thumbnail_but_empty_proof_cannot_be_saved` 保留同一张弱纹理或周期纹理，二者都能在 403 µm 对焦；将所有签名改成全零或全一均拒绝保存，原记录保持不变。上述近峰对照和离轴远峰也已复跑。此处未测半固定传感器噪声、坏点或实际样品照度。

## 离线复跑

在仓库根目录的独立 PowerShell 会话执行。以下 7 个文件共 134 项通过，新增 47 项。覆盖旧档、单向逼近、近峰及宽峰、双峰与边界、对比度和噪声、末帧换图、离轴远峰、预算、取消与保护中断、合成 PNG 回放和篡改拒绝。串口与枚举由仓内拦截器禁用。共享 pytest 临时目录曾报权限错误，以下按次使用独立路径。

```powershell
$env:PYTHONPATH=(Resolve-Path acceptance\power-focus-1214).Path+';'+(Resolve-Path MicroCleaningVision).Path
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$tempPath=Join-Path $env:TEMP ('mcv-robust-'+[guid]::NewGuid().ToString('N'))
Set-Location MicroCleaningVision
python -B -c "import serial, sitecustomize, pytest, sys, cv2; assert serial.Serial.open is sitecustomize.blocked; cv2.setNumThreads(1);sys.exit(pytest.main(sys.argv[1:]))" -q -p no:cacheprovider --tb=short --basetemp=$tempPath test/test_focus_recovery.py test/test_autofocus_scoring.py test/test_autofocus_frozen.py test/test_focus_competition.py test/test_focus_progress.py test/test_focus_guardrails.py test/test_workflow_focus.py
if ($LASTEXITCODE -ne 0) { throw '定向测试失败' }
python -B test/test_focus_recovery.py
```

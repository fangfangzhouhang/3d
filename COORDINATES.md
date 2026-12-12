# 显影工作流坐标与证据契约 v1

本契约约束六步工作流及分析工具。保留 mcv_xy_scan_v1 与既有设备接口，不迁移旧报告。

|字段或空间|单位、原点与用途|
|---|---|
|stage_origin_steps、stage_directions|扫描开始时的 XY 账本整数脉冲与各轴符号 ±1，属于该次人工参考会话。未知、断线或重开不续跑。|
|nominal / panorama.png|名义全图左上角为原点，向右、向下为正。人工形状用全图 px，中心 gx、gy 为全图 mm。预览按原始宽高比例换回，不能把屏幕 px 直接当全图 px。|
|canvas_origin_mm|首帧中心到名义全图左上角的物理偏移。每轴目标脉冲为 origin + direction × round((g + offset) × steps_per_mm)，方向只加一次。保持原桥换算与舍入。|
|mcv_xy_scan_v1.calibration|扫描时冻结的视场、像素大小和单一 steps_per_mm。旧图用原清单，不追溯套用新配置。标定记录版本以 schema 和测量摘要识别。|
|XY 候选|两轴分别存 direction、steps_per_mm、um_per_pixel、重复性、图像摘要、尺号、证据类型。光学尺度与步数参照配置。不得平均双轴或将图像移动符号当作台面方向。人工批准须绑定候选摘要、旧值、新值、操作者和 UTC。当前 v1 定位只读既有配置，双轴迁移需独立验证。|
|aligned / review.png|原点为对齐后外接画布左上角。alignment.json 的 origin_px、每格位置只供复查。for_positioning=false。禁止据此标点、反推台面、自动喷射或写回原图。|
|Z|位置账本为整数脉冲。Z_focus、z_focus_um、焦栈曲线为 µm。照片 stage_z、z_focus_mm 为 mm。µm = 1000 × mm，脉冲换算取 xy_scale.Z_STEPS_PER_MM，范围取 stage2_position 的软限位。ROI、曝光、光强与目标改变须重新检查。|
|复检与报告|前后图与金标准在同一像素空间，固定 ROI 为左上 x、y、宽、高。保存 run_id、target_id、capture_id、轮次、来源、原照摘要和比较依据。removal_rate 为比例，显示为百分数；旧脚本 rate 已是百分数。未知用 null。判定与操作者决定分开，结果不携带动作许可。|

归档以原包 sha256.json 定义成员。派生图另存于运行目录之外并以运行编号和原清单摘要关联。无信号、缺图、失焦、未配准、无金标准或证据损坏时，显示未知或待复核，允许记录原因并结束报告，禁止伪造测量或恢复武装。模拟喷射永远不证明材料去除或结构完好。

# 自动对焦整次授权独立复核

2026-12-15，分支 `feat/autofocus-run-authorization-20261215`，基线 `4d4da3623d7668d1587b06564af96a61ea4d3b57`。复核对象为该分支当时的工作树，含新增模块。依据《大创-施工单-自动对焦整次授权-20261215》。初审两项 P1、一项 P2 在更新版离线复核中均未复现。没有改动固件。

## 三个独立反例

| 问题及触发方法 | 初版观察 | 本次复核 |
| --- | --- | --- |
| P1 状态流断开，控制请求仍可到达。在 Node 中取 `webui/app.js` 的实际 `send` 方法，置 `online=false`，用替身拦截 fetch，先拒绝、再接受停止请求 | 点击停止产生 0 个请求 | 依次调用启动对焦、停止、重试停止，返回 false、false、true。只发出两次 stop，第一次明确提示“停止未确认，请立即核对现场并重试停止”。失败时保留弹窗。页面反例见[交互测试](../../MicroCleaningVision/webui/qa/test-autofocus-run.mjs) |
| P1 在第 5 次假板 ARM 后、发运动指令前触发上限位。另测确认后下调单段软件限额和发令前授权超时 | 4 段已发，记录却为 0 移动、0 采样，原因被 STALE_SCAN_Z 覆盖 | 上限位报告 Z_UPPER_LIMIT，5 段尝试，4 段有完成高度，末段未完成，保留 3 个样本，无有效焦点。收紧软件限额得到 Z_SOFT_CAP，0 段完成。第 2 次 ARM 后超时得到 Z_GUARD_REVOKED，仅首段完成。见[整次授权测试](../../MicroCleaningVision/test/test_focus_run_authorization.py)与[桥的结果处理](../../MicroCleaningVision/demo/web_bridge.py) |
| P2 精扫宽峰分数依次为 8、55、100、99、98、65、9。高分带中心与最高分样本不同 | 回位期间仍展示最高分采样高度 | 独立调用实际规划器和合成栈，最高分为 395 µm，选定 400 µm，回位所有事件均为 400 µm，最终焦点 400 µm。粗扫 8 段、精扫 8 段、回位 2 段。页面区分“峰值采样”和“回焦目标”。见[进度测试](../../MicroCleaningVision/test/test_focus_progress.py)、[规划器](../../MicroCleaningVision/demo/autofocus.py)和[曲线组件](../../MicroCleaningVision/webui/six-step.js) |

## 施工单核对与复跑

在 `MicroCleaningVision/` 下独立串行执行以下命令，使用新建的隔离临时目录。20 项通过，7.68 秒。测试替换串口并禁止真实打开和枚举。

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -B -m pytest -p no:cacheprovider -q test/test_focus_run_authorization.py test/test_focus_progress.py
```

- 读回模拟成功记录，1 次确认，25 段完成，20 个样本，最终 315 µm。新一轮要求新确认，旧编号被拒绝。拒绝新一轮后没有追加运动。
- 在假板 BUSY 回读被拦住期间分别触发停止、解除武装、闲置超时。同一连接在放行回读前收到 STOP，未发下一段。另覆盖确认前停止、采样间隙中断、供电中断计数变化、控制板重启与取帧异常。
- 段数按阶段计算，包含定位拆段及回位，排除零位移。下一次精扫范围依赖上一步测得的峰位。固定及自适应策略、两种接近方向的事件均核对了实际移动数。

## 供电异常的补充复核

桥更新后，仅在独立临时目录复跑 `test_guard_changes_after_second_board_arm_before_write[loss]` 和 `[reboot]`，2 项通过，1.04 秒。两项属于上面的 20 项，不重复计数。假板分别在第二次 ARM 后递增断电计数、改变启动标识。两次均只发出首段，失效后无有效焦点，提示重新归零并武装。

逐一比对 `focus/*.json` 和失败段的 `jog/*/stage2_receipt.json`。两份对焦文件的 `reason` 都是 `MOTOR_POWER_REFERENCE_LOST`，不再将保护性停止归责于人工。`motion_reason=OPERATOR_STOPPED` 与原始回执 `error.reason_code` 一致，原始回执另有 `motion_attempted=false` 和 `STEP_STOPPED`。具体触发源由回执 `error.detail` 区分，断电计数变化为 `MOTOR_POWER_LOST`，控制板重启为 `MOTOR_BOARD_RESTART`。对焦文件的汇总原因本身不区分这两种故障。

## 证据边界

以上为假板、合成图与前端函数替身。Node 独立复核仅验证请求和提示，未独立复跑浏览器或真人触屏。未断言网络完全中断时命令可达、设备机械停稳或物理焦点精度。没有连接或枚举设备，未部署、烧录或合并。Muse 复验和 ark 现场裁决仍待完成。

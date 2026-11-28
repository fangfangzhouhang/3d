# 旋钮持续武装会话与合并封顶修复

2026-11-28。工作树为 `D:\大创\wt-knob-session`，分支为 `feat/knob-session-arm`，基线为 `0033c6e0b3c78dcceabb26f406b562ed69dfc71f`。实现提交为 `47add78bdfa40f8763e7d394d7f3f6670ea68466`，本文件随交付记录提交。

## 生产与测试文件

- `MicroCleaningVision/demo/manual_jog.py`、`demo/jog_panel.py`、`demo/web_bridge.py`。在当前活动控制器上保存武装模式和计时。Web `arm` 缺省或 `{}` 仍只授权一笔，精确 `{"mode":"session"}` 才进入会话。其他参数返回 `INVALID_ARGS`。XY/Z 逐笔沿用原人工确认。
- `MicroCleaningVision/webui/touch-knob.js`、`webui/knob-test.js`。旋钮页提供「武装（持续）」和「一次性武装」，显示桥返回的 `arm_mode` 与空闲秒数。删除自动补武装。待发显示和发送共享同一封顶公式。
- `MicroCleaningVision/test/test_web_bridge_arm_session.py`。注入时钟、使用 Mock F103，覆盖两轴连续点动、一次性武装、超时、失败和异常解除、未知位置、流程隔离、状态字段和停机。超时测试无需等待 15 秒。
- `MicroCleaningVision/webui/qa/test-touch-knob.mjs`、`webui/qa/test-touch-knob-bridge.mjs`。覆盖上限、恢复、状态窗口、连续武装、恢复中途换会话及重叠请求。
- 工作树根 `DELIVERY.md`、六份项目记忆、`MicroCleaningVision/project_state.yaml` 和两份进度日志同步本分支的软件结果。

## 会话与拒绝码

- 会话最后一次 arm 或 jog 启动后空闲 15 秒解除。state 和意图入口惰性检查，发送确认与运动继续走既有 worker。state 中 `arm_idle_remaining_s` 向下取整，非 session 为 `null`。超时后的 XY/Z 请求都返回 `JOG_NOT_ARMED`。一次性 XY 未武装仍走旧 worker 返回通路。
- 显式 disarm、STOP、reset、未知位置、失败及已有流程解除会终止会话并记录原因。忙时 disarm/reset 立即解除会话，既有 `BUSY` 仍表示本次流程命令被拒绝，不撤回已启动的点动。STOP 继续走原有同连接路径。
- XY 单笔固件上限拒绝码为 `JOG_STEPS_OVER_FIRMWARE_CAP`。下游单段关卡上限码是 `LEG_STEPS_OVER_CAP`。人工处理 D10 合成移动在参数入口用 `INVALID_MOVE` 拒绝超过 20000 步的轴。现行 XY 没有独立软行程拒绝码，`leaves_soft_limits` 只用于规划描述。Z 继续使用 `Z_RANGE`、`JOG_STEPS_OVER_FIRMWARE_CAP`。双限位和 `Z_HOME_NOT_ENABLED` 沿用原契约。

## 旋钮合并与恢复

每笔步数取「档位 × 格数」「档位 × 4」和轴绝对上限三者最小值。Z 上限 10000，XY 上限 6400。V1 测试 6.1.2 的 X 轴 320 档 5 格由 320 改为 1280。6.1.4 的快转升档 1600 档 3 格由 1600 改为 4800。浏览器原先验证自动补 arm 的流程改为连续会话直接刷新队列，另保留一次性武装覆盖。

页面收到发送失败时保留桥的错误码和消息，恢复原方向与格数。同方向叠加，反方向的待发优先。失败后暂停，避免网络结果不明时自行重发。保留 `declinedInFlight`，由 stop/reset/disarm、拒绝确认及桥会话更换阻止迟到失败恢复旧笔。桥会话更换清掉旧队列与暂停，重叠请求全部结束前保持 busy。

## 验证

默认在 `MicroCleaningVision/` 执行，浏览器测试中的 Real 路径使用串口替身。有效基线在源码改动前完成，输出与 JUnit 在本工作树忽略目录 `MicroCleaningVision/output/qa/knob-session-verified-20261128/`。

| 验证 | 未改源码基线 | 完工 | 新增失败 |
| --- | --- | --- | --- |
| Python 全量 | 831 通过，368 子测试通过 | 855 通过，390 子测试通过 | 0 |
| 旋钮组件 | 7 通过 | 14 通过 | 0 |
| 旋钮页与桥浏览器 | 2 通过 | 10 通过 | 0 |
| 老点动控制台浏览器（相关回归） | 5 通过 | 5 通过 | 0 |

实际命令使用同一套发现规则和隔离临时目录。基线与完工分别取 `baseline` 和 `final`：

~~~powershell
$e = 'output/qa/knob-session-verified-20261128'
$run = 'baseline'
New-Item -ItemType Directory -Force -Path $e | Out-Null
python -m pytest test/ -q --tb=short --basetemp (Join-Path $e "$run-temp") --junitxml (Join-Path $e "$run-python.xml")
node webui/qa/test-touch-knob.mjs
node webui/qa/test-touch-knob-bridge.mjs
node --test webui/qa/test-real-jog-console.mjs
~~~

同一未改树的另一轮全量曾报 `ZLimitsReserveMockTests.test_both_false_omits_z_limits_rejects_home_z_and_keeps_jog_chain_unchanged` 在归零后 arm 返回 `POSITION_UNKNOWN`（830 通过、1 失败）。该项在改码前单跑通过，也在本单独立基线通过。另两轮预跑分别遇到默认临时目录清理拒绝访问，以及 `--basetemp` 父目录缺失加串口替身资源竞争。原始异常日志保留，新增失败以独立全绿基线逐项对照。

测试先行记录见同一忽略目录的 `red-python.log`、`red-takeover-python.log`、`red-js-bridge-session.log`、`red-js-bridge-overlap.log`。最终 JUnit 对照保留了基线的 831 个测试，新增的 24 项均属会话测试。旋钮浏览器首轮为 9 通过、1 失败，原因是新增断言把旧 XY 的后台拒绝当成 HTTP 同步拒绝。保留第二格 XY 不发请求的断言，用 Z 请求验证同步错误码，完整复跑全部 10 项通过。首轮结果保存在 `final-js-bridge-initial.log`。

## 未尽事项

后续验收与部署由 Muse 负责。微型电脑上的真实旋钮手感、方向、连续调焦、超时与急停需要现场复验。固件、串口协议、transmit 武装门、限位逻辑、现行主页面及本机配置在本单范围外。本分支仅本地提交。

## 2026-11-29 续接验收

本次进入工作树时 HEAD 已为 `df5f4eb1321a36874d2a6b1c95fb0ffb2bd5d972`，包含实现 `47add78` 和上述交付记录。保留这两笔提交及原有 11 份未跟踪测试日志；没有回退、rebase 或重新改写实现。基线沿用并核验此前未改源码的原始日志，本次复跑不能冒称在 `0033c6e` 上重新运行的基线。

| 本次复跑（源码 df5f4eb） | 结果 | 对照基线的新增失败 |
| --- | --- | --- |
| `python -m pytest test/ -x -q --tb=short --basetemp output/qa/knob-session-audit-20261129/python-temp --junitxml output/qa/knob-session-audit-20261129/python.xml` | 855 通过、390 子测试通过；197.47 秒 | 0 |
| `node webui/qa/test-touch-knob.mjs` | 14 通过，0 失败 | 0 |
| `node webui/qa/test-touch-knob-bridge.mjs` | 10 通过，0 失败；67.00 秒 | 0 |

Python 与桥页本轮输出分别在 `MicroCleaningVision/output/qa/knob-session-audit-20261129/python.log`、`js-bridge.log`；组件测试本轮直接输出到终端，既有完工原始日志仍为上一证据目录的 `final-js-unit.log`。这些忽略目录中的原始文件只在本机，未推送。再次按 `classname::name` 对照 JUnit：831 个基线测试全部保留，缺失 0，新增 24；本轮失败、错误、跳过均为 0。未重复运行旧控制台的 5 项相关回归，上表之前的 5→5 属于 11-28 的实测结果。

证据路径补充：旧控制台基线日志实际在工作树根 `DELIVERY-knob-session.baseline-js-console.log`（5 通过），并非上一节的忽略目录。下表 SHA256 为本次直接读取文件所得；历史 `review-python.log/xml`、`review-timeout-routing.log` 是早期诊断，未被当作本次验收结果，也未删除。

| 原始文件 | SHA256 |
| --- | --- |
| `knob-session-verified-20261128/baseline-python.xml` | `36175f0dadcb48515f81a8ca65e7353819377a5e524c4a0cab2608ce04793fff` |
| `knob-session-verified-20261128/final-python.xml` | `c473e68b297ef4b9b679c0b3d6fa378da1d6402c4818debe7ad88b616643e95b` |
| `knob-session-audit-20261129/python.xml` | `f590ce29329188680fd52b41a7d8538c58f352b1cad9a2d09fb6a354a952782d` |
| 根目录 `DELIVERY-knob-session.baseline-js-console.log` | `79210ba76e63506f5d85d8e6213282e53c93f0a688fce9b9623fecdd3efbf1e6` |

前三项相对于 `MicroCleaningVision/output/qa/`。生产与测试源码本次无需补修，仅补本验收节、项目实验索引、机器快照和两份进度日志。相对 `0033c6e` 核对：固件、整个串口目录（含 `stage2_link.py`）、`pages.js` / `app.js` / `motion.js`、`tools/kiosk/kiosk.local.json` 均零差异；本次未操作其他工作树、推送或部署。

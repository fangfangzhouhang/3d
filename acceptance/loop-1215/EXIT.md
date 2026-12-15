# 维护退出与启动方式 · 2026-12-15

## 现场症状与修复

原版在 PIN 正确后仍提示“请通过 kiosk launcher 启动”，原因是独立启动的桥没有控制文件。旧启动器又固定传入 `--mock`。这一版保留两种运行方式，共用 PIN 验证、会话、忙碌检查、撤防和程序收尾。

| 启动方式 | PIN 菜单点“退出到桌面” | 其它维护操作 |
| --- | --- | --- |
| 独立 HTTP 桥，包括原有 `python -m demo.web_bridge --real` 入口 | 接受退出后禁止新任务。先响应浏览器，再让服务循环结束，主程序沿用 `finally` 关闭桥、相机与存储。普通浏览器如仍在，手动关闭此窗口即可 | 独立方式不能命令系统重启或重开受管浏览器 |
| 受管启动 | 启动器核验命令来源和会话，先记录退出标记，等待本次启动的桥正常收尾，只关闭本次启动的专属浏览器进程树 | 保留重启界面和经确认的系统重启。桥异常退出时取消重启电脑 |
| 纯库调用，未创建 HTTP 服务器也无控制文件 | 仍拒绝，不结束调用方的程序 | 保持原调用契约 |

受管方式下，退出请求获准、桥收尾、浏览器关闭是三个不同结果。启动器先等桥退出，再核对关窗命令返回码与本次启动的浏览器子进程退出状态。若浏览器已经退出，不再使用旧进程号。关窗失败或超时，启动器在 `launcher.log` 中记下 `WARNING: browser closure unconfirmed`，保留退出标记，不声称关窗成功，不自动重开桥，也不继续重启电脑。若仅请求重开界面，关窗未获确认时不会另开第二个窗口。若桌面仍被遮挡，请确认桥已收尾后手动关闭本次专属窗口，勿按浏览器名称批量结束任务。

维护操作遇到运动任务、未确认操作、外部 Z 忙、正在拍照、数据或灯光请求未收尾时拒绝退出。按原规则停止并等待收尾后可重试。桥已接受退出时禁止重新武装，保留 STOP 通道。网络断开不代表已停稳。

实机模式始终由操作者显式指定。启动器在启动前检查本地 PIN、明确串口配置、浏览器位置和端口占用，启动后核对模式、子进程编号、本次实例标识和会话。模式不匹配、其他进程占用、其他实例或签名不匹配均不会接管。实机桥意外断联时保留现有窗口及断流提示，不自动重开实机桥或补发命令。检查现场后人工处置。完整退出前应核实任务记录是否已保存，不能把 HTTP 受理或浏览器关闭当作机械停稳证据。

## 获得现场批准后再安排启动方式变更

本次仅交付代码。无需改固件。已有独立启动脚本可以继续用，新版 HTTP 桥本身已支持退出。若要求 PIN 后连同浏览器窗口一起关闭，现场批准后可改用 `tools/kiosk/launcher.py` 的显式 `--real` 模式，沿用原有 `--config`、`--output-root` 与实际串口配置，保留原台账和标定目录。`--runtime` 仅用于管理器锁、日志、命令及专属浏览器配置。不要同时开两套桥。未指定 `--real` 时启动器仍为模拟模式。旧计划任务安装脚本没有改为实机自启。本次未变更现场快捷方式或任务。局部变更见 [退出模块](../../MicroCleaningVision/demo/kiosk_exit.py)、[启动器](../../MicroCleaningVision/tools/kiosk/launcher.py)、[桥](../../MicroCleaningVision/demo/web_bridge.py)。

## 离线复核

关窗补验用假进程重现了原问题。模拟关闭命令返回 1 且进程仍活跃时，旧代码清空了进程句柄，并误记为退出成功。修复后在独立退出分支定向复跑 30 项通过，另 11 项 HTTP 与桥联动用例留给集成树。30 项含 10 项新增关窗反例和对照，覆盖命令非零返回、命令超时、系统异常、等待超时、进程仍活跃、状态查询异常、重开界面、重启、窗口已退出及正常关闭。没有运行真实系统命令。

补验前的联调记录共 39 项通过，涵盖本机回环 HTTP、模拟桥及进程替身。两轮存在重合，不累计为最终验收总数。

- 错误 PIN 和未解锁时不能退出。受管与独立均能正常回包并停止监听，后续不能武装。回包时浏览器断开仍执行已接受的退出。
- 运动忙、外部 Z 忙、数据写入、拍照、灯光任务和控制文件写失败都可重试。
- 假进程覆盖了假冒身份、误认模拟桥、端口占用、退出文件与心跳冲突、处理旧命令时新退出被覆盖、收尾超时、断联不复活和异常收尾取消重启。
- [专项测试](../../MicroCleaningVision/test/test_kiosk_exit_loop.py)通过假进程断言关闭与重启调用，没有启动实机、关闭真实浏览器、触发 Windows 重启、访问串口或枚举设备。尚未核实现场 Edge 进程树、桌面可见性、真实设备释放与停稳。

以下从集成树 `MicroCleaningVision` 目录串行复跑，勿与共享模拟端口的其他进程同时执行。仅复核本次新增关窗分支时，可使用相同的环境变量，执行 `python -B -X utf8 -m pytest -p no:cacheprovider -q test/test_kiosk_exit_loop.py -k test_close`。

```powershell
$env:PYTHONPATH=(Resolve-Path '../acceptance/power-focus-1214').Path
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -B -X utf8 -m pytest -p no:cacheprovider -q test/test_kiosk_exit_loop.py test/test_web_kiosk_launcher.py test/test_web_bridge.py::BridgeTests::test_pin_limit_and_launcher_required test/test_web_bridge.py::BridgeTests::test_maintenance_command_is_session_bound test/test_web_bridge.py::BridgeTests::test_adjustment_maintenance_exit_disarms_active_controller test/test_web_bridge.py::HttpTests
```

# 给 Muse 的部署任务 · 触屏采集与标注工作台

请负责部署这对正式软件，把现场验收留给 ark。目标是采集人拍摄并挑选，点一次发送，审核员已打开的工作台自动出现这一组，触屏随后自动显示「工作台已接收」。现场不需要有人导出、搬运、导入或找回执文件。已接收只表示进了待审核队列。

## 先锁定版本

仓库 [fangfangzhouhang/3d](https://github.com/fangfangzhouhang/3d)。两端分别拉取，不进 main，不把两个产品目录叠在一起。先读根 AGENTS、项目 AGENTS、共同 context 四件套与 [INTEGRATION](INTEGRATION.md)，再按下面的程序版本和各自交付页操作。上线前记录远端和安装位置实际提交，核对签收清单，检查相对下表的软件目录差异为零。后续共同文档提交会更新分支头。

| 主机 | 远端分支 | 本次软件版本 | 取用范围 |
|---|---|---|---|
| 游戏本 | `exp/llm-preannotate` | `ab91b1a75f5521ba5f44b076f55dc03a7959050d` | MicroCleaningVision/experiments/llm_preannotate，其中工作台服务 f4bd9f2，后续增加联调测试 |
| 微型电脑 | `integration/kiosk-focus-layout-20261215` | `4a252c2c33b02b1e91a9d78e1b89fc193463ec3e` | 程序 8b549e1，正式 MicroCleaningVision、webui、demo、tools/kiosk、依赖和原有配置覆盖机制 |

先在游戏本的干净工作台交付目录取回两个远端，按该版 [工作台交付页](https://github.com/fangfangzhouhang/3d/blob/exp/llm-preannotate/acceptance/capture-live-1219/DELIVERY.md) 运行 `py -3.12 -B -X utf8 acceptance/capture-live-1219/verify_pair.py`，并按复跑说明在临时目录重放。触屏侧核对[正式触屏交付](https://github.com/fangfangzhouhang/3d/blob/integration/kiosk-focus-layout-20261215/acceptance/capture-live-1219/TOUCH.md)。不要用早期原型、旧目录或临时页面充当正式应用。

## 一、记录原状和退路

- 先确认当前主机、账号、实际安装路径、运行中的命令行与端口、任务计划的工作目录和运行身份、Python 解释器及版本。不要在报告中贴凭据。现场上次由 ark 确认的触屏版是 5952fa7，实际状态以现场核对为准。保留旧安装、启动任务导出、配置、运行目录、原有输出和回退命令。禁止直接覆盖有未提交改动的工作目录。
- 备份并保留 `kiosk.local.json`、标定配置、实际 `--runtime`、`--output-root`、位置账本、报告、采集本机原件、隐藏的开组和选片记录。离线队列的目标路径必须一致。原有 `run_archive_dir` 与这条数据通道分开。游戏本保留完整审核库及历史，禁止重建空索引。先查是否有未完成的操作或作业，再切换进程。
- 本次授权到软件部署与隔离复验为止。实机启动可能访问硬件，须等 ark 当次明确授权并在场。不要擅自连串口、相机、照明板、武装、归零、运动、对焦、喷洗、刷固件或改保护条件。不能为了通关改限位、供电或 PIN。不得上传照片或密钥到 Git、聊天或外部模型。

## 二、先让游戏本能接收

1. 在游戏本核实共享 `MCV-Captures` 的实际路径为 `D:\Google drive\大创数据库`。本机服务只写 `cured_uncured_v1` 和 `dataset_receipts`。核对已有 catalog.json、raw、history，等待 Drive 就绪。交付时已有 117 张属于历史快照，以现场数据为准。只运行一个写服务，不另建 ArkData 库。
2. 在工作台目录运行 `py -3.12 -B -X utf8 launcher.py --check`。游戏本如已是匹配的运行版且自检正常，保留进程。若有旧版或监听关闭，先核对进程归属，确认审核已保存、无在途计算，再切换。普通登录后台入口是 `py -3.12 -B -X utf8 launcher.py --background`。依赖现有 SAM 环境，必要时仅在本机设置 MCV_SAM_ROOT 指向含 .venv 的 probe_annotation 目录。已有同用途登录任务优先复用。需要配置登录启动时使用能读取该 Drive 的登录用户、绝对路径和正确工作目录，避免重复实例，验证关闭浏览器后仍能收件。不要开放公网端口，不启用云端模型。
3. 查 `http://127.0.0.1:8768/api/receiver`。要求 production、selection_only、watch_active、ready 全为 true，issues 和 retrying 为 0，last_scan 随后继续更新。打开[触屏收件页](http://127.0.0.1:8768/?inbox=1)。异常看 `%LOCALAPPDATA%\MicroCleaningVision\review-studio\launcher.log`。切勿用启动器尚存或一个 200 响应代替健康检查。仅触屏收发不依赖 Tailscale 复核入口。
4. 以微型电脑实际运行账号检查 `\\<游戏本主机名>\MCV-Captures`。此处填共享根。末级 inbox、审核库、本机 D 盘或另一个独立同步副本都会使收件或回执路径错位。核实能在共享根内创建和清理自己的随机临时目录，并同盘改名发布到 dataset_inbox、读取已发布组和 dataset_receipts。测试用不可识别为有效组的隐藏临时目录，不放真实数据，不改真实组或回执。触屏不应获准改审核库、历史及回执。保留既有访问控制，权限不足报告具体失败环节，不开放匿名可写。

## 三、安装正式触屏

保留正式项目结构和设备端原有 Python、Edge、驱动、端口与运行账号。安装路径以现场为准。配置传给 `--config` 的应是基础 `tools\kiosk\kiosk.json`，同目录被忽略的 `kiosk.local.json` 自动覆盖。不要把覆盖文件本身再传给 --config。确认默认输出、运行目录和备用采集目录也都在本机固定盘，不能用 SUBST 代替。若指定采集目录不可用，检查界面显示的实际本机保存位置。保留有效本地维护 PIN、明确的控制板 serial_port、照明设置和现场已核准参数。不能照抄示例串口。确认以下实际取值，不覆盖其他字段。

| 配置 | 现场要求 |
|---|---|
| capture_dir | 微型电脑本地固定盘的现有可写绝对路径，禁止用 UNC、映射网络盘、同步目录或指向共享的链接，独立于共享根，重启后仍可找到未发送、未选和待重试原件 |
| archive_dir | 与游戏本同一共享根。JSON 中可写成 `"\\\\<游戏本主机名>\\MCV-Captures"`，主机名换成现场值 |
| run_archive_dir | 现行正式显影报告位置，保持原用途，不指向采集组目录 |

正式程序是 `tools\kiosk\launcher.py`。默认模式及旧安装脚本生成的默认任务均是模拟模式。不要直接重新安装默认任务覆盖现行实机启动项。模拟模式不发送生产照片。在 ark 现场同意连接后，沿用原启动器与真实运行路径，以已核准的参数使用下列实机模板。下述变量先按现场绑定，不能原样照抄未知值。

```powershell
Set-Location -LiteralPath $MicroCleaningVision
& $Python -B -X utf8 .\tools\kiosk\launcher.py --real --config .\tools\kiosk\kiosk.json --runtime $ExistingRuntime --output-root $ExistingOutput
```

本地配置必须指定实际控制板端口，或沿用已核准的 `--serial-port`。检查启动器、端口与实际 bridge 会话身份，确认本机 `/api/health` 的 mode 为 real，设备栏、相机状态和停止入口正常。无实机授权先留好启动项和配置核对记录，不能启动实机进行验证。实机故障后不要反复拉起或退回模拟并报告成功。

## 四、给 ark 留下验收现场

本轮传输的原件是现有程序「拍数据图」保存的 PNG，沿用相机预览通道，长边最多 1024 像素。传输核对的是这份文件的字节和资料。未新增传感器原生全分辨率拍摄。现场记下实际像素宽高，比例尺须对应当前像素空间，不得把传感器原生尺度直接套到缩小图上。

1. 两端都打开，由 ark 或获准的现场人员操作。工作台收件页保持打开，不做导入或刷新。触屏首页选「数据采集」，登记新样本组，确认有真实有效帧，拍五张辨识度不同的样本。取消第 2 张，移除第 4 张，改第 3 张角色和备注，确认还能查看原图。发送前工作台新增 0 张。
2. 只点一次发送。触屏能区分本机保存、等待传输、已发布等工作台确认和已接收。工作台自动出现 1、3、5 和修改后的资料，3 张初始均未处理。两端的短编号、数量、时间应一致，最终核对完整 group_id、submission_id、原图 SHA-256 与登记摘要。未选和移除的照片仍在本机。确认未生成显影报告、人工通过标记或训练样本。
3. 另用受控测试组检验临时断线和恢复，不在设备运动或其他人员作业时中断服务，不改真实回执。恢复后按原号收妥一次，不重收。缺相机时应明确提示并禁止采集替代帧。设备反馈及物理保护另按现场安全规程验收。软件联调的秒数仅供参考。
4. 回报两端实际安装版本、程序路径、运行账号的权限检查结论、后台自检、登录重启后状态、截图与接收耗时。列出已部署、已通过的软件项、待 ark 现场确认的项目。若失败，保留当前原件、在途组和回执，记录出错阶段，恢复备份的软件和启动任务。旧触屏有自动归档路径，回退时先隔离采集共享，防止绕过选片。不要回滚或删除新增数据，不推 main。

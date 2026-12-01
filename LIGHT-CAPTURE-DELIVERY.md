# 调光与照片归档本地交付

2026-12-01。施工单 `D:\大创\light-capture-brief.md`，SHA-256 `d383183bda7bafe0732ab216c87ca6800efd87e04b33b1d32d0a34d898a5004c`。工作树 `D:\大创\wt-light-capture`，分支 `feat/light-and-capture`。

## 版本

- 第 0 步按清单核对原 `df28b7422917439ef060aed6c9eb8177786cdbcf` 和 10 个未提交文件（+146/−32）。独立提交 `c2069bcacda37e623a05528ed975209d82582022`，原 `feat/cover-no-nav` 工作树干净。基线全量 Python 872 项和 390 子测试通过。
- 最终软件 HEAD 为 `25877b47be78a21859e651f97024cb0c85a91042`。本记录、证据包、哈希清单由其后的本地交付提交承载。实际交付 HEAD 回读见 [final-head.txt](MicroCleaningVision/output/qa/light-capture-20261201/final-head.txt)，也可用 `git log -1 --format=%H -- LIGHT-CAPTURE-DELIVERY.md` 在本工作树核对。

## 各步产物与边界

1. `demo/light_controller.py` 独立管理照明 UART。只在检查连接或首次亮度请求时打开串口，用指定握手检验可用性，解析校验通过的 D1 在位报告。A0 写成功以主机发送完整帧为准，板子无 ACK。失败使灯光降级，状态快照只读缓存。桥的灯光请求锁独立于 `_camera_capture_lock` 和运动路径。相同端口配置时禁用照明，保护位移台。Mock 不打开串口。
2. 实时画面页加入照明开关、滑杆、数值和失败提示。Real 首次进页时，如状态尚不可用，经既有受保护意图通道调用 `light.probe`，只握手。拖动发送间隔至少 200 ms，当前请求未结束时只保留最新值，松手和键盘更改的末值继续送达。相机画面、拍照按钮与顶栏沿用现有路径。
3. `demo/capture_store.py` 把预览原 PNG 经 `export_image` 原子写入本机。配置目录写失败时回退到 `<root>/camera-captures` 并在桥日志记录。归档线程在启动、保存后和待同步期间核对目录，在目标目录先完成临时文件再发布同名文件。本机原图长期保留，UNC 停顿不占用存图和运动锁。拍照旁状态来自既有状态流。
4. 软件全量、四张 Mock 截图和原始证据均在本地验证。验收时的不可用态由浏览器替身注入，串口与 SMB 故障由假对象和临时目录覆盖。

约定说明。新增 `light.probe` 用于解决初始 `available=false` 和卡片不可操作之间的启动依赖。旧 `light {enabled}` 意图原有画面明暗效果保留，通过 `preview_light` 发布。`light` 状态字段按施工单改为照明对象。触摸审计保留原 1920×1080 覆盖，并加入 1280×720。

## 配置及状态

| `kiosk.json` / `kiosk.local.json` 键 | 默认 | 语义 |
| --- | --- | --- |
| `light_port` | `COM21` | 独立灯控串口名。本机配置优先，相同位移台端口的配置会禁用照明。 |
| `light_baud` | `38400` | 灯板 UART 速率。 |
| `light_default_percent` | `50` | 初始预设，启动不点亮。范围限制为 0–100。预设为 0 且没有非零设置历史时，开关首次开启用 50。 |
| `capture_dir` | `null` | PT 上本机的绝对路径。首次存图尝试创建，写失败继续存默认目录。默认或回退时回执仍给 `camera-captures/...`，其他路径返回实际绝对路径。 |
| `archive_dir` | `null` | 游戏本共享的 UNC 绝对路径。空值时不启动归档线程，保留本机原行为。 |

- `light.available` 表示独立串口握手后仍可用。`light.percent` 初始为预设，之后为最后一次完整写出的亮度。`light.enabled` 在 Real 尚未写入时为 `null`，Mock 初始为 `false`，之后表示所写亮度是否大于零。`restore_percent` 记最近非零亮度。`module_present` 来自 D1，首次有效报告前为 `null`。回执的 `requested_percent`、`percent`、`clamped` 标明钳制情况。
- `capture.dir_active` 是最近一次本机实际写入目录。进程首次成功写入前报告默认目录。`archive_enabled` 表示已配置归档。`archive_ready` 表示首次本机和归档目录核对完成。`archive_pending` 是当前确认或待核对的本机未归档文件数。重启时无法访问归档目录会先保守计入本机候选，恢复后按同名差集清账。页面「云盘已同步」表示文件已归入配置的游戏本目录，Google Drive 对远端的同步由其客户端完成。

## 回归与原始证据

| 项目 | 基线 / 既有通过数 | 完工通过数 | 失败 / 跳过 |
| --- | ---: | ---: | ---: |
| Python 项与子测试 | 872 + 390 | 902 + 396 | 0 / 0 |
| JavaScript 全套 | 126（25 套） | 131（27 套） | 0 / 0 |
| 浏览器触摸审计 | 11 个注册页 | 66 个页面或状态与分辨率组合 | 0 违规 |

Python JUnit 保留所有基线测试身份。既有 JavaScript 入口逐套计数一致，新增亮度队列和 Mock 浏览器用例。触摸审计覆盖 1024×600、1280×720 和 1920×1080。截图在两种指定画幅分别验证可用与不可用，照明卡、画面和拍照按钮均在视口内。

临时目录复现了两张照片回退、本机留存、重启恢复 2 张待同步计数、目标目录恢复后自动复制并归零。两处原 PNG 哈希相同。状态原文见证据包 `runs/mock-bridge-archive-restart.json`。四张截图使用最终浏览器复跑的原始 PNG，复跑前只调整了测试等待条件以清除 503 提示浮层。

- [证据 ZIP](LIGHT-CAPTURE-EVIDENCE-20261201.zip) 包含 Python 原始输出、JUnit、逐套 JS TAP、触摸审计、四张 Mock PNG、关键日志、逐套数值和复现脚本。工作树原始输出目录为 `MicroCleaningVision/output/qa/light-capture-20261201/`。
- [SHA-256 清单](LIGHT-CAPTURE-FILES.sha256) 对应工作树字节，Windows 文本行尾可能与入库的 LF 有别。清单自身可单独使用 `Get-FileHash -Algorithm SHA256`。

| 类别 | 文件数 | 新增行 | 删除行 |
| --- | ---: | ---: | ---: |
| 生产 | 9 | 718 | 21 |
| 测试 | 7 | 955 | 2 |
| 文档及证据 | 8 | 128 | 0 |
| 合计 | 24 | 1801 | 23 |

ZIP 是二进制附件，计入文件数。

### 复现

使用项目 Python 3.12 / Node.js / 本机 Edge 与 Playwright。解包后 `tools/run-light-capture-regression.ps1` 从本工作树隔离复制源码运行全部 27 套 JS。传 `-Root` 指定工作树、`-OutputDirectory` 指定新的保存目录。需要配置 `MCV_PLAYWRIGHT_PATH` 时填本机 Playwright 模块安装目录。

```powershell
Set-Location 'D:\大创\wt-light-capture\MicroCleaningVision'
New-Item -ItemType Directory -Force 'output\qa\light-capture-replay' | Out-Null
.\.venv\Scripts\python.exe -m pytest test/ -q --tb=short --basetemp output/qa/light-capture-replay/pytest-temp --junitxml output/qa/light-capture-replay/python.xml
```

## Muse 部署与现场验收

1. 在游戏本将 `D:\Google drive\大创数据库` 共享为 `MCV-Captures`。仅给 PT 上运行 kiosk 的 Windows 身份授予目标目录的列目录、创建、写入和改名权限，临时文件清理也由该身份执行。用该运行身份核对 `\\192.168.137.1\MCV-Captures` 可达。共享凭据通过现有 Windows 身份和本机凭据配置管理。
2. 在 PT 保留原 `kiosk.local.json` 的设置，只合入以下键。`capture_dir` 示例应换成 PT 上实际可写的本机目录。`archive_dir` 由游戏本共享名决定。现场核对独立灯板沿用 `COM21`，位移台使用自身已确认的端口。

```json
{
  "light_port": "COM21",
  "light_baud": 38400,
  "light_default_percent": 50,
  "capture_dir": "C:\\MCV\\camera-captures",
  "archive_dir": "\\\\192.168.137.1\\MCV-Captures"
}
```

3. 在现场授权下启动指定软件版本。进入实时页验证只握手，照明开关和亮度滑杆从 0 到 50% 后核对实际灯和画面，松手核对末值。切断灯板或令灯控端口不可用，界面应显示「灯光不可用」。运动与 STOP 的现场验收沿用原项目关卡。
4. 拍照后核对 PT 本机 PNG 与共享目录同名、SHA-256 相同。让共享暂时不可达，再拍两张，确认本机原图和待同步计数。恢复共享后无需另拍，核对补齐。另做一次积压时重启桥，再核对补齐与原图保留。确认 Google Drive 客户端后续同步到远端。

本轮未连接 COM21、未写真实共享、未改 PT 或游戏本部署配置。所有提交留在本地。

# F103 / F407 固件目录迁移与验证记录

基线为远端 `main` 的 `0033c6e0b3c78dcceabb26f406b562ed69dfc71f`。本轮将两代固件的构建入口分开，保留 F103 现行平台与历史工程，将 F407 RC2 软件候选版纳入源码管理。

| 来源 | 目标 | 核验结果 |
| --- | --- | --- |
| `firmware/common/`、`firmware/motion/`、`firmware/pump/` | [`STM32F103C8T6/`](../../STM32F103C8T6/README.md) | 迁移 74 个文件，55 个 C/H、汇编、Keil 工程和已有编译记录逐字节核对。构建和测试入口适配新目录与外部设备包位置。 |
| `MCV-F407_v1.0.0-rc2.zip` | [`STM32F407ZGT6/`](../README.md) | ZIP CRC 和发布 SHA-256 均通过。48 个 C 文件、86 个 H 文件、启动汇编、`.ioc`、Keil 工程和 12 个测试文件逐字节保留。 |
| RC2 ZIP `Docs/Host_Integration_Contract_v1.md` | [F407 RC2 Host Integration Contract](../../protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md) | 正式入口唯一。补充基于源码和离线测试的示例，调整相对链接。 |
| 三份校准 JSON | [`system_config/calibration/`](../../system_config/calibration) | 文件逐字节保留。实际读取入口已更新，JSON 内的历史来源字段随原件留存。 |
| `Gate0-8_实物联调进度记录.md` | [实物联调历史](../../commissioning/Gate0-8_实物联调进度记录.md) | 历史联调事实保留。 |

原 RC2 ZIP 共 237 个文件，SHA-256 为 `51fb217bc2184284db7afe646ee77f703e035c6296cb9411ec14cc327f7a2871`。其中 236 个文件进入相应的工程或协议目录，ZIP 内嵌的上一轮发行补丁保留在原交付 ZIP 中。已检查 `.uvoptx` 的调试配置，无个人绝对路径、探针序列号或具体断点和监视值。构建产物未入库。

两平台各有自己的 `limit_input.c/h`，这两份文件在 `main` 和原 RC2 ZIP 中已经逐字节相同，本次按两份独立构建基线原样保留。历史文档中的迁移前路径继续对应其记录时的目录结构。校准文件的历史元数据用原值保存，当前消费者使用 `firmware/system_config/calibration/`。

## 本轮实际验证

| 检查 | 环境 | 结果 |
| --- | --- | --- |
| F103 联合固件和 Stage 1 离线回归 | Windows、Zig 0.16、Python | 联合七项检查、七个 Stage 1 测试程序、Python/C 双向契约 19 项均通过。 |
| F407 配置、UART、协议、运动及 Safety | Windows 本地主机模拟 | 配置 3 项、UART 29 项、协议 36 项、运动及 Safety 29 项均通过。 |
| F103 与 F407 协议比较 | Windows 主机模拟 | 54 项相同，8 项既有有意差异。另验证重启后的 Boot ID 和动作不恢复。 |
| F103 两套 Keil 工程 | Windows、Keil MDK、ARMCC 5.06u7、STM32F1xx DFP | `stage2-stepmotor` 与 `f103-stage1` 完整重编译，各 0 Error、0 Warning。原 `.uvprojx` 原样保留，本地构建脚本仅在临时工程中解析设备包路径。 |
| F407 Keil 工程 | Windows、Keil MDK、ARMCC 5.06u7 build 960 | 完整重编译，0 Error、0 Warning。Code 28,858 B，RO 1,674 B，RW 196 B，ZI 12,868 B。[完整编译日志](logs/Repository_F407_Keil.log) |
| 仓库结构 | Windows、Python 3.13、Node.js | 三项新增结构测试和既有 Stage 1 JS 检查通过。核对 Keil 工程源文件、CubeMX 工程、唯一协议入口和共享文件位置。 |
| Python 全量离线回归 | Windows、Python 3.13、仓库依赖及 Pillow、pytest | `python -m unittest discover -s test -v` 共 799 项，798 项通过，1 项按测试条件跳过。含校准读取、Live Station、点动和 Web 桥路径相关测试。 |
| Markdown 相对链接 | Windows、Python 3.13 | 审计 691 条链接，47 条继承自基线的缺失引用保持原样，整理新增断链为 0。 |

## 硬件与交接

- F103 继续作为现行平台。F407 RC2 是完成离线验证的软件候选版，Stage 3.4 实物验收待完成。
- 外部隔离 USB-TTL 和 24V→5V DC/DC 尚待采购。USART3 PC10/PC11 通信、TF 接口影响、SWD 和 UART ROM Bootloader 下载、接触器断开后的掉电与反灌、MOS 电气和负载验收均待实板验证。详见 [Stage 3.3.3A 发布记录](Stage333A_Release_Report.md)。
- `MCV_FLUID_COMMISSIONED=0`。本轮只执行文件迁移、离线测试及编译，未烧录或接通执行器。
- Host 负责人以 [RC2 协议和接线契约](../../protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md) 为接入依据。Python 变更限于校准文件路径；[新旧协议对照](../../protocol/README.md) 汇总现有差异。

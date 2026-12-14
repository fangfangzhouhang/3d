# STATUS — 2026-12-14 · 供电、受限下行与前置对焦离线专项通过

工作树 `D:/翻墙ai/codex/worktrees/mcv-power-1214/3d`，指定分支 `integration/kiosk-six-step-power-focus-20261214`。本页与点动距离交付在同一提交。直接父版 c0b90fb8 已完成供电和限位集成。比较基线 `fee6c5640b15300e0282ed507fa43ebb9b9d968a` 是手动三轴和前置对焦版。交付 HEAD 以该分支中包含本页和 [SHA256SUMS](../acceptance/power-focus-1214/SHA256SUMS) 的提交为准，用 `git rev-parse HEAD` 和远端分支回读核对，不将父版当作本次交付。

## 目前能力与证据

- ark 追加的手动点动距离已集成。选择步长立即预览 XY、Z 各自的单次估算，收到对应的完成回执才按该笔步数换算。限位削边按完成步数。断电、失联、停止或更换参考时清除上笔提示。提示反映开环账本，不能测出失步或打滑。见[双尺寸与异步反例](../acceptance/power-focus-1214/audit/distance/REVIEW.md)和[新版综合独审脚本复跑](../acceptance/power-focus-1214/audit/current/verdict.json)。

- [开发交付](../acceptance/power-focus-1214/DELIVERY.md) · [施工单 1–13 与隐患逐项处理](../acceptance/power-focus-1214/CLAIMS.md) · [供电与限位历史独审](../acceptance/power-focus-1214/audit/independent/REVIEW.md) · [现场清单](../acceptance/power-focus-1214/FIELD.md)。
- 新会话起点对焦、固定高度扫描、标点、微调、模拟喷洗复检、保存报告。手动三轴一屏，电源和 Z 限位各显示一次。全屏仅亮度、拍照和退出。保留基线手动持续武装点动免逐笔弹窗行为。授权、停止、上限位和发令瞬间复查仍有效。
- F407 只读 PC3。电源缺失或不明禁止武装与运动。检测中断、控制板重启或旧 Z 动作未结束时废弃参考。停稳后重新人工归零与武装。下限位未安装，软件保护模板默认关闭，实际参数须现场核定。唯一 HEX 的 SHA-256 为 `c137d492a60bf147c1c752dae813fed95491759315eb9826b2cd4a754cad5d8c`，不接受同名或其他旧镜像。
- 最终应用及测试输入摘要 `e69a1c04c206a20a270c3d777a487fa4736781c8e9d1897c78b8a295a313376b`。Python 405 主项和 116 子项，另有确认与比例 18 项、七套 Node 测试 48/48、新旧流程和原审核 7+3 反例均通过。固件 16 个主机场景与 UART 配置复跑通过。本轮原始 Keil 0 错误 0 警告，HEX 与 AXF 的 31,652 个加载字节一致。
- 首轮独审发现未停稳误归零和上限位触发后旧确认仍可用。桥修复后独立二版及其复跑均通过。见 [初版在途反例](../acceptance/power-focus-1214/audit/independent/out/recovery.json) 和 [二版](../acceptance/power-focus-1214/audit/independent/round2/out/recovery.json)。

## 下一步和限制

由 Muse 在同一交付提交拉回独立复验，ark 裁决后续。现场备份、接线、烧录和部署、实际急停、Z 净空、失电惯性、定位精度、真人触屏与实物显影均未验。泵未接，四模块算法盲审仍暂缓准入，外部归档未闭环。不得仅凭软件通过安排实机运动或合 main。新会话依 HANDOFF 先复述再等 ark 确认。

## 历史定位

2026-12-14 ark 在只读交接复述后确认恢复。原 392+116 和暂停中断的日志都不代表终版。恢复后初次 397+116 属独审修复前。修复后有一次浏览器模拟桥未报告启动地址，47/48，同版单独串行复跑完整通过，初次失败根因未定。本机原始材料在 `D:/ShareCache/孙佳俊/mcv-power-focus-1214/`。其中 `resume-ark/py02`、`web03`、`flow02` 对应 c0b90fb8。距离首版发现小位移显示为零、XY 配置告警未显式标出、1080p 行盒少 2 像素。修复后 distance-py02、distance-extra02、distance-web02、distance-flow02、distance-audit02 为本次终验，`reaudit-ark/portable` 是独立包，旧 `mcv-kiosk-1213` 不用于本次交付。历史现场只报告过 PB11 上限位翻转，未验证本次固件。

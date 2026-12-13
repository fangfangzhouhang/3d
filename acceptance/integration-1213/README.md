# 授权修复两段提交复核

本次只在 `integration/kiosk-six-step` 上整理触摸屏基线和会话授权修复。未合入主分支，未部署，未连接设备。所有走位结论来自模拟板及离线浏览器。

## 两段差异如何核对

1. [第一段清单](stage-1.md)列出从 `5bcc9ced` 到 `8e8cb0de8d23b04ffa045a551d9466f7c73cf4ea` 的 490 个文件。已核对该提交的 Git 树和远端分支回读结果。从暂存区导出的 712 份源码与测试和授权修复前专用备份逐字节一致。原失败记录保留在[历史报告](../ux-1213/main-compare-draft/index.html)。
2. [第二段代码清单](stage-2-code.json)按第一段的提交核对授权改动。每个文件列出 Git blob 和两次检出时的 SHA-256。新建文件的 before 为空。8 个生产文件新增 287 行、删除 54 行。4 个测试文件新增 493 行、删除 39 行。[原验收清单](../workflow-arm-final-1213/patch-summary.json)的 12 组增删和摘要逐项吻合，包含最后两行遮罩样式。
3. [原始补丁](../workflow-arm-final-1213/session-only.patch)保留当时的 Windows 工作区字节。正式提交的差异请直接查 Git。按[交付页](../../DELIVERY.md)中的 Windows 换行设置，在包含本记录的第二段提交上核对以下两段。

```powershell
git diff --numstat 5bcc9ced 8e8cb0de
git diff --numstat 8e8cb0de HEAD
python -B acceptance/workflow-arm-final-1213/replay.py
```

## 同版离线复验

使用第二段暂存区检出的应用、测试及复验脚本。应用摘要为 `05bc5d667618240eb6851f7a0bb33b46eb0b9c83bb5cb379a283aa60b37153f5`。155 份应用文件、12 份授权改动与 278 份复跑输入全部核对一致，这三组有重叠。复跑入口使用独立副本、串口拦截和本机回环。Python 定向测试通过 117 个主项和 61 个子项。两组浏览器检查通过，覆盖 12 种退出组合和复检重试到保存报告的流程。第 17 秒确认成功，旧弹窗在 20.062 秒超时。停止、退出和模拟闲置 10 分钟后再确认，三次均未唤醒等待线程，模拟板坐标不变。重新武装后同一目标只执行一次，保留原失败记录。见[实测结果](retest/summary.json)、[测试记录](retest/tests.xml)、[连续日志](retest/console.log.txt)与[本次校验清单](SHA256SUMS)。

[独立审核](../independent-confirm-1213/VERDICT.md)使用调整两行样式前的版本，记录了 20 秒确认窗口和一次武装完成六步的结果。末版遮罩下的状态可读性见[双尺寸前后对照](../arm-visibility-1213/pair-fte7UO/summary.json)。本次未重复独立盲审或项目全套回归，整机未验收。四个算法模块的盲审反例和外部归档仍待处理。

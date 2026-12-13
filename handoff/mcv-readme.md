# 微纳 3D 打印聚焦显影设备｜本地交接入口

**2026-12-13　交给本地主对话。** 目标是去除打印件未固化材料、保护已固化结构。集成分支 `integration/kiosk-six-step@bf03149` 已推送供复审。六步在 Mock 中走到报告和账本，**算法第 1 步暂缓验收**。尚缺负责人亲验报告和 ark 裁决。未合 main，无实机结果或操作授权。

## ark 如何交接

1. 把 `mcv-handoff.zip` 解压到**仓库外全新短路径**，例如 `D:\mcv-handoff`。确认能直接看到 `00-先读我.md` 和 `context/`。请保留原 ZIP，不覆盖、同步或拖入本地项目。包内有团队内部历史，仅供正式交接。
2. 让本地主对话能读取该目录，告知它实际绝对路径，粘贴 `mcv-first-message.txt`。同一条消息也在包内 `collab/发给本地agent的第一条消息.txt`。如果只拿到本页，请复制下面这段。
3. 收到十行以内的复述后，由 ark 确认是否对齐，并另行说明本轮允许的工作。交接本身不授权修复、复跑、推送、合并、清理或实机操作。

```text
你接管大创项目 fangfangzhouhang/3d 的本地主对话，只指挥、收结论。本次仅恢复上下文，各项材料在仓库外单独解压的交接包中。先依次完整读包内 context/GOAL.md、context/STATUS.md、context/DECISIONS.md、context/HANDOFF.md，再读 STATUS 指向的施工单。不可用根目录旧 HANDOFF.md 代替。资料缺失请写明缺口。
读完请用不超过十行复述当前进度、分支与版本、下一步、阻塞、距 GOAL 的差距，区分交接日快照和现场实查。然后停下等我（ark）确认。新会话、压缩后或记忆模糊时都照做。确认前不派工、不核对 Git、不执行脚本、不写仓。
确认后按当次授权，读根目录及 MicroCleaningVision/ 的 AGENTS.md、collab/协作模式.md，由隔离窗口完整读六份长期记忆和两份日志，核对版本与证据，再按需查 ops/本地接管与离线复验.md。集成封版 integration/kiosk-six-step@bf03149 仅供复审，四支保留，第 1 步暂缓验收，未合 main，未验实机，负责人亲验报告待收到。若另派盲审，须隔离新对话，禁发本包和既有结论。不得用交接包覆盖本地仓。旧施工单不自动重开，本次未授权修复、提交、推送、合并、清理、扫描串口或连接实机。
```

## 确认后按任务打开

| 要解决的问题 | 包内路径 |
|---|---|
| 想连贯地看完整上下文、流程和验收办法 | `本地Agent完整交接.md`，与单独下载的 `mcv-handoff.md` 相同 |
| 角色、窗口、汇报、写回、停机 | `collab/协作模式.md`，与 `mcv-collaboration.md` 相同 |
| 版本、六份项目记忆、进度日志、历史证据 | `index/上下文及进度索引.md` |
| 盲审在哪些例子未过，如何核对两份报告 | `audit/验收阻塞与下一轮工作.md` 与 `acceptance/report-comparison.md` |
| 查页面、接口、单位、归档与异常出口 | `ui/六步工作流与接口地图.md` 与 `COORDINATES.md` |
| 获准后做只读校验或独立离线复验 | `ops/本地接管与离线复验.md`。Windows 示例尚未在游戏本执行 |

## 交接包和 Git 分开核验

主包共 182 个文件，清单核对 181 项，其余 1 项为清单自身。顶层 `README.md` 是原仓库说明，请以本页作为移交入口。

- 附件外层 `mcv-downloads.sha256` 覆盖六份下载文件，清单本身除外。先由接收人比对来源可信的摘要。全包内层 `HANDOFF-SHA256SUMS.txt` 校验解压内容，排除清单自身。获准后在未改动的解压根目录用 Python 3.10+ 执行 `python -I -B ops/verify-handoff.py --package .`。请把外部下载件和新增笔记放在包外，避免产生额外路径。
- `index/tracked-paths.txt` 列出 166 份 Git 原件，含完整 102 项 `acceptance/`。`index/frozen-bf03149.tsv` 逐项列出 Git 路径、包内路径、SHA-256 和 Git 对象。唯一移位的是 `context/STATUS.md`，其 Git 原件在 `archive/bf03149/context/STATUS.md`，顶层同路径为交接日状态。`context/GOAL.md` 和施工单保持原始字节。移交活页也只读，后续现场进度写入另行授权的工作区。
- `archive/` 下的旧 STATUS 保留原始相对链接。请从对应 Git 提交的 `context/` 目录解析，直接在归档目录点击可能失效。可在线查看[封版 STATUS 原文](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/context/STATUS.md)。
- 包内没有完整项目代码、.git、凭据或运行输出目录。原有 `acceptance/six-step.sha256` 针对 Git 封版，四份分支清单各针对对应冻结提交。请用含完整历史的独立 Git 检出按 ops 指南核验。不要在资料包里运行项目或按旧历史操作设备。旧文档的相对链接涉及未打包源码时，回到目标提交查找。

**盲审须隔离。** 只有 ark 另行派发时，才在全新对话单独使用 `mcv-blind-input.zip`。里面只有原始用户四件套、原工单及四支冻结定位，未附作者过程、后续结论和源码。禁止转交本页、主包、下载清单、现有报告或当前对话。检查旧盲审结果属于对照复验，不计作新的盲审。

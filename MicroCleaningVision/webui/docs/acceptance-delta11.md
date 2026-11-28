# Delta 11 验收：运行数据包、上传排队与拉取落盘

日期：2026-11-14。开工工作树干净，原分支 `feat/web-kiosk-ui` 尖端为 `0c7d4e5e9e936dfabde2da4a1e14196dd2988569`；从此建立 `feat/web-kiosk-ui-delta11`。交付限定一个本地提交，不合并、不推送、不部署。根目录空 `delta9-evidence` 未处理。

## 实现与使用

报告生成时自动固化到 `MCV_DATA_DIR/runs/<run_id>/`，环境变量未设时使用项目 `data/`。包内 manifest、报告、图像和焦点记录固定，`index.json` 单独管理 local → queued → uploaded。ZIP 在内存按固定条目顺序/时间/权限构建，不预存盘。停止后有已完成复检轮次时，原 `recheck.finish` 可以显式出报告，保持 stopped 和泵关闭；重复请求复用已有包。

报告页底部新增“上传到云”按钮和一行状态；进入/刷新读取 status，等待上传期间轮询。新增五个 dataset HTTP 接口与 Delta 10 五动作平行，原五动作文档及语义不变。完整字段、错误码、ZIP 约定、空值含义见 [接口文档](dataset-upload-delta11.md)。

游戏本脚本可独立复制，只使用标准库：

```powershell
python MicroCleaningVision\tools\dataset_pull.py --bridge http://127.0.0.1:8765 --dest D:\MCV-dataset --once
```

`--dest` 可由 `MCV_DATASET_DIR` 提供。脚本下载前取清单，验 ZIP SHA/大小，安全解压到新建 `.tmp-<run_id>`，逐项核对 manifest 和精确文件树，原子改名后才 ACK。已有相同包时以固定 ZIP 重建哈希确认一致，免下载 ACK；不同包不覆盖。某包失败继续其余包，最终有失败则非零退出。

## 本次实际数据与边界

全部验证为 **Mock / synthetic_ui_scenario**，没有打开实物相机、串口、电机或水泵，没有将文件链路升级成真实清洗证据。组件验证的 real 模式只说明 `data_kind` 来自输入桥模式，当前 Web 桥仍拒绝 Real 启动。

实际落盘两张 1200×800 PNG 全景：来自桥本轮实际展示的同一份前/后 SVG，原 SVG 原字节一并存储。当前没有逐目标前/后拍摄图，因此对应 `files` 槽均为 `sha256=null,bytes=null`，目录没有对应文件；没有裁图冒充、别轮借图或占位图。每目标 focus 是 single，z 与 clarity 没有目标级来源时为 null；没有生成焦点串。实际 manifest 原样见 [样例](sample-manifest-delta11.json)。

当前桥也没有电压、喷射时长/次数或逐轮偏移设定，相关字段为 null。检测目标的旧 Mock 脚本面积不是 mm²，manifest 的相应 mm² 字段也为 null；人工补标的几何 mm² 保留，仍标 mock。原脚本面积、历史和百分比完整保存在 `report.json`。这些空值是来源缺失，不能用预测或假设值填满。

桥继续只绑定 `127.0.0.1`，本轮只做本机往返。游戏本真实跨机使用需要已有的 loopback 转发通路；本单没有创建网络转发、云服务或进行跨机部署。

## 验证结果与证据

| 验收项 | 最终结果 | 正式证据 |
| --- | --- | --- |
| 包结构、字段、files 哈希/缺失槽、focus、模式、状态机、幂等、ZIP 确定性、拉取故障 | 新增 20 项全部通过，13.310s | [完整日志](dataset-tests-delta11.log)、两份 `test_dataset_*_delta11.py` |
| HTTP + 真实 CLI 本机往返 | 出报告→queued→下载/验包/原子落盘→uploaded；源/目标全部文件逐字节相同，ZIP SHA 相同；再次拉取无重复；丢 ACK 后已有目录免下载确认 | [往返结果](round-trip-delta11.json)、上述完整日志 |
| Delta 10 契约及原注释/形状/处理台专项 | 47 项全部通过，30.809s | [完整日志](related-python-delta11.log) |
| 报告页三态、刷新/重入恢复、滚动防误触、拒绝响应、真实 pull 后恢复 | Edge 完整流程 1 项通过，30.476s；按钮原生 pan 的上传请求为 0 | [UI 结果](dataset-upload-ui-delta11.json)、[日志](dataset-upload-ui-delta11.log)、下方三态截图 |
| 全页面/模式防滑 | 40 次检查，150 个候选元素，0 违规，包含新增按钮 | [审计 JSON](touch-scroll-audit-delta11.json)、[日志](touch-delta11.log) |
| 像素 | 18 个未改页面/模式全部 PIXEL_IDENTICAL，RGB 容差0，最大差0；只新建报告页基线 | [逐页比较 JSON](pixel-comparison-delta11.json)、[日志](pixels-delta11.log)、[报告新基线](report-1920x1080-baseline-delta11.png) |
| 原全量回归 | **886 项、6F+1E、0 skip**，286.511s；与原失败集完全一致，新增失败0，未宣称全量通过 | [对照 JSON](test-comparison-delta11.json)、[最终完整日志](full-tests-delta11.log)、[本次纯净基线日志](baseline-tests-delta11.log) |
| Inventory | 原886个测试ID按顺序完全一致；新增20项单列，只新增，不删除/改写旧测试 | 同上对照 JSON |
| 禁区/固定数字 | 391份受保护文件与干净基线checkout原始字节相同，含两份点动文件、所有安全链/固件和kiosk文件；11个Delta10相关函数AST一致；interface-delta10.md原字节一致 | [固定值及保护证明](pinned-values-delta11.json) |

三态截图：[未上传](report-upload-local-1920x1080-delta11.png) / [等待上传](report-upload-queued-1920x1080-delta11.png) / [已上传到云](report-upload-uploaded-1920x1080-delta11.png)。截图全部来自真实本地桥与实际脚本，无响应伪造；状态行完整可见，已目视核对。

像素比较使用固定提交/当前资源、同一个 Mock 桥、固定时间和视口、关闭动画；每次固定丢弃两次 readback，第三次测量、第四次独立稳定性校验。没有容差放宽、重采直到相等或批准未改页面的变更。新基线只保存报告页，未覆盖旧证据。

| 钉死项（原场景） | 旧值 | 新值 |
| --- | --- | --- |
| 两轮显示清洗率，排除T4、补入T6、末轮复洗T3/T6 | 75% → 98% | 75% → 98% |
| 两轮未取整平均率 | 74.61661129568105% / 98.0952380952381% | 74.61661129568105% / 98.0952380952381% |
| 点喷残留乘数，距离≤0.10 / ≤0.30 / 更远 | ×0.30 / ×0.60 / ×0.90 | ×0.30 / ×0.60 / ×0.90 |
| 覆盖半径常量 | 1.2mm | 1.2mm |
| T6旧脚本面积 | 150 | 150 |
| T6多边形几何面积，(675,460)-(720,490)，1200×800映射30×20mm | 0.84375mm² | 0.84375mm² |
| 上述T6第一/二轮残留面积 | 0.55125 / 0mm² | 0.55125 / 0mm² |

精确浮点结果、所有 Mock 面积字典、初始偏移、达标线与逐文件 SHA 均见固定值 JSON。75→98属于上述既有验收场景，不把其他目标子集的平均值篡改成同样数字。

## 代码量与交付核对

按相对0c7d4e5的实际增删行统计，含空行/注释；测试包含可重复执行的QA/审计/回归工具，文档证据包含JSON和完整日志，不能将证据行数称为生产代码。PNG另列文件数/字节数，不折算行数。

生产：6文件，新增719行、删除10行。测试与可复现QA工具：8文件，新增1554行、删除0行。文档证据：23文件，新增27014行、删除0行；其中4张PNG共650036字节，单列不计行数。

详细文件分类与计数见 [code-size-delta11.json](code-size-delta11.json)。正式证据 SHA256/字节清单见 [evidence-integrity-delta11.json](evidence-integrity-delta11.json)。运行数据包、临时脚本、重复截图和首轮尝试只在仓库外 `D:/大创/delta11-evidence/`，本地 data/runs 已补忽略。

已阅读并检查项目AGENTS、六份项目记忆、进度日志与当前总流程。它们保存较早分支/硬件事实；本单白名单不包含共享项目记忆和project_state.yaml，因此未扩围改写，当前Delta11能力/局限集中记录于本组webui文档。没有改固件、共享合同、点动/安全链、tools/kiosk或Delta10文档。

开工误把前台30秒返回当退出导致短暂并发，已清理并以独立干净worktree串行重做基线；最终只采用该纯净基线。审查修复停止报告重复建包后也中止旧回归并重新完成最终回归。原始尝试/中断记录留在仓库外，未包装成通过或纳入正式提交。

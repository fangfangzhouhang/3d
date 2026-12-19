# 正式采集与标注工作台 · 共同任务

[当前状态](STATUS.md) · [目标](GOAL.md) · [决策](DECISIONS.md) · [交接](HANDOFF.md)

## 分工与基线

| 位置 | 分支和开工版本 | 责任 |
|---|---|---|
| 微型电脑触摸屏 | `integration/kiosk-focus-layout-20261215` · [c78b65f](https://github.com/fangfangzhouhang/3d/blob/c78b65f4eacc63b62773cca20b4236d21ab62be3/context/STATUS.md) | 正式 webui 和 demo 下的设备反馈、实时相机、选片、后台发送、核对回执和恢复 |
| 游戏本审核工作台 | `exp/llm-preannotate` · [c5a481d](https://github.com/fangfangzhouhang/3d/blob/c5a481d2986c5451722a55ae1abab0d3800e9cbe/context/STATUS.md) | 监听、整组核验、收件列表、回执、跨端复验和统一交付 |

现场上次确认的触屏产品是 5952fa7，依据为 ark 此前确认。325afa1 原型和 055bd59 演练接收器仅作历史对照。正式设备配置、部署目录和共享可达性以 Muse 到场核对为准。两端只推对应分支，保留旧版本、历史原件、审核修订和回退入口。

## 怎么才算成功

1. 触屏正常预览来自既有相机入口，区分实机、模拟、无信号。按正式控制桥的相机、ARM、供电、限位、运动及连接状态限制操作。保留停止路径。实机模式无有效帧时禁止替代或补拍，不在本轮动泵、固件或运动安全语义。
2. 显影记录按 run_id 独立。采集人按 group_id 本地看图、缩放、预览调整、改资料、重拍选用、勾选或可撤销移除。发送前不得从旧关组、重启补传或普通单拍旁路自动发布。未选原件只留采集端。
3. 仅显式发送发布选片。共享根 MCV-Captures 在游戏本指向 `D:\Google drive\大创数据库`，微型电脑通过已配置的 archive_dir 访问同一共享根。新组进入 dataset_inbox，收据留在 dataset_receipts，审核库为 cured_uncured_v1，只允许一个游戏本写服务。设备端不直接改工作台索引、标注或训练包。
4. 延续 [v1 数据格式](https://github.com/fangfangzhouhang/3d/blob/c5a481d2986c5451722a55ae1abab0d3800e9cbe/MicroCleaningVision/experiments/llm_preannotate/CAPTURE.md)。清单列原始文件名与原始字节 SHA-256，提交号不变。正式工作台校验整组，发布索引后回读再回执。触屏按版本、组号、提交号、数量、逐张文件名和哈希及时间核对。文件传完不等于工作台已收，已收仍待人工审核。
5. 双端复验覆盖拍 5 选 1、3、5，取消 2、移除 4，重复点击和断线重启仍为 3 张，错误回执不能报成功。验证无人工中转、自动收件与状态更新，补测实机模式在设备替身下走正式路径。合成测试必须隔离，不能据此声称实机已验收。
6. 最后核对两条远端分支、交付清单和共同上下文，交给 Muse 部署提示与核对步骤。现场实拍、真实共享链路、设备保护及物理效果由负责人安排验收。

## 软件交付锁定

- 游戏本工作台程序和复验版本 `ab91b1a75f5521ba5f44b076f55dc03a7959050d`。收件器实现在 `f4bd9f2`，后续仅增强界面复验。微型电脑正式程序 8b549e1，配套证据版本 `4a252c2c33b02b1e91a9d78e1b89fc193463ec3e`。以这对程序为准，两个分支名不相互替代。当前交付头另含共同文档和证据。
- 相同的两端服务复验流程见[工作台交付入口](https://github.com/fangfangzhouhang/3d/blob/exp/llm-preannotate/acceptance/capture-live-1219/DELIVERY.md)，触屏专项见[触屏交付入口](https://github.com/fangfangzhouhang/3d/blob/4a252c2c33b02b1e91a9d78e1b89fc193463ec3e/acceptance/capture-live-1219/TOUCH.md)。双端页面自动对上批次和时间，丢回执、丢组及错误资料已在隔离目录验证。
- 以[接入后选片合同](https://github.com/fangfangzhouhang/3d/blob/ab91b1a75f5521ba5f44b076f55dc03a7959050d/MicroCleaningVision/experiments/llm_preannotate/CAPTURE.md) 为准。触屏页面发送前按整组选择摘要确认勾选和修改，控制桥仍保留请求大小限制。v1 新提交还要核对 metadata_sha256。原件以采集软件写下的 PNG 为准，未改传感器分辨率。现场仍须用真实设备和权限单独验证。
- [交给 Muse 的部署单](MUSE-DEPLOY.md) 明确两个软件根、原有数据、登录任务、实机入口、验收与回退。项目最后目的仍是实物显影闭环，选片和审核只是识别数据入口。
- 这轮验收使用触屏 8b549e1 和工作台 ab91b1a，独立复跑的临时组为 #134069。触屏分支自测另有临时组 #414140，两个不同的测试组不要混读。分支内以往的对焦和原型附件原位保留，当前进度只读共同文档。

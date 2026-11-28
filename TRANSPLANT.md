# 触摸屏栈树移植

- BASE 是仓库 A 事故后导入的快照 a3b8dd1515666816fab1da289fa651831dbcd459。
- STACK 冻结为 feat/tk-retirement 11e501f6d06b4472352bd82058f7f775759a1651。
- MAIN 与本提交的父提交均为 a5b304903e54e008e948375d84f3f4c04a0290e0。
- 第 2.5 门定向验证的业务树为 35ae1f0ac0c2780ba9cd180c3abc936dc9154ae2。
- 裁决来源为 ark 于 2026-11-28 批准的第 2 门裁决与补充授权。

## 三方分类与 21 条裁决

第 2 门的 946 条路径按冻结树分类。只栈改 481、只栈删除 20、只 main 改 12、只 main 删除 82、三方相同 329、双方同改且终态相同 1、双方同改且终态不同 21。

18 条裁决 A 路径属于此次移植的 Web 界面、kiosk 启动器、桥、点动后端及测试。test_jog_panel.py 恢复的是退役后的 STACK 版本。

| 路径 | 批准终态 | Git blob |
|---|---|---|
| MicroCleaningVision/.gitignore | 逐行合并两侧改动 | e19a3e5a92b6b53661c2c3d85b40a390c958c4e7 |
| MicroCleaningVision/README.md | 逐行合并两侧改动 | 4216164238e9d4adb275975feb0bc3e52e319013 |
| MicroCleaningVision/demo/jog_panel.py | 恢复 STACK | 96e94be830b950790afdfdbc0984d605d84de0f7 |
| MicroCleaningVision/demo/manual_jog.py | 恢复 STACK | f973dc97c33e02c603c65b92a565c8b236daf26a |
| MicroCleaningVision/demo/web_bridge.py | 恢复 STACK | 778e871365838af980255155195405c079244fa3 |
| MicroCleaningVision/microcleaning/control_system/serial/stage2_link.py | 按第 2.5 门安全地板及现有调用保留 STACK | eed8ab9a2caaeb13f82ed75a62f2aa04c132a1a9 |
| MicroCleaningVision/test/test_jog_panel.py | 恢复 STACK | d697010a80866889f621a887b939e945bfe01e60 |
| MicroCleaningVision/test/test_web_bridge.py | 恢复 STACK | 3542446aaf71afe14635e6efb51b053c36074da9 |
| MicroCleaningVision/test/test_web_kiosk_config.py | 恢复 STACK | b902d920306a1fb136137a603060200a74260358 |
| MicroCleaningVision/test/test_web_kiosk_launcher.py | 恢复 STACK | e49c48d6312786baf5bf10c43ae6d577e365c756 |
| MicroCleaningVision/tools/kiosk/kiosk.json | 恢复 STACK | 456e42b01c53d97014693a9a89c149377d2776e1 |
| MicroCleaningVision/tools/kiosk/launcher.py | 恢复 STACK | ce0c9a5c10725e878c96efd7fb97acf5e5d7ba69 |
| MicroCleaningVision/webui/README.md | 恢复 STACK | 419cce80b8900ba428141ec8e23cf68baf872796 |
| MicroCleaningVision/webui/app.js | 恢复 STACK | c7932001d248c30a180cbf21a51c694393cf7f5c |
| MicroCleaningVision/webui/components.js | 恢复 STACK | d2f002425d1cdf9439810c5219c9cfc4a9e8a871 |
| MicroCleaningVision/webui/docs/acceptance.md | 恢复 STACK | 115d1a7034e401f8dbd9059ef2468756f87668b1 |
| MicroCleaningVision/webui/docs/test-components-delta1.mjs | 恢复 STACK | 6815fb90c261ae4ff89ed63fb13e2c8b84ed7e3e |
| MicroCleaningVision/webui/index.html | 恢复 STACK | d66ef155f5e84950275612321471a3bf3a953f1a |
| MicroCleaningVision/webui/pages.js | 恢复 STACK | 14c58a4bcbe339488a1f9118a714f16998fb0738 |
| MicroCleaningVision/webui/styles.css | 恢复 STACK | d5ff06c4394e7e1bf99710b255c07fae5c4040d1 |
| MicroCleaningVision/webui/tokens.css | 恢复 STACK | a3552711d473747d5c199d01d34eea42d51069b8 |

personal_agent 取两边共同的子模块指针。workbench_events.py 取三方一致的生产路径对象。

## 补充授权下保留的依赖

| 路径 | 证据 | Git blob |
|---|---|---|
| MicroCleaningVision/tools/kiosk/config.py | 调用方强制与单边删除 · demo/web_bridge.py:26、tools/kiosk/launcher.py:15,17、test/test_web_kiosk_config.py:9 导入。 | 57fb102ceb0fa7be712857eb6ebead0d7e1b0c5b |
| MicroCleaningVision/tools/kiosk/install_kiosk_task.ps1 | 调用方强制 · webui/README.md:212 的部署命令依赖该脚本，保留原件供调用。 | f0bfaf49e06b019b6ee7354e12fff6811e05aeed |
| MicroCleaningVision/webui/assets/home.webp | 调用方强制 · webui/pages.js:13 首页渲染直接加载。 | 301720f7272ccc32a6390871e12f20604d9ee369 |
| MicroCleaningVision/webui/assets/icons/home.svg | 调用方强制 · webui/pages.js:250、webui/components.js:5,8 当前导航图标。 | 185788d9ea4bedc5f604eff05ed64441ffb70074 |
| MicroCleaningVision/webui/assets/icons/layout-dashboard.svg | 调用方强制 · webui/pages.js:251、webui/components.js:5,8 当前导航图标。 | 1eee3282da7c305be552be1ff74a1ed72b6ded78 |
| MicroCleaningVision/webui/assets/icons/file-report.svg | 调用方强制 · webui/pages.js:253,255、webui/components.js:5,8 当前导航图标。 | 13723cbd1f95cbb202c41f7a90f408b293220c30 |
| MicroCleaningVision/webui/assets/icons/arrows-move.svg | 调用方强制 · webui/components.js:21 默认图标，webui/pages.js:234 与 webui/app.js:66,171,201 可进入对应组件展示。 | bdda4f871250d1873240c8fb6bdaee368cb8d402 |
| MicroCleaningVision/webui/assets/icons/LICENSE | 随活调用恢复 · 四份被调用的图标按原树随附许可与版权通知。 | 3e82379dab3fe93d9ee22251949604ed63ddea39 |
| MicroCleaningVision/test/test_jog_stop.py | 单边删除与测试仲裁 · 补充授权指定全跑，webui/README.md:71 列为现行测试，覆盖 STOP、写锁及记账。 | 038d8672a91fce3ef960441c627650ba67a7b66d |
| MicroCleaningVision/test/test_manual_jog.py | 单边删除与测试仲裁 · webui/README.md:69 列为现行测试，test/test_manual_jog.py:274,349-365 覆盖停止、位置失效、解除武装和无 Tk 导入。 | 15ceeac94a9389a1f1260d6c1ab3c3027e940ee7 |
| MicroCleaningVision/demo/motion_mode.py | 调用方强制与单边简化 · demo/manual_jog.py:202-213 传 on_link 以登记和释放活动链路，MAIN 仅移除了可选参数和回调。保留 STACK 既有可选接口。 | df75e015efc1185bd914f48da5631c403bb60b93 |

## 第 2.5 门

保留同连接即时 STOP、排队回复过滤、写入尝试记账与写锁串行化。独立 Stage2 TX 诊断在写锁释放后记录。共享 F103 保有自己的会话和日志。

- 定向测试结果 · 204 passed, 108 subtests passed in 20.78s。
- 冻结方法对照和定向日志留在 D:/ShareCache/repo-backup-20261128/ 的 gate-25-stage2_link.md 与 remaining-gates-20261128。

## 冻结来源链

- ea3e4f4ea3e455b61dc3810da09b3cd7c661dc07 · 恢复 personal_agent 的子模块指针。
- 43f478b262196da10d4e668387ec9d872ae7ae8e · 把手动调整接入工作页。
- e70cb66a78741e279bb5f7394f64332c4065f840 · 加入全景复核和多轮复检。
- 59ffc6c6d6494bbab01e50a762cda2ec009f554f · 显示逐目标清洁率并修订字幕。
- ca6732221cf8c7632baade7c52dc69a029c17244 · 防止触摸手势误退出 kiosk。
- 64e028395e8047c1822466b90899e7f7ae42862f · 增加触摸交互反馈。
- f85ab0486dca49a973fa8edccd30c0000528f224 · 实现形状标注编辑。
- d832b26ac79076797d9b5dfbc610ce86906887ed · 接入形状渲染、环路导航和手动处理台。
- 7ae8fe871574a3de57b43db1fe1a61700474868b · 加入 XY 滑动对齐、旋钮与触摸滚动审计。
- 180ee22819ac50a568213d95d0322efc99a2fb1e · 实现双轴并拖、人工提交与处理反馈刷新。
- 0c7d4e5e9e936dfabde2da4a1e14196dd2988569 · 主交互切换到滑动调整，退役点击点动并冻结手动 API。
- 8c1c1e09f883fba4aed7699760655c838ea0076c · 归档运行包并接入带确认的数据集上传。
- 9125db7dbb85ec84bdb5b66f3d6b663c4814dfb7 · 通过服务端回执确认上传完成。
- 37f7177ac35703bf42abe9a22951235b4bc84639 · 接入串口诊断与原始帧日志，保留同连接 STOP。
- c6a07c0e2e7cc1086488125c9494204750cca031 · 把点动工厂接入 kiosk。
- 47613a5ba29475c8fa2fed9e2acd660afb47c55d · 在已有点动页接入实机控制台入口。
- 303098703a4d8568b7a6c042dca82f50ba98b12a · 接入 MindVision 预览与 Mock 回退。
- 1fe8cf59efd4eed05a3fdfaf1c27a1408e489a39 · 接入 Z 轴点动协议、位置账本、软限位和页面。
- 0b8936dcfd979e5d56d84b90c0e81548a9bc5873 · 预留实体限位、READZ 状态及 home_z 意图。
- 1345cc15366464a780a1650809194143087e7094 · 实现虚拟旋钮 V1、独立测试页和测试。
- c1e1cabaf6f065f5a9b85993ecfb803a3bc30496 · 分开 Z 轴上下限位，home_z 由下限位放行。
- 12ad654ed771423948f516b9611017bfd3a64d38 · 把虚拟旋钮与双限位栈汇合。
- ce2124ffe652471f0df7cd29891475ad82364cd0 · 记录旧 Tk 工作台退役前的只读盘点。
- 11e501f6d06b4472352bd82058f7f775759a1651 · 退役旧 Tk 工作台及其相关测试。

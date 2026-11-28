# 树移植交付

## 安全注记

跟踪的 kiosk 配置中维护 PIN 为未设置。运行配置缺失时维护入口拒绝解锁。已批准的 .gitignore 合并保留 MAIN 删除该目录本机覆盖文件忽略规则的改动。实际暂存以冻结路径白名单为准，本机覆盖文件未进入提交。软件测试使用串口替身和本地 Mock 桥，未进行实物操作。

## 冻结来源与备份

- A 的 feat/tk-retirement 冻结尖端 11e501f6d06b4472352bd82058f7f775759a1651。BASE 为 a3b8dd1515666816fab1da289fa651831dbcd459。
- 仓库 B 的本地 main 与保险分支仍为 a5b304903e54e008e948375d84f3f4c04a0290e0。初次移植的父提交同为此哈希。
- rebase 前移植提交 e6594216bdb3602db71299a4cc31d8419218a4a9，rebase 后移植提交 64fb5ef191cdbece9b7ad9cbbecf1af8f985044c，父提交 907f918504bac3dcb6aa687f2de359a45e3001cb。移植提交中的 TRANSPLANT.md 保留基于旧基线的原始施工记录。本交付报告记录新的父提交与复验。
- 审核来源为 ark 2026-11-28 的第 2 门裁决及补充授权。
- 仓库 B · D:\ShareCache\repo-backup-20261128\B-all-local-branches.bundle · SHA256 53c8c591849cd06098d49fa21d0216ea39a068fce8a8bdb743c93a85d0acd07a，git bundle verify 通过。
- 仓库 A · D:\ShareCache\repo-backup-20261128\A-feat-tk-retirement.bundle · SHA256 c92d90a19092bace473bbb4abee4ceb3d7bb988c46c46fcbd5c7d784d8d9f811，git bundle verify 通过。

在新目录中恢复时使用以下命令。

```powershell
git clone --branch main -- 'D:/ShareCache/repo-backup-20261128/B-all-local-branches.bundle' 'D:/ShareCache/repo-restore-B-20261128'
git clone --branch feat/tk-retirement -- 'D:/ShareCache/repo-backup-20261128/A-feat-tk-retirement.bundle' 'D:/ShareCache/repo-restore-A-20261128'
```

## 双基线

| 来源 | Python | JavaScript |
|---|---|---|
| B MAIN | 761 通过、0 失败、1 旧 Tk 跳过、305 子测试通过 | 固件布局 1/1 |
| A 冻结 STACK | 831 通过、0 失败、0 跳过、368 子测试通过 | 第 1 门仅复核 Python |

基线失败集并集为 0。B 的跳过是全量运行中无法读取 Tk 的 ttk/button.tcl，文件在独立 Tcl 里可读。此跳过单独记录。

## 分类及原裁决

原分类共 946 条，分别为只栈改 481、只栈删 20、只 main 改 12、只 main 删 82、三方相同 329、双方同改终态相同 1 与双方同改终态不同 21。

| 路径 | 裁决及来源 | 终态 |
|---|---|---|
| MicroCleaningVision/.gitignore | ark 裁决 B，逐行合并 | e19a3e5a92b6b53661c2c3d85b40a390c958c4e7 |
| MicroCleaningVision/README.md | ark 裁决 B，逐行合并 | 4216164238e9d4adb275975feb0bc3e52e319013 |
| MicroCleaningVision/demo/jog_panel.py | ark 裁决 A，恢复 STACK | 96e94be830b950790afdfdbc0984d605d84de0f7 |
| MicroCleaningVision/demo/manual_jog.py | ark 裁决 A，恢复 STACK | f973dc97c33e02c603c65b92a565c8b236daf26a |
| MicroCleaningVision/demo/web_bridge.py | ark 裁决 A，恢复 STACK | 778e871365838af980255155195405c079244fa3 |
| MicroCleaningVision/microcleaning/control_system/serial/stage2_link.py | ark 补充授权，第 2.5 门主动保留 STACK 行为 | eed8ab9a2caaeb13f82ed75a62f2aa04c132a1a9 |
| MicroCleaningVision/test/test_jog_panel.py | ark 裁决 A，恢复 STACK | d697010a80866889f621a887b939e945bfe01e60 |
| MicroCleaningVision/test/test_web_bridge.py | ark 裁决 A，恢复 STACK | 3542446aaf71afe14635e6efb51b053c36074da9 |
| MicroCleaningVision/test/test_web_kiosk_config.py | ark 裁决 A，恢复 STACK | b902d920306a1fb136137a603060200a74260358 |
| MicroCleaningVision/test/test_web_kiosk_launcher.py | ark 裁决 A，恢复 STACK | e49c48d6312786baf5bf10c43ae6d577e365c756 |
| MicroCleaningVision/tools/kiosk/kiosk.json | ark 裁决 A，恢复 STACK | 456e42b01c53d97014693a9a89c149377d2776e1 |
| MicroCleaningVision/tools/kiosk/launcher.py | ark 裁决 A，恢复 STACK | ce0c9a5c10725e878c96efd7fb97acf5e5d7ba69 |
| MicroCleaningVision/webui/README.md | ark 裁决 A，恢复 STACK | 419cce80b8900ba428141ec8e23cf68baf872796 |
| MicroCleaningVision/webui/app.js | ark 裁决 A，恢复 STACK | c7932001d248c30a180cbf21a51c694393cf7f5c |
| MicroCleaningVision/webui/components.js | ark 裁决 A，恢复 STACK | d2f002425d1cdf9439810c5219c9cfc4a9e8a871 |
| MicroCleaningVision/webui/docs/acceptance.md | ark 裁决 A，恢复 STACK | 115d1a7034e401f8dbd9059ef2468756f87668b1 |
| MicroCleaningVision/webui/docs/test-components-delta1.mjs | ark 裁决 A，恢复 STACK | 6815fb90c261ae4ff89ed63fb13e2c8b84ed7e3e |
| MicroCleaningVision/webui/index.html | ark 裁决 A，恢复 STACK | d66ef155f5e84950275612321471a3bf3a953f1a |
| MicroCleaningVision/webui/pages.js | ark 裁决 A，恢复 STACK | 14c58a4bcbe339488a1f9118a714f16998fb0738 |
| MicroCleaningVision/webui/styles.css | ark 裁决 A，恢复 STACK | d5ff06c4394e7e1bf99710b255c07fae5c4040d1 |
| MicroCleaningVision/webui/tokens.css | ark 裁决 A，恢复 STACK | a3552711d473747d5c199d01d34eea42d51069b8 |

- .gitignore 将 STACK 的 data/runs/ 增项和 MAIN 删除本机覆盖忽略条目逐行保留，合并 blob e19a3e5a92b6b53661c2c3d85b40a390c958c4e7。
- README 保留 MAIN 增加的 8 行，核对在合并版第 3–10 行逐字节相同。STACK 移除的三条旧 Tk 命令未回流，合并 blob 4216164238e9d4adb275975feb0bc3e52e319013。
- personal_agent 取共同 gitlink 0baccbe7053bc401a30d98e97d7bff63b10d05f2。Tk 退役后的 test_jog_panel.py 不含旧 JogPageTk 用例。

## 自主裁决记录

| 冲突点及类别 | 保留依据 | 取舍与验证 |
|---|---|---|
| 即时 STOP · 调用方强制和单边删除 | demo/web_bridge.py:170–175 连接 JogController，demo/manual_jog.py:117–135,339–345 调用 request_stop()。 | 保留同连接即时 STOP，舍弃 MAIN 移除该入口的简化。test_web_bridge.py::RealBridgeTests::test_real_stop_reaches_raw_port_while_read_is_blocked 与 test_jog_stop.py 通过。 |
| STOP 回复归属 · 单边删除和测试仲裁 | test_jog_stop.py:443,456,463,474 覆盖串入帧、排队 STEP 与有界读取。 | 保留有界读取和排队回复过滤，舍弃 MAIN 写后只读一帧的方式。冻结 Stage2 解析和 F103 测试全过。 |
| 取消与记账 · 调用方强制和单边删除 | test_jog_stop.py:239,407,418 覆盖取消、未写帧无运动尝试，test_stage2_link.py 和 test_position_lifecycle.py 覆盖在途失败处理。 | 保留写锁内、尝试底层写 MOVEXY 前设置尝试标志及 OPERATOR_STOPPED，舍弃 MAIN 在进入交换前标记和去掉操作员归因的简化。 |
| 日志与锁 · 单边纯增和单边删除 | STACK stage2_link.py:382–408 锁内写及 flush，锁释放后记录独立 Stage2 TX。f103_session.py:106–117 保持共用会话日志。 | 保留有限帧日志和串行写。替身检查确认部分写入 TX 在释放锁后记录，绑定共享会话时 Stage2 跳过本层诊断。F103 的会话自身日志行为照旧。 |

stage2_link.py 的 BASE、STACK、MAIN blob 分别为 64949ce22799019847a6fdf5c5b934093d07ee73、eed8ab9a2caaeb13f82ed75a62f2aa04c132a1a9、81f52305aa0d4b07467a30f41f5fe2f1d8c1e27c。批准终态与 STACK blob 一致。

| 逐路径补充裁决 | 分类与调用证据 | BASE / STACK / MAIN | 决定与验证 |
|---|---|---|---|
| MicroCleaningVision/tools/kiosk/config.py | 调用方强制与单边删除 · demo/web_bridge.py:26、tools/kiosk/launcher.py:15,17、test/test_web_kiosk_config.py:9 导入。 | 57fb102ceb0fa7be712857eb6ebead0d7e1b0c5b / 57fb102ceb0fa7be712857eb6ebead0d7e1b0c5b / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。在定向 pytest 回归验证。 |
| MicroCleaningVision/tools/kiosk/install_kiosk_task.ps1 | 调用方强制 · webui/README.md:212 的部署命令依赖该脚本，保留原件供调用。 | f0bfaf49e06b019b6ee7354e12fff6811e05aeed / f0bfaf49e06b019b6ee7354e12fff6811e05aeed / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。按现行文档入口核对，保留部署脚本但不执行安装。 |
| MicroCleaningVision/webui/assets/home.webp | 调用方强制 · webui/pages.js:13 首页渲染直接加载。 | 301720f7272ccc32a6390871e12f20604d9ee369 / 301720f7272ccc32a6390871e12f20604d9ee369 / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。按活动页面及浏览器回归核对。 |
| MicroCleaningVision/webui/assets/icons/home.svg | 调用方强制 · webui/pages.js:250、webui/components.js:5,8 当前导航图标。 | 185788d9ea4bedc5f604eff05ed64441ffb70074 / 185788d9ea4bedc5f604eff05ed64441ffb70074 / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。按活动页面及浏览器回归核对。 |
| MicroCleaningVision/webui/assets/icons/layout-dashboard.svg | 调用方强制 · webui/pages.js:251、webui/components.js:5,8 当前导航图标。 | 1eee3282da7c305be552be1ff74a1ed72b6ded78 / 1eee3282da7c305be552be1ff74a1ed72b6ded78 / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。按活动页面及浏览器回归核对。 |
| MicroCleaningVision/webui/assets/icons/file-report.svg | 调用方强制 · webui/pages.js:253,255、webui/components.js:5,8 当前导航图标。 | 13723cbd1f95cbb202c41f7a90f408b293220c30 / 13723cbd1f95cbb202c41f7a90f408b293220c30 / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。按活动页面及浏览器回归核对。 |
| MicroCleaningVision/webui/assets/icons/arrows-move.svg | 调用方强制 · webui/components.js:21 默认图标，webui/pages.js:234 与 webui/app.js:66,171,201 可进入对应组件展示。 | bdda4f871250d1873240c8fb6bdaee368cb8d402 / bdda4f871250d1873240c8fb6bdaee368cb8d402 / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。按活动页面及浏览器回归核对。 |
| MicroCleaningVision/webui/assets/icons/LICENSE | 随活调用恢复 · 四份被调用的图标按原树随附许可与版权通知。 | 3e82379dab3fe93d9ee22251949604ed63ddea39 / 3e82379dab3fe93d9ee22251949604ed63ddea39 / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。按活动页面及浏览器回归核对。 |
| MicroCleaningVision/test/test_jog_stop.py | 单边删除与测试仲裁 · 补充授权指定全跑，webui/README.md:71 列为现行测试，覆盖 STOP、写锁及记账。 | 038d8672a91fce3ef960441c627650ba67a7b66d / 038d8672a91fce3ef960441c627650ba67a7b66d / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。在定向 pytest 回归验证。 |
| MicroCleaningVision/test/test_manual_jog.py | 单边删除与测试仲裁 · webui/README.md:69 列为现行测试，test/test_manual_jog.py:274,349-365 覆盖停止、位置失效、解除武装和无 Tk 导入。 | 15ceeac94a9389a1f1260d6c1ab3c3027e940ee7 / 15ceeac94a9389a1f1260d6c1ab3c3027e940ee7 / — | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。在定向 pytest 回归验证。 |
| MicroCleaningVision/demo/motion_mode.py | 调用方强制与单边简化 · demo/manual_jog.py:202-213 传 on_link 以登记和释放活动链路，MAIN 仅移除了可选参数和回调。保留 STACK 既有可选接口。 | df75e015efc1185bd914f48da5631c403bb60b93 / df75e015efc1185bd914f48da5631c403bb60b93 / d6f7c843416b7dc8696c906e9a1db9c469469a9f | 保留 STACK 原对象，舍弃 MAIN 的删除或简化。在定向 pytest 回归验证。 |

首次测试输入缺少已分类删除的旧安全套件，其后发现恢复后的桥缺少已被 MAIN 删除的配置模块。恢复 10 条依赖后，实测 48 项失败，其中点动执行出现 _stage2_move() 不接受 on_link 参数。MAIN 对 motion_mode.py 的改动仅移除该可选回调及其类型导入。按活调用保留原接口后，在同一轮回归覆盖 kiosk 调用及既有独立命令行。
- 最终定向验证 · 204 passed, 108 subtests passed in 20.78s。

### Stage2 原始逐方法对照

| 方法或区域 | STACK 增删及行为 | MAIN 增删及行为 |
|---|---|---|
| 模块导入与 logger | +5/−0，引入日志、写锁上下文和串口打开诊断工具。 | +0/−1，移除 `Event, Lock` 导入。 |
| `__init__` | 0/0，保留写锁、取消事件、即时 STOP 和运动尝试状态。 | +0/−6，移除写锁和上述实例状态，保留 `read_limit` 字段。 |
| `request_stop` | +2/−2，仍锁内写入并 flush 即时 STOP，改用 `_locked_write()` 延后 TX 帧诊断。 | +0/−23，删除同连接即时停止入口。 |
| `_check_stop` | 0/0，保留检查取消事件并抛出 `OPERATOR_STOPPED`。 | +0/−4，删除方法。 |
| `transmit` | +1/−1，缺串口错误增加可用端口信息，保留取消检查和实际开始写入时的运动尝试记账。 | +4/−7，去掉取消检查和错误码覆盖，改为在调用 MOVEXY 的 `_exchange()` 前设置局部 `motion_attempted`。 |
| `close` | 0/0，保留与写入共用锁，对连接进行摘除。 | +2/−3，取消取出和清空连接时的写锁。 |
| `_stop_without_cancel` | 0/0，保留连接为空就返回，避免清理阶段仅为 STOP 打开端口。 | +0/−4，删除空连接保护，进入可能打开连接的 `_exchange()`。 |
| `_exchange` | +3/−2，改用写锁上下文和收集写入字节，增加 RX 帧日志。保留取消检查、有界读和异协议及旧回复过滤。 | +8/−37，直接写入及 flush 后只读一次并解析；去掉写锁、取消检查、有界多读、串入帧和排队回复过滤。 |
| `_locked_write` | +11/−0，新增上下文，串行化写入及 flush，在释放写锁后调用 TX 诊断。 | 0/0，无此方法。 |
| `_debug_frame` | +9/−0，新增原始字节 DEBUG 帧，绑定共享会话即跳过本层日志，诊断异常不打断串口操作。 | 0/0，无此方法。 |
| `_write_payload` | +3/−2，记录底层实际接受的写入字节，包含部分写入供锁外诊断。 | +0/−2，移除独立方法，将原写入和 flush 逻辑放进 `_exchange()`。 |
| `_ensure_connection` | +1/−16，独立开口改用 `open_serial_port()`，保留已有连接、共享会话、外借连接和注入工厂的分支。 | 0/0，维持 BASE 的开口和连接获取逻辑。 |
| **合计** | **+35/−23** | **+14/−87** |

## origin/main 停点查实与重放

- Muse 经 GitHub 查实，907f918 是 2026-11-16 合入的 PR #39「Z轴移动改动」的合并提交。远端自该日起停在该提交。上轮发现差异缘于本地 main 长期未更新。
- 确认的祖先前进链为 a5b3049 → baafb69 → 02a6664 → 907f918。依 ark 续跑单，只把 feat/stack-transplant 重放到已 fetch 的 907f918。
- rebase 实际无冲突。17 条上游路径与原移植的 534 条变更路径无交集。15 个固件文件和两份说明文档均继承上游原件，无需逐行合并，两份文档的 PR #39 记录逐字保留。

## 第 4 门 · rebase 后树级对账

- 校验提交 64fb5ef191cdbece9b7ad9cbbecf1af8f985044c，树 636475089331ed320d58b2da9d25f6752c421f5d。
- 预期为 907f918 的树叠加原移植的 534 条路径变更。共核验 953 条，新树有 861 条，零不匹配。原 946 条核对结果继续留档。
- stage2_link.py 仍为 eed8ab9a2caaeb13f82ed75a62f2aa04c132a1a9。20 条 Tk 退役路径保持不存在，三个保护后端及 personal_agent 指针保持原移植终态。

| 继承路径 | 907f918 与移植树共同 Git blob |
|---|---|
| MicroCleaningVision/firmware/common/board/stm32f10x_it.c | a2486416af5d37075f69660bc916c4d4de115aa2 |
| MicroCleaningVision/firmware/common/keil/stage2-stepmotor.uvprojx | d861b2305bda9398afdcd8ad782b924065fb3e4b |
| MicroCleaningVision/firmware/common/main.c | a0c37c9fa5264ba9e8f20ff2f3b28d083289c933 |
| MicroCleaningVision/firmware/common/scripts/run-host-tests.ps1 | d5763290a599dbf5000531eeb7bd6ac879cdc2a3 |
| MicroCleaningVision/firmware/common/tests/support/fake_board.c | f1d3a780841e9ddc3447b2907571300088111fe9 |
| MicroCleaningVision/firmware/common/tests/support/fake_stm32.h | 70fbe812cb4baeee7af9d5c497b99331ed80f3c9 |
| MicroCleaningVision/firmware/motion/limit_input.c | a829182915ff575ae2dcbab4a11c6586ebf81d4d |
| MicroCleaningVision/firmware/motion/limit_input.h | 7e41fa8d0d7564d7c7a0f77af87bebb3c69f3c61 |
| MicroCleaningVision/firmware/motion/stepmotor.c | 5161c5a5f39d0bb4545c5f0e4e36a06ea1f27480 |
| MicroCleaningVision/firmware/motion/stepmotor.h | cf7c4de320b4d2d45b27e241ecd4316a6403455e |
| MicroCleaningVision/firmware/motion/tests/test_limit_input.c | b4b888643b76708be5fdcb8178066297a1b54b37 |
| MicroCleaningVision/firmware/motion/tests/test_stepmotor.c | b5f90822283b63a69838a20c22b001fc4d52030b |
| MicroCleaningVision/firmware/motion/tests/test_z_axis_config.c | 8de948047dc50a9e8d9d1396d60657b158580131 |
| MicroCleaningVision/firmware/motion/z_axis_config.c | c9e8dcbc814a6dc7b0389805408e3717dea861b9 |
| MicroCleaningVision/firmware/motion/z_axis_config.h | d38505b494d4d99c820fd3318b13c3e02bccf530 |
| MicroCleaningVision/说明文档/进度记录/实时进度记录.md | a91fe44f5681b6b972f0aef004bb103de0b40aa6 |
| MicroCleaningVision/说明文档/项目记忆/EXPERIMENTS.md | 00907ecc970014708594e990afab16554b7a8a3a |

## 第 5 门 · rebase 后全量回归

- Python 831 通过、368 个子测试通过，0 失败、0 跳过。运行摘要为 831 passed, 368 subtests passed in 93.44s (0:01:33)。
- 现行 JavaScript 83 通过、0 失败、0 跳过，沿用已验收的 10 个入口。
- 浏览器 E2E 19 通过、0 失败、0 跳过，沿用 13 个现行与兼容入口。浏览器和 E2E 日志对应相同提交的隔离检出。
- 各套件计数与 rebase 前一致，双基线并集失败 0 → 完成失败 0，新增失败 0。

历史 JavaScript 的 15 条失败来自 webui/docs/test-components-delta1.mjs、test-components-delta3.mjs、test-components-delta4.mjs，均已在冻结 STACK 逐项复现。它们断言旧点动盘、精调或报告字段，属于版本快照。现行组件验收使用 webui/docs/run-components-delta10.mjs 所列八个入口，再加旋钮和固件布局。相关口径见 webui/README.md 第 46–56 行及 webui/docs/acceptance.md 第 1194、1305 行。

旧 Delta 11 浏览器断言来自 webui/docs/test-dataset-upload-delta11.mjs，在冻结 STACK 上同样命中 4 !== 1。它要求点击上传即发 POST 且只有单按钮。Delta 12 改为先确认且确认前零 POST，现行验收跑 webui/qa/test-dataset-upload-delta12.mjs。上述历史用例留原始对照证据，现行零失败判定取当前契约与已验收入口。

本轮浏览器复用已校验的仓外进程清理适配器，只作用于套件自启的本地 Mock 桥。截图留在隔离检出。软件结果不作为实际设备验证。

## 第 6 门 · 发布记录

- 交付先作为第二个提交落在移植分支。最终授权只覆盖 feat/stack-transplant。
- 第 6 门 fetch 后 origin/main 为 907f918504bac3dcb6aa687f2de359a45e3001cb。
- 交付分支 dry-run失败。完整错误见本节与测试日志。

交付分支 dry-run的 Git 输出

```text
fatal: could not read Username for 'https://github.com': terminal prompts disabled
```

## 相对 907f918 的改动量

下表统计移植和交付两项提交。二进制计入文件数并单列。仓外发布回读补记单独保存。

| 分类 | 文件数 | 增行 | 删行 | 二进制 |
|---|---:|---:|---:|---:|
| 生产代码 | 67 | 8725 | 4539 | 1 |
| 测试 | 66 | 9506 | 3390 | 0 |
| 文档与证据 | 403 | 278442 | 13 | 198 |
| 合计 | 536 | 296673 | 7942 | 199 |

交付日志保留上一轮证据、rebase 全路径对账及本轮测试输出，测试会话值延用原有遮盖。

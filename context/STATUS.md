# STATUS — 当前状态（活文件，每个检查点更新；压缩/换 agent 后先读 GOAL 再读本文件）

## 2026-12-12 施工记录（以下按检查点追加，以最后一项为准）

- 准备完成。远端 main 和四支 HEAD 与下表一致，已在云端保存 backup/20261212-* 本地引用。集成分支 integration/kiosk-six-step 基于 b748f3d，1f7b715 单修审核排除重启，f1430f9 先定坐标契约。四模块定向回归已翻正，全套在跑。无硬件授权，未接泵，待核对测试身份、各支提交与推送后再逐段合入。GOAL 与施工单红线相符。当前施工单见同目录工单。

## 开工时仓库状态（GitHub fangfangzhouhang/3d，2026-12-12 实查）

- main = b748f3d（PR #48，2026-12-05 合入，含 XY 尺度单源/扫描行程预检/触摸屏修复）
- feat/xy-auto-calibration = aec12cf（测微尺自动标定，离线模块，未接触摸屏）
- feat/stitch-alignment = bd15867（扫描拼接对齐，离线重拼，未接触摸屏）
- feat/recheck-ledger = c7a9f51（复检判据+逐团账本，未接触摸屏）
- feat/autofocus-scoring = f4ec9a5（对焦评分+自适应搜索，未接触摸屏）
- 测试基线：main 974 主测试 + 396 子测试；四支 989/1000/990/1021

## 第一轮独立验收结论（2026-12-12，Muse 逐行读代码 + 亲手复现全部反例）

有条件通过离线能力，暂缓合并与实机接入。四支均为「静默的错误成功」：

- XY：隔条刻线变淡 → 解算 640.6 步/mm 被接受（真值 320，整倍数错，CV 仅 0.02%）；且原算法要求唯一长标记线，现有设备没有。
- 拼接：局部周期纹理（周期 48px > 搜索半径 32px）真位移 408 输出 360 且接受（评分 0.985）；重扫失败重启后旧图重现。
- 复检：后图提亮 12 灰度 → 去除率 91.7% 误判通过；结构切断 IoU 0.958 仍 gold_passed；账本同图换编号可重复入账。
- 对焦：双峰（主峰 415µm/副峰 370µm）相位不利时 focused 于 370，误差 45µm；save_focus 删复核记录改目标仍可保存。
- main 继承 bug：排除目标重启后重新纳入（target.review 只 _publish 未 _save_session）。

## 进行中任务

施工单《大创-施工单-四模块修复与触摸屏六步整合-20261212.md》已派云端 Codex：
第 1 步四支修复反例（XY 含改算法：配准追踪+自相关+合理性闸门）→ 第 2 步逐段合并 → 第 3 步触摸屏六步整合（页面逻辑/说明可视化/视觉层级/复检走通不阻碍）。
组织方式补充（待 ark 决定是否补发）：第 1 步四工作树并行可派子 agent；合并与整合单分支串行，禁多子 agent 同写桥与前端；第 1 步后独立审核 agent 构造新反例验收（不修代码）；合并裁决归 ark。

## 待办/阻塞

- [ ] 云端交付后 Muse 亲验（反例复现+回归身份+截图逐页审），ark 裁决合并
- [ ] 施工单桌面副本未落（游戏本 2026-12-12 晚不可达），开机后补放
- [ ] ARM 上电感知接线：原定 12-12 考后实验室推进已取消（ark 眼睛不适），等稳定后重定时间
- [ ] 测微尺采购未定（已定先改算法按已有设备试，采购作后续独立复核）
- [ ] B2 入库流水线未开工（ark 自己做，施工单已交付）
- [ ] 真实数据集仍为零：首个真实采集组未拍；识别模型未部署（只有接口桩）
- [ ] 顾老师待确认：未固化定义/合格与过显判据/金标准件/实际树脂与 PGMEA 参数/乙醇与 PGMEA 工艺链冲突

## 高频细节（易忘，勿丢）

- COM23 = F407 模块，COM21 = 灯板，别混。固件 v3.3.3，USART3 PC10/PC11，TF 卡槽须空。
- 微型电脑重启默认回 Mock，real 模式是单独会话进程；改开机默认 real 已推迟到真链稳定后。
- 桥端口 8765，健康检查 GET /api/health；部署保留 kiosk.local.json 与 data/。
- 游戏本本地 main 被 D:/mcv-z-build 工作树占用（陈旧+未提交固件改动），建分支以 origin/main 为准。
- 删除铁律：写死完整路径、先列内容核对、不用模式筛选删；完成即推 GitHub 或留异机副本。

- 扩展独立复验。集成 HEAD 58a03e3（本文更新前），main b748f3d 未动。XY 6f62ae0 已推，拼接 bd15867 工作树待提交，对焦 b11cd51、复检 f5751ef 已推初修。各支首轮全套均通过，基线 974 个身份保留。独立新图暴露高噪周期、双肩漏峰、局部反光误过，补入 6 个红例及 1 个对照后定向已绿。阻塞为三支全量复测和清单更新，完成后才开始串行集成。未授权实机。

- 第一步完结。GitHub 四支 feat/stitch-alignment 5c727a2、feat/autofocus-scoring 37b45ce、feat/recheck-ledger be42d93、feat/xy-auto-calibration 6f62ae0。原反例与追加样例通过，各支清单核对、基线 974/974、HTTP 4+7 和 Web 49/49。未接实机。
- 集成第 1/4 项，父 HEAD dea74ca，引入 feat/stitch-alignment 5c727a2。冲突文件 无。待本节点全量回归，未过不推进。下一项 autofocus-scoring。

- 上一合入 6511d43 全量 1014 passed, 1 warning, 396 subtests passed in 83.04s (0:01:23)，974 身份齐全，HTTP 4+7。
- 集成第 2/4 项，父 HEAD 6511d43，引入 feat/autofocus-scoring 37b45ce。冲突文件 DELIVERY.md、HANDOFF.md。待本节点全量回归，未过不推进。下一项 recheck-ledger。

- 上一合入 2999339 全量 1074 passed, 1 warning, 396 subtests passed in 90.53s (0:01:30)，974 身份齐全，HTTP 4+7。
- 集成第 3/4 项，父 HEAD 2999339，引入 feat/recheck-ledger be42d93。冲突文件 DELIVERY.md、HANDOFF.md、MicroCleaningVision/demo/web_bridge.py。待本节点全量回归，未过不推进。下一项 xy-auto-calibration。

- 上一合入 a382d6b 全量 1095 passed, 1 warning, 406 subtests passed in 93.15s (0:01:33)，974 身份齐全，HTTP 4+7。
- 集成第 4/4 项，父 HEAD a382d6b，引入 feat/xy-auto-calibration 6f62ae0。冲突文件 DELIVERY.md、HANDOFF.md。待本节点全量回归，未过不推进。下一项 盘点页面和状态机。

- 第二步四支合入，集成 HEAD 49b0d86，本节点 Python 与 HTTP 通过，保留 974 身份，Web 各节点串行复测中（并发首轮一个按钮等待超时）。桥冲突保留恢复原图与判断重扫失败两段，四份交接保留。完成接入前盘点，见 DELIVERY。下一步工作区六步、报告和维护页，实机仍未授权。

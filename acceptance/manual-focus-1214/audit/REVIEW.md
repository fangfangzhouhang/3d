# 手动控制、全屏与扫描前对焦独立审核

2026-12-14。审核对象为 integration/kiosk-six-step-manual-focus-20261214 在 f1751901c8a606ad055c72b252f159440be9a532 上的未提交快照。只读源工作树，所有操作在本目录的独立副本完成。桌面 12 月 14 日同名施工单及「三轴合一」设计图是本次行为判断依据。仓内 context/GOAL.md 仍列扫描、标点、对焦的旧顺序，新单明确要求对焦前置。未改动该文件。

## 结论

在所测离线范围内，首轮三个可复现问题已在更新版全部消失。未发现仍需阻断该版本离线交付的高风险缺陷。现场只有上限位时，本分支仍不会自行授权下行。实机对焦、自动回位和触摸手感均未验收。

## 首轮反例与同条件复测

以下三项均在 800×480 和 1920×1080 复现。两次复测复用完全相同的 [独立脚本](review-browser.mjs)，脚本 SHA-256 为 959B0AC385DBAEF01B04774049F27717D4CB1EA534D65D3217D8B753678998A6。脚本记录观测数值，判定依据列于下表。

| 反例与触发方式 | 首轮表现 | 末次复测 | 代码位置，均相对 MicroCleaningVision |
|---|---|---|---|
| 手动页从 40% 连按两次 PageUp，桥请求延时 450 ms，立即点击退出并重进 | 退出前为 60%，只发出 50%，重进显示 50% | 先后发送 50%、60%，重进显示 60% | 首轮 webui/live-view.js 的 disconnectedCallback 清空队列。末版同文件第 83–107、437–446 行将队列绑定到会话，webui/app.js 在断线及忙碌状态取消待发值 |
| 向手动页发送有 PNG 文件头且不能解码的帧 | 图像 naturalWidth 为 0，仍标为相机实时画面，没有无信号提示 | 出现「无信号」「重新连接相机」 | 末版 webui/live-view.js 第 142–153、230–238 行 |
| 工作台两次同点鼠标点击，每次按下与抬起之间都插入一条状态刷新 | 静态画面能开全屏，插入刷新时不能打开。触摸同场景正常 | 静态鼠标、跨刷新鼠标与跨刷新触摸均能进入全屏 | webui/app.js 重建 #content。末版 webui/live-view.js 第 32–65 行核对鼠标抬起时是否仍命中相机 |

原始观测见 [首轮](initial/browser-observations.json)、[第一次复测](recheck-1/browser-observations.json)、[最终复测](browser-observations.json)。初始三文件和末版各关键文件的 SHA-256 见 [版本清单](versions.json)。最后一次复测同步了防止挂载空会话清空亮度队列的补充修改及扫描失败提示更新，末版 live-view.js 的 SHA-256 为 F07F298D8FE51470ECA5AD733F6D333B78EEBF6ACA3F08EF295BF5C074C94310。

## 界面与全屏

- 对照设计图人工查看离线 [800×480 截图](manual-800.png) 与 [1920×1080 截图](manual-1920.png)。三轴合并、XY 十字、Z 两键、五个步长、停止和退出均可见。页面滚动尺寸等于视口，默认关闭「更多」时所测可见按钮、读数、亮度和限位文字无交叠或越界。小屏 XY 键约 60×54、Z 键 93×54 CSS 像素，大屏分别为 140×131、215×131。夹具用较长的 X −29300、Y 29500、Z 13540 读数。未做像素级同图判断。
- 触摸两点横向距离 38 px 不开全屏，偏移 10×5 px 可打开，上限位从未触发变为触发时弹回并显示「Z 上限位已触发」。两尺寸均无脚本错误或外部请求。全屏入口排除标点、全景与人工微调区域，扫描、待确认与忙碌时禁入。此处未做真实手指标点试验。
- 复跑本版 webui/qa/test-live-fullscreen.mjs。Node 统计 1 个父测试和 2 个尺寸子测试通过，不能解读为 3 组尺寸。[日志](review-live-contract.log) 与 [分项记录](fullscreen-UNbVOT/summary.json) 覆盖无信号、普通拍照及带角色的分组请求、保存失败不降级、桥断连、亮度、解武装与确认恢复。所有请求均拦截，仅证明交互与请求契约，未独立验证 PNG/JSON 文件落盘。

## 扫描前对焦与兼容

[独立测试](review_focus.py) 使用项目 Mock 桥和离线夹具，禁止打开或枚举串口。独立变更输入及故障注入，重用原有运动确认和标点辅助函数。3 项均通过，见 [日志](review-focus.log)。

1. 起点为 X 73、Y −38 步。完成起点对焦、35 格扫描、标点、固定高度下的 XY 定位、人工微调、模拟回位复检和保存。起点与扫描记录的 Z 同为 315 步，报告为 focus_first、focused、completed，保存后已解武装。[模拟报告](run-independent-02-report.json)
2. 在最后一格采图时将模拟 Z 账本从 0 改成 1。已采到第 35 格，桥仍标记 stopped 并返回 live。删掉 focus_first 字段重试也会因旧起点失效而被拒，没有新增串口替身写入。
3. 从未选择起点对焦的旧入口直接执行 detect，扫描后进入旧第 2 步，未伪造起点对焦。旧存档恢复选择规则另在 demo/web_bridge.py 第 378–390 行和 webui/six-step.js 第 8–17 行核对，未独立重启并遍历全部历史存档。

另复跑 test/test_scan_origin_focus.py 中低置信跳过、下行未放行、对焦待确认时撤权这 3 项，均通过。见 [日志](review-focus-regression.log) 和 [低置信跳过报告](run-branches-01-report.json)。跳过报告保留 previous.status 为 low_confidence，Z_focus 为空，固定高度 400 步，整轮标为 incomplete。

## 未验证与交接注意

- demo/web_bridge.py 第 1618–1633、1875–1891 行读取可选 down_ready，当前分支的 _focus_requirements 尚未生成该字段。在本次上限位单独安装的配置下，系统将拒绝自动对焦并允许明确跳过。webui/six-step.js 第 243 行和 demo/web_bridge.py 第 2194–2198 行的自动回位仍要求已装下限位。合入另一张下行放行施工单后，应对接真实放行条件再复测，保留现有拒绝保护。
- 所有浏览器输入来自本地拦截的离线测试图和状态，图中「实机」是测试字段。无真实相机取图、照明、机械运动、限位接线、实机闭环、真实部署或物理触摸试验。未执行全量回归、提交、合并和推送。
- [复测脚本](review-browser.mjs) 在本目录执行，使用 MCV_PLAYWRIGHT_PATH 和 MCV_QA_BROWSER 指向本地 Playwright 包及 Chrome。Python 从本目录运行 python -m pytest -q -s -p no:cacheprovider review_focus.py。复跑时请复制到独立目录以保留原证据。


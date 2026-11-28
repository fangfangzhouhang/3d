# MicroCleaningVision Web Kiosk — 一期 / Mock only

本机、零构建的 Web 界面框架，只接 Mock，不能据此放行实机。工作页完成合成图识别、人工审核、模拟清洗、复检与本机归档；点动页完整复用已有意图层、人工确认桥、JogController 和 Stage2 安全链，串口为 MockF103Serial。detect / review / monitor / report 保留独立占位页。

## 运行与边界

在 MicroCleaningVision 目录，使用已经能运行原项目的 Python 环境：

~~~powershell
python -B -m demo.web_bridge --mock
# 浏览器打开 http://127.0.0.1:8765/
# 可用 --port 8768、--output-root 指定端口和独立运行目录
~~~

HTTP / SSE / 配置 / 看门狗仅用 Python 标准库；识别与合成图仍用原工程已有 NumPy / OpenCV 等依赖，没有新增包。前端为 ES Modules + Custom Elements，无构建步骤、CDN、在线字体或远程运行时请求。
本次解释器：D:\大创\3d\MicroCleaningVision\.venv\Scripts\python.exe。该路径不是部署要求。
--real / --connect-only 在装配设备前以 MODE_NOT_ALLOWED 拒绝退出，Bridge(mode=...) 同样先拒绝。UI没有可启用真实设备的模式开关。默认数据目录为 output/web_kiosk/。

| 层 | 代码 | 职责 |
|---|---|---|
| 前端 | app.js / pages.js / components.js | 展示状态、采集意图，不生成串口命令 |
| 本机桥 | demo/web_bridge.py | 协议、单工作线程、会话、确认期限、SSE、Mock场景适配 |
| 原执行链 | jog_panel → manual_jog → Stage2 / motion_gate | 意图翻译、一次性武装、确认、上限、回执、位置账本 |

点动唯一入口是 ControllerJogSink.jog(JogIntent)。人工归零只记当前参考点，不自动移动。位置为脉冲账本，320步/mm为名义换算，不是反馈或实测位移。超过20000步整条拒绝，不截断。拒绝、20秒超时、停止、迟到编号和非布尔确认均不能放行，每次尝试消耗一次武装。STOP与桥重启均使位置未知；工作流复位不伪造点动参考点。

扫描、审核与复检使用桥端确定性合成场景，未装配 CleaningLoop，不派发泵或运动命令。旧目标的逐目标率来自 Delta 4 Mock 脚本面积；Delta 7 人工轮廓的清洗前面积来自几何，残留按原脚本比例缩放（见文末）。结果 evidence=synthetic_ui_scenario、physical_effect_verified=false。人工排除目标保留在审计清单中，但不计入报告顶栏 before/processed/residual 与最终结论；未达标名单仅包含本轮纳入且原始去除率低于达标线的目标。未照抄原型中未经验证的对焦合格分数、6400步行程限值或洁净结论。

### Delta 5 退出防手滑与验证入口

页面关闭根 overscroll 和普通区域的原生触摸手势；现有滚动容器显式保留 `pan-y`。启动时增加同 URL 历史保护项，内部视图切换用 `replaceState`，后退时补回当前视图；根容器抑制右键/长按菜单。原「Logo 长按 4 秒 → PIN → 维护菜单」与 PIN 校验保持。仓库启动器仅新增 Edge 参数 `--overscroll-history-navigation=0`，原进程存活判据不变。

Delta 5 复现命令如下；浏览器 QA 只启动本机 Mock，长按验到 PIN 键盘出现即停，不提交 PIN。Playwright 为仓外测试工具，默认位于 `%TEMP%/mcv-delta5-tools/node_modules/playwright`，可通过 `MCV_PLAYWRIGHT_PATH` 指定；没有新增应用运行依赖。

~~~powershell
node --test webui/docs/test-components-delta1.mjs webui/docs/test-components-delta4.mjs webui/docs/test-components-delta5.mjs
$pythonDelta5 = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
& $pythonDelta5 -B -m unittest discover -s test -p 'test_web_kiosk_launcher.py' -v
$env:MCV_QA_PYTHON = $pythonDelta5
node webui/docs/verify-gestures-delta5.mjs
node webui/docs/compare-tests-delta5.mjs
~~~

最终同集 886 项保留原 6 failures / 1 error，新增失败 0；组件 38 项、启动器 8 项通过。完整证据与局限见 [Delta 5 验收记录](docs/acceptance.md#delta-5退出防手滑页面层与启动器层2026-11-10)。Delta 4 的面积口径、脚本和历史证据继续见下节。Windows 策略、微型电脑部署与现场触屏验证不在本轮范围。

### Delta 4 面积口径与历史验收入口

`rate=(1-area_after/area_before)*100` 以百分数保存原始浮点，`rate_display` 保存四舍五入整数；`passed` 使用桥端唯一 `PASS_RATE=90` 与原值比较。`rounds[].mean_rate` 是该轮纳入目标原始率的算术平均，`mean_rate_display` 是平均后取整的值，`below_ids` 是仅允许复洗的名单。复洗继续以各目标最初的 `area_before` 为分母。前端只读取这些字段，完整结构与证据见 [Delta 4 验收记录](docs/acceptance.md)。

Delta 4 历史组件与浏览器验证入口如下。当前 Delta 7 的验证入口见文末；旧的一点补标交互断言已由完整形状编辑保存验证替代。`*-delta3*` 的旧计数口径脚本、截图与归档保留为历史快照，不作为 Delta 4 的验算入口。

~~~powershell
node --test webui/docs/test-components-delta1.mjs webui/docs/test-components-delta4.mjs
$env:MCV_QA_PYTHON = 'D:\大创\wt-web-kiosk\MicroCleaningVision\.venv\Scripts\python.exe'
node webui/docs/verify-loop-delta4.mjs
node webui/docs/compare-tests-delta4.mjs
~~~

## 批准的基线依赖补入

分支 feat/web-kiosk-ui，基线 main@43afea6b4687caf803a4a4eeb63c03dee9f6718e。
main没有 manual_jog.py / jog_panel.py；负责人已批准从指定main建分支并原样引入必需依赖。
下列7个文件与 a5f6d0d 的Git blob完全一致：

- demo/manual_jog.py
- demo/jog_panel.py
- demo/motion_mode.py
- microcleaning/control_system/serial/stage2_link.py
- test/test_manual_jog.py
- test/test_jog_panel.py
- test/test_jog_stop.py

motion_mode / stage2_link 是原控制器需要的连接回调、停止锁存依赖，不是在本任务中重写。
未引入依赖 KeyboardJogAdapter 的 test_jog_intent.py，因为main尚无该范围外Tk适配器；Web端到端意图由新协议测试覆盖。motion_gate、contracts、firmware及其余既有引擎文件相对基线不变，wt-jog-integrate未修改。

## 桥协议 mcv-web-v1

所有JSON响应含 protocol="mcv-web-v1"。只绑定127.0.0.1；Host必须为127.0.0.1:实际端口。Origin存在时须完全匹配本机来源；不开CORS。POST需要state返回的当前会话X-MCV-Token。令牌用于浏览器会话隔离，PIN不是对同机恶意用户的安全边界。

| 端点 | 语义 |
|---|---|
| GET / | 静态UI；本地JS/CSS/允许的图像字体 |
| GET /api/health | status=ok、mode=mock、session，供看门狗检查 |
| GET /api/state | 完整状态快照 |
| GET /api/events | SSE完整状态事件与心跳，重连重新给快照 |
| POST /api/intents | 意图JSON，最大8192字节 |
| 其他 | 404；禁止路径逃逸，不提供源码/日志下载 |

~~~json
{
  "protocol":"mcv-web-v1",
  "request_id":"每次人工操作新建的UUID",
  "intent":"jog",
  "args":{"dx":1,"dy":-1,"steps":32}
}
~~~

成功响应为 {"protocol":"mcv-web-v1","accepted":true,"duplicate":false}，只表示受理；实际执行结果由state/logs/position回传。
同会话缓存最近512个已受理request_id。相同编号与载荷返回duplicate=true，不重执行；编号重用但载荷不同返回REQUEST_ID_REUSED。此缓存不是跨重启持久事务。前端不自动重发意图；断网先核对状态，SSE重连绝不重播动作。

Delta 1 仅增加日志可选字段 `operator_message`，供操作员显示动作、轴向、步数和完成状态；原 `id/time/message` 字段及语义保留。最近操作不显示 id，时间显示为本地 HH:mm:ss；日志抽屉展开“详情”才显示 id 与原始 message。桥启动后无需追溯性改写旧日志。

### 意图清单

| intent | args | 条件与效果 |
|---|---|---|
| zero | {} | 确认后记录人工参考点，也可解除停止 |
| arm / disarm | {} | 位置已知、空闲时一次性武装 / 解除 |
| jog | dx,dy为-1/0/1且不全0；steps正整数 | JogIntent → 原控制器；超限整条拒绝 |
| stop | {} | 忙碌或待确认时可用；取消、停止、位置未知 |
| confirm | id,answer:boolean | 匹配当前请求且未过期，单次有效 |
| camera.open | {} | 仅idle；打开合成画面 |
| detect | {} | 仅live；抓图、识别、进入review |
| target.select | id | review显示详情 |
| target.review | id,approved:boolean | review且空闲时修改纳入名单 |
| target.close | {} | 关闭详情浮卡 |
| clean | {} | review且有纳入目标，20秒确认后模拟处理 |
| reset | {} | 空闲时重开工作场景、解除武装，不伪造点动参考点 |
| light | enabled:boolean | 合成画面展示，不控制真实照明 |
| maintenance.unlock | pin:string | 每分钟最多5次尝试；解锁窗口120秒 |
| maintenance.action | command | continue/restart_ui/exit/reboot；后三项须launcher管理且空闲 |

### 状态与事件

~~~json
{
  "protocol":"mcv-web-v1","session":"每次桥启动不同","revision":1,"mode":"mock",
  "phase":"idle","step":-1,"camera":false,"pump":false,"stopped":false,
  "position":{"known":false},"armed":false,"busy":false,
  "steps_per_mm":320,"max_steps":20000,"confirmation":null,
  "targets":[],"selected":null,"report":null,"frame":null,"focus":null,
  "light":true,"logs":[],"error":null,"maintenance":false,
  "kiosk_managed":false,"csrf_token":"本次会话令牌"
}
~~~

position完整字段沿用PositionState.to_dict()；已知时含x_steps/y_steps。frame为本机PNG data URL，focus为合成图拉普拉斯方差，无实物合格阈值。
targets含id/name/x/y（画面百分比）/area（px²）/approved/cleaned。
confirmation为{id,kind,lines,expires_at}，kind=zero/motion/clean。expires_at为Unix秒供倒计时，后端使用monotonic期限，前端时钟不能延长授权。
logs最多100条{id,time,message}。phase：
idle → live → capturing → detecting → review → planning → cleaning → rechecking → done；
任一步可stop → stopped。step对应抓图/识别/审核/规划/清洗/复检/归档，done为7表示七步全完成。

~~~text
id: 42
event: state
data: {"protocol":"mcv-web-v1","session":"...","revision":42,...}

: heartbeat
~~~

约1秒心跳，状态变化立即唤醒推送。同session只接受非倒退revision；session变化清旧确认并提示重新归零。单工作线程与generation取消标记阻止旧任务在停止后继续改变状态或归档。

错误响应：{protocol,error,message}。
- 400：PROTOCOL_MISMATCH、INVALID_REQUEST_ID、INVALID_ARGS、INVALID_JOG、INVALID_ANSWER、UNKNOWN_INTENT、INVALID_COMMAND、TARGET_UNKNOWN、INVALID_JSON。
- 403：HOST_DENIED、ORIGIN_DENIED、TOKEN_DENIED、PIN_INVALID、PIN_NOT_CONFIGURED、MAINTENANCE_LOCKED；MODE_NOT_ALLOWED用于启动/构造拒绝。
- 409：BUSY、STOPPED、POSITION_UNKNOWN、CONFIRM_EXPIRED、REQUEST_ID_REUSED、INVALID_PHASE、NO_APPROVED_TARGETS、LAUNCHER_REQUIRED。
- 404 NOT_FOUND；413 BODY_SIZE（无效长度为400）；415 CONTENT_TYPE；429 PIN_RATE_LIMIT；500 INTERNAL_ERROR。

## 页面注册与组件

在pages.js定义Custom Element并注册，Shell无需修改：

~~~js
customElements.define('mcv-new-page', NewPage);
registerPage('new','新页面','mcv-new-page','file-report',false,4);
~~~

参数依次id/title/component/icon/internal/navOrder。数字navOrder进入主导航；null出现在维护菜单注册页列表；internal=true不进入正式导航。
页面只读取this.data.state，按钮设置data-action/data-args，由Shell转发，不调用控制器。

components.js导出button/icon/mount/fill/nav/View。gallery内陈列16类组件及全部要求状态：

| 组件 | 输入/变体 |
|---|---|
| mcv-dot | ok/mid/near/空；限值距离须有依据，否则灰点 |
| mcv-metric | label/value/unit/status/limit、tone a–d、state |
| mcv-big-status | 枚举标签 |
| mcv-tile | 图标/主副标、pressed/selected/disabled+reason/danger |
| button() | primary/次按钮/danger |
| mcv-segments | 2–8档options、value、action |
| mcv-jog-pad / mcv-arm | 八方向与中心；顶部 disabled/reason 或 armed 横幅；武装一次按钮，已武装时禁点，demo 仅演示 |
| mcv-safety | 常驻G0药丸 |
| mcv-glass | 目标详情、双动作、关闭 |
| mcv-confirm | 后果文案、20秒倒计时、取消/确认 |
| mcv-steps | step，horizontal切换横排 |
| mcv-hint | info/warning/danger |
| mcv-check | 整行审核复选 |
| mcv-toggle | 仅持续开关类控件（如模拟照明）；武装不使用开关 |
| mcv-pin | PIN/数值共用；numeric=true，数值范围由业务层定义 |
| mcv-toast / mcv-log | 短提示 / operator_message（缺省回退message）、HH:mm:ss；details=true 仅用于日志抽屉内部详情 |

Gallery演示按钮不发运动意图。入口为Logo长按4秒 → PIN → 组件展示。
图标本地vendored Tabler SVG；MIT许可、固定提交和清单在assets/icons/LICENSE、source.json。CSS mask使用当前文字色，无运行时外链。来源：https://github.com/tabler/tabler-icons

## 字体、令牌与换屏

tokens.css为主题入口：bg/card/card2/line；ink/paper/muted/faint；accent/on-accent；ok/mid/near；tone-a/b/c/d；radius/tile-radius/gap/pad；text/small/title/reading；touch/tile/header。
stop固定#9e4f43，不能随主题改变。功能色只用于小状态点与危险操作。

按负责人最新指令统一衬线体：font-serif优先Source Han Serif SC / Noto Serif SC，回退Georgia + SimSun / Songti SC / serif。本机已安装Noto Serif SC。没有打包或联网下载字体，目标机字体回退须真屏确认。
UI缩放87.5% / 100% / 112.5%修改根字号、保存localStorage；正文最低14 CSS px，按钮最低56px、方向与数字键最低64px。

横屏左栏内部滚动，不挤压画面；小横屏控制带展示当前可用动作。竖屏画面跨两列置顶，工作页导航移到底部，点动改为单列主区。页面可纵向滚动，顶部全局停止始终保留，在确认/维护遮罩上方也能操作。
三视口实测与截图见docs/acceptance.md，视觉对照见design-qa.md。

## Kiosk与退出

~~~powershell
# 真屏部署时由负责人执行；本次没有运行这些部署命令
pythonw tools/kiosk/launcher.py
.\tools\kiosk\install_kiosk_task.ps1 -Pythonw '目标机现有环境\pythonw.exe'
~~~

kiosk.json 是已跟踪模板，pin 必须为 null。部署时在同目录未跟踪的 kiosk.local.json 本地生成 4–12 位数字字符串 PIN（保留前导零）；不得将值写入提交、说明、截图或测试夹具。tools/kiosk/*.local.json 已被 .gitignore 排除。测试用运行时随机 PIN 和临时目录。

launcher 和桥共用 tools/kiosk/config.py：先读 --config 指定的模板，再读同目录、同 stem 的 .local.json 覆盖本机设置；PIN 仅接受本地文件，模板中非空 PIN 也忽略。port 默认8765；heartbeat_seconds 默认2且不超过2；browser 可指定Edge路径。

缺少/格式无效的本地 PIN 时：Mock 和看门狗仍可启动；桥和 launcher 日志明确 WARNING，维护解锁返回 403 PIN_NOT_CONFIGURED，不生成、不回退、不记录 PIN。此时维护菜单/组件展示不能解锁，须由维护人员配置本地文件并重启后使用；普通工作/点动/停止不受影响。模板仍在历史提交中存在的旧值不再有效；本轮未重写 Git 历史。
launcher先启动桥、等health通过，再启动独立user-data-dir的Edge kiosk。每2秒检查桥及浏览器进程。看门狗只拉进程，绝不调用意图或重发运动。
维护命令带桥session，以原子文件写给launcher；旧session丢弃。退出/重启电脑先写maintenance-exit.flag，再关闭本launcher专属浏览器树与桥，防止被拉回。重启界面只重启浏览器；桥崩溃重启将位置置未知。
退出/重启仅PIN解锁且launcher管理时可用，直接运行桥会拒绝。重启电脑还有后果确认。PIN不能代替操作系统权限隔离。
计划任务脚本被手动执行时才注册当前用户登录启动、普通权限任务，并输出显示方向、触摸校准、睡眠、任务栏等人工清单，不自动改系统策略。
本次没有注册任务、启动实际Edge kiosk、重启电脑或部署工控机。5秒恢复目标仍需真实Windows kiosk验收。

## 测试与后续分工

~~~powershell
python -B -m unittest discover -s test -p test_web_bridge.py -v
python -B -m unittest discover -s test -p test_web_kiosk_launcher.py -v
python -B -m unittest discover -s test -v
node --check webui/app.js
node --check webui/components.js
node --check webui/pages.js
~~~

新增桥23项、看门狗8项通过。全量857项：5 failure / 10 error / 21 skipped；同解释器基线762项：5 failure / 10 error / 19 skipped。失败集合完全相同；Tk环境报tcl_findLibrary，不能宣称全套绿灯。逐项对照与日志在docs/。
负责人下一步：Muse验收真屏触控、Edge自愈、维护退出和登录自启；ark定版字体、版式、一期范围。实机运动、G0、标定、真实清洗另行验收。本地提交后停下，不push、不提PR。



## Delta 1 验证

逐项交付、同环境基线和截图见 [验收 Delta 1](docs/acceptance.md#delta-1免真屏微调)。本轮字体栈与主题令牌取值不变；仅对点动禁用组件背景使用现有 card2 与黑色的 50% sRGB 混合。状态移位和 X/Y 首排布局不修改设备状态语义。真实字体回退、顶光可读性、触控和 150% 缩放留待实屏。

~~~powershell
python -B -m unittest discover -s test -p 'test_web*.py' -v
node --test webui/docs/test-components-delta1.mjs
python -B webui/docs/verify-layout-delta1.py
~~~

## Delta 6 交互层与验证入口

Delta 6 在 `ca67322` 的原 UI 上增加共享动效令牌、按压/加载反馈、长按进度环、数字滚动、微调按住连发与统一弹窗配方。静态版式、颜色、字号及文案保持；禁用透明度按本轮要求统一为 55%（基线普通按钮42%、不可用方向键100%）。报告没有折叠区，标题与内容采用进入报告页时 220ms 淡入落位。一次武装仍仅放行一次点动尝试，连发不自动武装或确认。严格 PNG 对照仍有200个单通道差为1–2的像素，门禁为 REVIEW_REQUIRED，详见验收记录。

逐项实现、完整回归差集、Delta 5 同状态截图对照、浏览器 pageErrors 和复现命令见 [Delta 6 验收](docs/acceptance.md#delta-6原-ui-加交互层2026-11-10)。本轮仅在 `D:\大创\wt-delta6` worktree 本地提交，不合并、push 或部署；浏览器证据为本地 Mock，未验证真实硬件效果。

## Delta 7 补标形状编辑器

审核页点击补标或空白图，先进入壳内编辑器；支持圆、矩形、椭圆、多边形和自由描边，成形后可改点、加删点、平移和撤销/重做。点“完成”才由 `target.annotate` 写桥账本；人工目标的“改形状”保持原编号，取消不写更改，脏轮廓先确认。旧目标缺少轮廓时需要显式重画，不从 UI 圆环伪造半径。

几何存原图 px，面积按既有全景范围/尺寸映射换算为 Mock mm²。新人工 T6 的残留按旧 `98/150`、`0/150` 比例缩放，35%→100% 和全流程75%→98%不变；旧目标不迁移，PASS_RATE=90、轮次、判定和硬件门禁不变。会话及原 JSON 归档保留 shape/points 或互斥的圆参数。

当前组件入口为 `test-components-delta5/6/7.mjs`，完整 Edge 链路为 `test-editor-delta7.mjs`（不要设置 `MCV_EDITOR_ONLY`），桥与兼容专项为 `test_*_delta7.py`。四张指定截图、T6绝对面积新旧表、有效886项完整回归、失败差集及复现命令见 [Delta 7 验收](docs/acceptance.md#delta-7补标形状编辑器)。严格视觉仍为 `REVIEW_REQUIRED`；[逐项视觉说明](docs/pixel-review-delta7.md) 保留复检15px/max3和新入口相关分隔线的实际差异，没有放宽容差。交付为 `feat/web-kiosk-ui-delta7` 上的单一提交，停在该分支等验收，不合并、推送、部署或接实物。

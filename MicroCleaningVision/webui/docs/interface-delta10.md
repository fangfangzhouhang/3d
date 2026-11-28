# Delta 10 单污渍人工处理接口 v1

本接口服务于正式滑动微调页和单目标处理台。五个动作是进入处理 `enter`、提交移动 `move`、点喷 `spray`、复检 `recheck`、读状态 `state`。按 2026-11-13 续跑裁决，扫描、审核、脚本清洗、复洗、停止、全局归零、原流程确认和维护继续使用原主流程接口；它们不伪装成这五个动作。人工处理不新增第六个动作或后门端点。

当前实现仅为 **Mock / synthetic_ui_scenario / 未接实机**，位置是脉冲账本估算；点喷和复检数字是确定性模拟，不是物理定位、相机复检或真实清洁效果。覆盖半径读取桥常量 `SPRAY_COVERAGE_RADIUS_MM=1.2` mm，页面标注“待实测”。

## 传输与统一信封

- `POST /api/treatment`，`Content-Type: application/json`，沿用原桥的 loopback、Origin 和 `X-MCV-Token` 校验。
- 请求严格为 `{protocol,request_id,action,args}`；`protocol="mcv-treatment-v1"`，`request_id` 为非空唯一字符串，`action` 只能取上述五个英文名，`args` 为下表规定的对象。不通过新增字段夹带其他命令。
- 成功返回严格为 `{protocol,request_id,action,status,data}`；协议、请求编号和动作与请求一致；`status` 为 `ok` 或 `pending`。正在等待人工确认或后台执行时为 `pending`，不等于已移动或已落账；通过 `state` 读取完成后的权威结果。
- 错误返回严格为 `{protocol,error,message}`，`error` 为稳定错误码，`message` 为可展示的拒绝原因；HTTP 状态沿用桥的 400/403/409 等拒绝语义。页面必须显示原因，不能把拒绝当成功。

## 五动作请求与响应

| 动作 | args 的全部字段（无额外字段） | data |
| --- | --- | --- |
| `enter` 进入处理 | `id: string \| null` 必填 | `id` 为污渍编号时返回目标状态；`null` 为无目标模式，只返回平台状态 |
| `state` 读状态 | `{id: string \| null}` 或 `{all: true}`，二者互斥 | 单条与 `enter` 同结构；全量为 `{platform:平台状态,targets:目标状态[]}` |
| `move` 武装阶段 | `{phase:"arm"}` | `{state:当前进入对象的状态,movement:移动状态}`，仅武装下一次移动尝试 |
| `move` 提交阶段 | `{phase:"submit",x_steps:integer,y_steps:integer}` | 同上；两轴为有符号脉冲步数，不全为 0；提交后须等待原人工确认 |
| `move` 确认阶段 | `{phase:"confirm",confirmation_id:string,answer:boolean}` | 同上；编号须匹配未过期的原确认请求，布尔 false 表示拒绝 |
| `spray` 点喷 | `{id:string}` 必填 | 目标状态；`target.history[-1]` 是本次新增条目，包含喷后残留、清洗率、判定与来源 |
| `recheck` 复检 | `{id:string}` 必填 | 目标状态；`target.history[-1]` 是本次新增复检条目 |

无目标模式是编号要求的明确例外：扫描前 `idle/live` 可以进入；页面不展示点喷/复检，不创建虚构污渍、残留、清洗率、判断或目标历史。接口 `enter/state` 的 `id:null` 也不返回 `target/alignment` 字段。`spray/recheck` 不接受 null 编号。

### 权威状态字段

平台状态严格为 `{id:null,mode:"platform",position,ledger_sequence}`。目标状态严格为 `{id:string,mode:"target",position,ledger_sequence,target,alignment}`。

| 对象 | 全部字段与类型 |
| --- | --- |
| `position` | `known:boolean`、`x_steps:integer\|null`、`y_steps:integer\|null`、`reference_epoch:string\|null`、`status:string` |
| `target` | `id:string`、`included:boolean`、`area_before:number`、`residual:number`、`cleaning_rate:number`、`rate_display:integer`、`verdict:"unjudged"\|"passed"\|"residual"`、`spray_count:integer`、`history:object[]` |
| `alignment` | `reference_mm:{x:number,y:number}`、`nozzle_mm:{x:number,y:number}\|null`、`delta_mm:{x:number,y:number}`、`distance_mm:number\|null`、`position_known:boolean`、`invalidated:boolean`、`readonly:boolean` |
| `movement` | `phase:"arm"\|"submit"\|"confirm"`、`position:position`、`ledger_sequence:integer`、`confirmation:object\|null`、`busy:boolean`、`armed:boolean` |

`number` 必须有限；`integer` 不接受布尔值。`ledger_sequence` 为桥端持久化的非负落账序号，每次完成 jog 加一，预览、入页、读状态、点喷和复检不增加。`position` 是当前已落账位置，不是本地预览。图像坐标 Y 向下，账本坐标由既有轴约定定义；页面在生成提交步数时只转换一次，接口本身接收账本轴的有符号步数。

`target.history` 保留既有条目原结构与历史值；来源名称严格保持“脚本轮次 / 处理台点喷 / 单目标复检”。初始条目与不同动作条目有各自的既有元数据，不强行抹平成同字段记录；新增记录不改写先前轮次/报告快照。点喷延用距离 ≤0.10 mm 残留×0.30、≤0.30 mm ×0.60、更远×0.90；T3 初始偏移 (+0.45,−0.30) mm、T6 (−0.38,+0.22) mm，其余为 0。

## 安全链和提交完成条件

移动契约必须完整经过 **一次性武装 → 原人工确认 → 既有执行器 → 落账**。`move(phase=arm)` 不产生移动；拖动、松手和撤销本地预览也不产生移动。只有用户点击“确认移动”才调用 submit，并同时提交两轴整步。一次武装只放行一次尝试；取消、拒绝、超时或失败后不能复用。

单条上限由桥既有每轴上限约束，当前每轴绝对值最多 20000 步。两轴分别判定，不把两轴之和或整条路径累计当作单条上限。超过上限的目标由页面分段，各段须再次显式武装与确认，不自动连续授权。submit 不跳过原确认框；confirm 的 true 也不伪造执行成功。失败保留原位置失效/停止规则。前一段已落账后撤销剩余预览，保留已完成位置，不自动反向。

`pending` 只是执行中的回执；完成条件是随后 `state` 返回预期位置与递增的 `ledger_sequence`，并且原确认和 busy 均结束。主流程人工微调的原审核、确认修正/撤销与参考点生命周期继续由原流程负责；接口不能用页面缓存替代这些关卡。

原主流程人工微调 active 时，接口 `position` 对应该上下文的桥端临时脉冲账本；主账本保持冻结，直到原“确认修正”完成。临时位置、偏移和已完成意图栈同样由桥持久化，重启后可继续原确认或逐意图反向撤销；页面不复制这份账本。

原主流程已进入“确认修正”或逐意图撤销 `cancelling` 状态时，新的 `move(phase=submit)` 一律拒绝并消耗已有武装；位置和落账序号不变。武装后的非法 phase、错误字段或其他被拒移动尝试同样不能保留武装。必须回到原流程允许的对位阶段后，才能再次发起新的滑动移动。

## 持久化与未来替换

状态只存桥端。页面之间只传编号（或 null），进入时必须向桥读取；页面可保留未批准的本地拖动预览，但不能建立第二份位置、清洗结果或历史账本。离开重进、刷新及桥进程以同一输出目录重启后，按编号读回位置、落账序号、残留/清洗率/判定和历史。进程重启测试与真实整机断电/重启实验须分别报告，不能把前者写成后者。

将来接真清洗流程、真电机时替换的是桥后的实现与经过验证的持久化恢复策略，**本接口动作、字段与安全链语义不变**。真实硬件位置若失去可信参考，仍须返回未知/失效，不能用持久化数字冒充物理反馈。任何真实执行仍需项目当次人工授权。

以下机器可读字段表由 `test_interface_delta10.py` 读取并与真实 Bridge 响应逐项对照；这是契约的一部分。`=value` 表示必须相等的字符串字面值，其余对象类型引用同名字段表。

<!-- DELTA10_SCHEMA_BEGIN -->
```json
{
  "protocol": "mcv-treatment-v1",
  "actions": ["enter", "move", "spray", "recheck", "state"],
  "request": ["protocol", "request_id", "action", "args"],
  "response": ["protocol", "request_id", "action", "status", "data"],
  "error": ["protocol", "error", "message"],
  "platform": {"id":"null","mode":"=platform","position":"position","ledger_sequence":"integer"},
  "target_state": {"id":"string","mode":"=target","position":"position","ledger_sequence":"integer","target":"target","alignment":"alignment"},
  "position": {"known":"boolean","x_steps":"integer|null","y_steps":"integer|null","reference_epoch":"string|null","status":"string"},
  "target": {"id":"string","included":"boolean","area_before":"number","residual":"number","cleaning_rate":"number","rate_display":"integer","verdict":"unjudged|passed|residual","spray_count":"integer","history":"object[]"},
  "alignment": {"reference_mm":"xy","nozzle_mm":"xy|null","delta_mm":"xy","distance_mm":"number|null","position_known":"boolean","invalidated":"boolean","readonly":"boolean"},
  "xy": {"x":"number","y":"number"},
  "movement": {"phase":"arm|submit|confirm","position":"position","ledger_sequence":"integer","confirmation":"object|null","busy":"boolean","armed":"boolean"},
  "move_response": {"state":"state","movement":"movement"},
  "all_response": {"platform":"platform","targets":"state[]"}
}
```
<!-- DELTA10_SCHEMA_END -->

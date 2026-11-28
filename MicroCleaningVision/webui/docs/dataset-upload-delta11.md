# Delta 11 运行数据包与上传接口

本接口与 [Delta 10 五动作](interface-delta10.md) **并行新增、互不影响**。五动作的协议、字段、动作集合和移动安全链不变。dataset 接口只操作已经生成的数据包，不启动扫描、运动或喷射。

本次实现和验收全部使用 Mock。`uploaded` 表示拉取程序确认目标目录落盘；“上传到云”是按钮名称，本单没有部署云服务，也没有完成真实跨机或实物清洗验收。

## 本地布局与生成时机

桥生成一份报告时，同步固化一份包，然后把 `run_id` 写进报告。正常复检完成和停止后显式生成报告使用同一路径。停止本身继续保持原行为：先停止并作废位置，不自动生成缺少复检的数据；已有完成轮次时，可经原 `recheck.finish` 请求生成报告，停止状态不解除。

`MCV_DATA_DIR` 指定数据根目录，未设置/空值时为项目 `MicroCleaningVision/data/`。在独立环境运行测试时应给该变量指定临时目录。结构如下：

```text
data/
  index.json
  runs/<run_id>/
    manifest.json
    report.json
    images/
      panorama_before.png
      panorama_before.svg   # 当前 Mock 全景的原始展示字节
      panorama_after.png
      panorama_after.svg
    focus/
      focus_index.json
```

桥原来只有进程 session，没有每次运行编号；本版在固化时生成 UTC 日期时间和账本序号，例如 `20261114T061612814285Z-000001`，登记进 manifest 和 index。重置/重扫后不会复用上次图像。当前尚未出报告的当轮全景来源随既有会话存档保存，进程重启恢复后仍使用该轮原始来源。已经固化的包不随后续点喷、复洗或页面切换改写。

`index.json` 是 JSON 数组，每包只有以下状态记录。时间使用带 UTC 偏移的 ISO 8601，未发生的时间/路径为 `null`：

```json
{"run_id":"20261114T061612814285Z-000001","state":"local","created_at":"2026-11-14T06:16:12.814285+00:00","queued_at":null,"uploaded_at":null,"remote_path":null,"zip_sha256":"64位十六进制SHA256"}
```

状态只有 `local → queued → uploaded`，包目录内没有状态文件。桥用锁串行化本进程的状态变更，以临时文件、flush/fsync、原子替换更新总账；包先在独立临时目录完成，再改名发布并登记总账。崩溃留下的未登记目录不会被自动上传。当前约定同一数据根目录由一个桥进程拥有。

## manifest v1 与来源

顶层字段固定为 `schema_version=1`、`run_id`、`created_at`、`data_kind`、`sample_id`、`resin_batch`、`totals`、`targets`、`files`。`data_kind` 取报告所属桥模式 `mock` 或 `real`，不是固定写成 mock；当前桥仍拒绝启动 Real 模式，数据包组件的 real 分支只通过输入夹具验证。

`totals={rounds,overall_rate}`：rounds 是完成的脚本轮数，overall_rate 保留末轮既有未取整平均率。`targets` 包含报告完整名单，每项字段为：

| 字段 | 含义 |
| --- | --- |
| `target_id` | 原桥目标编号 |
| `area_before_mm2` | 有明确毫米几何来源的初始面积，否则 null |
| `z_focus_mm`, `clarity_score` | 该目标实际持有的单点焦点数据，未知为 null |
| `rounds` | 该目标实际参与的各轮；不补造未参与轮次 |
| `final_removal_rate` | 报告固化时该目标原始未取整率，单位百分比 |

每轮固定为 `{round,voltage_v,duration_s,shots,offset_mm:{x,y},area_after_mm2,removal_rate}`。数值来自该轮记录的 `settings` 和原始测量；缺少的设定/观测为 null。`removal_rate` 为百分比。当前 Mock 桥没有电压、喷射时长、次数和逐轮偏移设定，也没有各目标的 z 高度或焦点分数，不能伪造这些数值。相机预览的全图清晰度不能冒充每个目标焦点评分。检测名单中的旧脚本面积不是物理 mm²，所以 manifest 的对应 mm² 字段为 null；人工补标的全景几何面积保留数值，并且仍由 `data_kind=mock` 说明其合成来源。所有旧脚本面积、历史和判据完整留在 `report.json`，没有丢弃或换单位。

`files` 的每项严格为 `{path,sha256,bytes}`，path 为包内正斜杠相对路径，实际文件登记小写 SHA256 和字节数；包括 `report.json`、focus 索引、原 SVG 和 PNG，不包含 manifest 自身。缺失图像使用一个有名字的槽，例如：

```json
{"path":"images/T1_before.png","sha256":null,"bytes":null}
```

这表示该文件必须不存在，两个 null 不能理解成跳过验证任意现存文件。全景前后槽分别是 `images/panorama_before.png` 和 `images/panorama_after.png`，各目标槽是 `images/<target_id>_before.png` / `images/<target_id>_after.png`。没有从其他运行补图，没有用全景裁剪冒充逐目标采图。全无当轮可导出图像时生成失败，错误 `NO_RUN_IMAGES`，不会发布空包。

当前 Mock 的两张全景 PNG 由 Kiosk 已安装的 Chromium/Edge 对**当轮实际展示的同一份 SVG 字节**按原始 1200×800 尺寸导出；原 SVG 同时保留，便于核对。可用 `MCV_IMAGE_BROWSER` 指定同类浏览器可执行路径。来自文件/数据 URL 的 PNG 复制原字节；其他可解码相机图片用已有 OpenCV 依赖导出 PNG。没有新建相机帧或修改展示页面。

`focus/focus_index.json` 为数组。当前每目标只写 `{target_id,mode:"single",z_focus_mm:null,clarity_score:null}`，**没有真实焦点串，也不生成串图**。若适配器实际提供 `focus_frames`，逐帧导出真实来源并登记 `{file,z_mm,clarity}`，索引使用 `mode:"stack",frames:[...]`。该能力本次只用组件夹具测试，不冒称 Mock 已拍到焦点串。

实际一次 Mock 输出样例见 [sample-manifest-delta11.json](sample-manifest-delta11.json)。

## ZIP 字节约定

ZIP 不预存磁盘。桥在内存构建；包固化后记录 ZIP 哈希，清单/下载时核对内容没有改变。v1 为 `ZIP_STORED`，不压缩；固定条目时间 `1980-01-01 00:00:00`、`create_system=3`，文件权限 `0o100644<<16`，目录权限 `(0o40755<<16)|0x10`。包含 `images/`、`focus/` 和实际文件的父目录；全部条目按完整名称排序。不依赖源文件 mtime、目录枚举顺序或 zlib 版本。同一包两次构建字节完全一致。

此约定也让拉取端无需再次下载就能验证现有目标目录：校验 manifest/文件树后按同一规则重建 ZIP，要求 SHA256 和大小均与清单一致，因而 manifest 本身也被校验。SHA256 用于传输完整性，当前没有签名认证协议。

## HTTP 接口

沿用桥当前的 loopback、Host/Origin 校验。POST 仍须 `Content-Type: application/json` 和当前 `/api/state` 的 `csrf_token` 作为 `X-MCV-Token`，不在日志打印令牌。成功的 dataset 响应为下表原始 JSON，不套 Delta 10 五动作信封。错误沿用 `{protocol:"mcv-web-v1",error,message}`。

| 方法和路径 | 请求 | 200 响应 |
| --- | --- | --- |
| `POST /api/dataset/request-upload` | 严格 `{run_id}` | 总账该包完整记录。local 转 queued 并记 queued_at；queued/uploaded 幂等，时间不重写 |
| `GET /api/dataset/status?run_id=...` | 唯一非空 run_id 参数 | 总账该包完整记录，重进/刷新报告页据此恢复 |
| `GET /api/dataset/packages` | 无 body | 仅 queued 包的裸数组 `[{run_id,zip_bytes,zip_sha256}]` |
| `GET /api/dataset/package/<run_id>` | 无 body | `application/zip` 原始 ZIP；仅 queued 可下载 |
| `POST /api/dataset/ack` | 严格 `{run_id,zip_sha256,remote_path}` | 哈希及状态匹配才 uploaded，记 uploaded_at 和 remote_path。已 uploaded 的相同哈希幂等，不重写首次路径/时间 |

ACK 必须有拉取端实际落盘路径；施工单给出的 `{run_id,zip_sha256}` 是校验的核心字段，`remote_path` 是同单要求回传的落盘回执字段。桥只把它当回执字符串，不去访问远程文件系统。

| HTTP | error | 触发 |
| --- | --- | --- |
| 400 | `INVALID_FIELDS`, `INVALID_RUN_ID`, `INVALID_REMOTE_PATH` | 错字段、编号/参数/路径字符串无效 |
| 400 | `INVALID_JSON`, `BODY_SIZE` | 无效 JSON / 长度格式 |
| 403 | `HOST_DENIED`, `ORIGIN_DENIED`, `TOKEN_DENIED` | 原桥访问限制不满足 |
| 404 | `PACKAGE_NOT_FOUND`, `NOT_FOUND` | 包或端点不存在 |
| 409 | `PACKAGE_NOT_QUEUED` | local/uploaded 请求下载 |
| 409 | `ACK_MISMATCH` | 状态不允许确认或 ZIP SHA 不符，queued 保持不变 |
| 409 | `PACKAGE_CHANGED` | 固化包被外部改写，拒绝继续上传 |
| 413 / 415 | `BODY_SIZE` / `CONTENT_TYPE` | body 超过8192字节 / 非 JSON POST |
| 500 | `INDEX_INVALID`, `IMAGE_EXPORT_FAILED`, `NO_RUN_IMAGES`, `INTERNAL_ERROR` | 总账、图像导出或其他本机持久化异常 |

## 游戏本拉取

```powershell
python MicroCleaningVision\tools\dataset_pull.py --bridge http://127.0.0.1:8765 --dest D:\MCV-dataset --once
```

`--dest` 省略时读 `MCV_DATASET_DIR`；两者都无则非零退出。默认单次，`--once` 显式写出同一行为。只用 Python 标准库，可单独复制脚本到游戏本。桥本轮仍只监听 `127.0.0.1`；跨机使用须已有转发通路把该 loopback 地址映射到游戏本。此次没有开公网监听、创建转发或部署云端，跨机实测未执行。

逐包执行：取清单 → 下载并核对 ZIP SHA/大小 → 在新建 `.tmp-<run_id>/` 安全解包 → 精确核对 manifest、全部文件大小/哈希、缺失 null 槽、无多余文件 → 同盘原子改名 `<dest>/<run_id>/` → ACK。拒绝路径穿越、重复/大小写别名、链接、Windows 保留名和非法 run_id；不覆盖已有不同内容或他人临时目录。ACK 失败保留正式落盘，重跑可免下载确认。任一包失败继续其余，每包输出一行 JSON，存在失败最终非零退出。

报告页只有按钮和状态行：local 为“未上传”且可点，queued 为“等待上传”且禁用，uploaded 为“已上传到云”且禁用。页面挂载先读 status，queued 轮询；内存值不作为持久状态。原生滚动、移动/取消手势不会触发排队。

# 微觅 · 显微标注审核工作台

## 从照片到 YOLO 分割数据

在游戏本双击 [start-review.cmd](start-review.cmd)，在[本机工作台](http://127.0.0.1:8768/)打开「样本库」。[第 10 张示例](http://127.0.0.1:8768/?sample=10)定位到首批对照里的待审核图片。已经通过的样本可以在「已通过」中查看。

1. **取图**。新采集组发布到共享目录 `MCV-Captures\dataset_inbox`。工作台默认每分钟刷新，也可以点「刷新采集」。点「树脂」与「未处理」筛选，选中照片点「处理当前图」，或在库里点「批量处理」。批量每轮最多 128 张，只取筛选内未处理的树脂图。
2. **找候选**。新树脂图的处理弹窗默认本机 V2.1。此前 12 图在原有工作库内另有只读对比报告。未被编辑的首版机器草稿自动预览 V2.1，点「看已存版」可切回。人工修订优先显示，可自行点「载入 V2.1」。预览不会改历史，只有保存时才增加版本。
3. **看原图**。默认单图叠加。点下方「对照」切换为左右同步缩放和拖动，左边看原图，右边改标注。再点一次恢复单图。按住 M 临时看原图，松开恢复。点编号或局部图放大，再点复位。# 可隐藏编号。右上角切换深浅主题，首次默认深色，记住设备选择。
4. **改 SAM 轮廓**。先点编号，再点「修订」。用「补画」「擦除」调整原轮廓，拖动滑块改半径。每笔可用撤销按钮或 Ctrl+Z 回退。「替换选中」让下次正负点分割或闭合多边形替换当前对象，保留原编号与类别。未打开替换时，正负点或多边形添加独立对象。请同时核对已固化结构和未固化目标，尤其要补上漏标的结构。
5. **处理不确定区域**。蓝框只提示位置，不能直接通过。选中蓝框后，补画真实范围、替换成精细轮廓，或在确认误报后删除。拿不准的真实区域可标不可判，图会留在审核库。点「检查轮廓」查看不能直接转 YOLO 的实例。点提示编号可定位。「修整」预览保留最大主体和填孔，显示变化像素数。遇到两个真实目标，应分别标注。真实孔洞不要随意填满。
6. **保存**。姓名、备注与退回原因均选填。「审核通过」后再点确认才写入人工决定。未知材质和空图会在按钮上说明需要确认的事实。只有确定剩余像素确实都是基底时才选补齐。留空仍可通过，未标区域按不可判保存。已通过的图可「开始新修订」，新版本保存后前一版本留档。
7. **生成训练集**。在游戏本点顶部「训练集」查看符合条件的照片及排除原因。至少需要两组可分开的完整标注、训练侧有目标。亮度变化和旋转独立选用。点击「生成训练集」后复制新包的 `data.yaml` 路径，给 Ultralytics 实例分割训练使用。训练和验证图已分开，增强只放在训练目录。没有自动启动训练。

[标注与导出格式](DATA.md) · [验收与一键复验](../../../acceptance/workflow-1219/DELIVERY.md)

## 远程审核

游戏本保持唤醒并运行服务。手机或第二台电脑加入同一个 Tailscale 专网，在游戏本点「连接手机」，用对方浏览器访问弹窗里的地址，输入 5 分钟内有效的一次性码。会话有效期 8 小时，用完点断开。不要共享配对码或把端口转到公网。专网不可用时只在本机运行。远端只能下发预设数据任务和审核，图像处理在游戏本完成，没有终端命令或设备控制入口。

## 存储和故障处理

本机共享 `MCV-Captures` 已指向 `D:\Google drive\大创数据库`。服务启动时读取共享根的历史 camera-*.png 与 dataset_inbox 的已发布组，默认每 60 秒检查一次，也可点「刷新采集」。新组应有组登记及照片配套 JSON，按 uncured、cured_standard 区分角色。异常组先核对发布完整性，不能把缺少信息的历史图直接当成树脂。

输出在共享根下的 `cured_uncured_v1\`。只在一台游戏本上运行写服务。完整数据约定见 [DATA.md](DATA.md)。Drive 落盘后仍须等同步完成，索引缺失时先恢复同步或从正确历史版本恢复，勿新建空索引。C 盘历史原图只在迁移时通过 `--legacy` 指定，日常启动无需读取该目录。启动失败查 `%LOCALAPPDATA%\MicroCleaningVision\review-studio\launcher.log`。

## 运行条件与复验

- Windows 入口使用 py -3.12。当前复用 `D:\大创\3d\MicroCleaningVision\experiments\probe_annotation` 的 .venv 和 weights，可通过 MCV_SAM_ROOT 改到同结构的探针目录。Git 不携带环境、权重、原图或凭据。SAM 需要可用的 CUDA、torch、sam2 和 weights/sam2.1_hiera_tiny.pt。seed 核对还需要探针留存的 21 个原始实例。
- 本轮默认使用本机多尺度候选与 SAM 2.1 Hiera Tiny。暗色不代表材质。外部多模态接口默认关闭，须先确认图像外发和费用，再在受控环境设置 MCV_ALLOW_IMAGE_UPLOAD、MCV_LLM_URL、MCV_LLM_MODEL、MCV_LLM_API_KEY 并在本机启动时显式加 `--allow-llm`。工作台不会把密钥发给浏览器。
- 在本目录运行 `py -3.12 -B -X utf8 verify.py` 或双击 [verify-review.cmd](verify-review.cmd)。依次跑 Python 定向测试、四种宽度的合成交互、隔离采集组导出、真实 seed 复算、项目库只读审计。可设置 NODE_PATH 和 MCV_TEST_BROWSER。加 `--offline-tests-only` 只跳过项目库，仍需本地 seed。
- 用探针环境的 Python 执行 `review_audit.py --checklist`，会在项目库 reports 下生成一份新 CSV 和 summary.json，审核状态不变。表中按原图 SHA-256 和版本匹配，人工栏留空。先独立数目标，再一对一配对，重复候选算误报，漏掉的目标算漏报，不可判单列。
- 如需复测冷启动，在另一空目录启动隔离服务。不要对在线库重放。以下 PowerShell 在本目录运行，要求 MCV_SAM_ROOT 与历史源目录有效，第二条命令在另一个终端执行。

```powershell
$python = Join-Path $env:MCV_SAM_ROOT '.venv\Scripts\python.exe'
$archive = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ('review-' + [guid]::NewGuid()))
& $python -B -X utf8 server.py --port 8781 --watch 0 --archive $archive.FullName --legacy (Join-Path $HOME 'mcv-validate86\in\原图')
```

```powershell
py -3.12 -B -X utf8 benchmark.py --port 8781
```

等隔离服务就绪后只重放一次。若前 12 张已处理，脚本会拒绝覆盖。保留每张的 job_seconds、seconds、load、masks 和 boxes，并记录实际首批顺序。复核口径见 [验收记录](../../../acceptance/review-1216/DELIVERY.md)。

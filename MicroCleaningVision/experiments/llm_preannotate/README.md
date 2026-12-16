# 微觅 · 显微标注审核工作台

## 先看一张

在游戏本双击 [start-review.cmd](start-review.cmd)，或直接访问 [本机工作台](http://127.0.0.1:8768/)。启动器复用已有服务。打开左上角「样本库」，筛选「树脂」与「待审核」，点照片进入审核。点候选 01 的局部图放大，再点一次复位。按住 M 临时看原图，松开恢复叠加。手机可直接切换「原图 / 叠加」。第一张的候选贴近沟槽边缘，优先检查阴影误报，再看整幅图有没有漏标。

1. 打开「修订」，用正点选中目标、负点排除邻近结构，或用多边形补画。可改类别或删除实例。未覆盖像素保持不可判。仅有框时先补精细轮廓。
2. 「保存草稿」保留修改。「退回」需原因。「审核通过」需人工署名及确认，未知材质须另核实，空白图需确认无目标。若提示版本冲突，先重新读取他人提交的版本。
3. 通过后在样本库中按「已通过」筛选中复查。原图和草稿已在 Drive 项目库，人工通过会新增独立版本并切换有效索引。旧版本保留。训练、测试真值权限均关闭。
4. 想测单张时选树脂的「未处理」图片，点「处理当前图」。批量只取筛选范围内未处理的树脂，每轮最多 128 张。前端单图时间截至推理完成，队列计时含保存，均不含云端同步。不要用批量重跑代替独立的计时对照。

## 看图时的常用入口

- 右上角月亮或太阳切换浅色与深色，浏览器记住选择。首次打开默认浅色。图中颜色固定对应标注类别，切换主题不改变原图或掩码。
- 样本标题旁的信息图标打开文件名、来源、版本和处理记录，可按权限重新处理。样本库提供搜索、筛选、刷新采集和批量处理。只试筛选后按 Esc 或点关闭，会回到原先审核范围，选中缩略图才应用筛选。
- 画布右下角的对角箭头切换专注看图。左右方向键换图，Ctrl + Z 撤销。作画期间先完成或取消当前步骤再切模式。核对后仍须人工确认才会通过。
- 手机点击顶部设备图标配对。手机修订页的候选纵向排列，区域内可滚动查看更多。小屏支持双指放大和拖动。

## 远程审核

游戏本保持唤醒并运行服务。手机或第二台电脑加入同一个 Tailscale 专网，在游戏本点「连接手机」，用对方浏览器访问弹窗里的地址，输入 5 分钟内有效的一次性码。会话有效期 8 小时，用完点断开。不要共享配对码或把端口转到公网。专网不可用时只在本机运行。远端只能下发预设数据任务和审核，图像处理在游戏本完成，没有终端命令或设备控制入口。

## 存储和故障处理

本机共享 `MCV-Captures` 已指向 `D:\Google drive\大创数据库`。服务启动时读取共享根的历史 camera-*.png 与 dataset_inbox 的已发布组，默认每 60 秒检查一次，也可点「刷新采集」。新组应有组登记及照片配套 JSON，按 uncured、cured_standard 区分角色。异常组先核对发布完整性，不能把缺少信息的历史图直接当成树脂。

输出在共享根下的 `cured_uncured_v1\`。只在一台游戏本上运行写服务。完整数据约定见 [DATA.md](DATA.md)。Drive 落盘后仍须等同步完成，索引缺失时先恢复同步或从正确历史版本恢复，勿新建空索引。C 盘历史原图只在迁移时通过 `--legacy` 指定，日常启动无需读取该目录。启动失败查 `%LOCALAPPDATA%\MicroCleaningVision\review-studio\launcher.log`。

## 运行条件与复验

- Windows 入口使用 py -3.12。当前复用 `D:\大创\3d\MicroCleaningVision\experiments\probe_annotation` 的 .venv 和 weights，可通过 MCV_SAM_ROOT 改到同结构的探针目录。Git 不携带环境、权重、原图或凭据。SAM 需要可用的 CUDA、torch、sam2 和 weights/sam2.1_hiera_tiny.pt。seed 核对还需要探针留存的 21 个原始实例。
- 本轮使用本地暗区候选与 SAM 2.1 Hiera Tiny。暗色不代表材质。外部多模态接口默认关闭，须先确认图像外发和费用，再在受控环境设置 MCV_ALLOW_IMAGE_UPLOAD、MCV_LLM_URL、MCV_LLM_MODEL、MCV_LLM_API_KEY 并在本机启动时显式加 `--allow-llm`。工作台不会把密钥发给浏览器。
- 在本目录运行 `py -3.12 -B -X utf8 verify.py` 或双击 [verify-review.cmd](verify-review.cmd)。依次跑 Python 定向测试、Node + Playwright + Chrome 四个宽度的合成交互、真实 seed 复算、项目库只读审计。可设置 NODE_PATH 和 MCV_TEST_BROWSER。加 `--offline-tests-only` 只跳过项目库，仍需本地 seed。
- 用探针环境的 Python 执行 `review_audit.py --checklist`，会在项目库 reports 下生成一份新 CSV 和 summary.json，审核状态不变。表中按原图 SHA-256 和版本匹配，人工栏留空。先独立数目标，再一对一配对，重复候选算误报，漏掉的目标算漏报，不可判单列。
- 如需复测冷启动，在另一空目录启动隔离服务。不要对在线库重放。以下 PowerShell 在本目录运行，要求 MCV_SAM_ROOT 与历史源目录有效，第二条命令在另一个终端执行。

```powershell
$python = Join-Path $env:MCV_SAM_ROOT '.venv\Scripts\python.exe'
$archive = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ('review-' + [guid]::NewGuid()))
& $python -B -X utf8 server.py --port 8779 --watch 0 --archive $archive.FullName --legacy (Join-Path $HOME 'mcv-validate86\in\原图')
```

```powershell
py -3.12 -B -X utf8 benchmark.py --port 8779
```

等隔离服务就绪后只重放一次。若前 12 张已处理，脚本会拒绝覆盖。保留每张的 job_seconds、seconds、load、masks 和 boxes，并记录实际首批顺序。复核口径见 [验收记录](../../../acceptance/review-1216/DELIVERY.md)。

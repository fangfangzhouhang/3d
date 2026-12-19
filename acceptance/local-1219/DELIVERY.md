# 12 张树脂显微图的本地预标注对比

2026-12-19 · exp/llm-preannotate · 基线 739f6612371afca09b316fa0c44db36e17b489a3 · 开工 3b57771。只在实验分支上工作。现场对焦版 5952fa7 已部署的事实来自 ark，此实验未操作实物。

## 先看哪里

在 Google Drive 本机同步目录 `D:\Google drive\大创数据库\cured_uncured_v1\reports\local-comparison-20261219-154532-141113\` 打开 **index.html**。内含原图，请当作实拍数据保管，不随代码传播。离线可看。点“全版总览”，每行从左到右为原图和四版结果。点任意结果可切入双图比较，滚轮缩放、拖动平移、按住 M 查看原图。橙红为候选轮廓，蓝框仅提示位置。overview.png 可作总览，detail_07_10.png 同尺度裁剪横沟，01 到 12 各有一张 strip.png。measurements.csv 保留原名与逐图数据。

- 第 07 至 10 张可见近似视野。V1 和 V1.1 均漏掉横沟下的大部分灰斑。V2 找到主体，V2.1 延伸到左下缘。四张选择无框的点提示，说明固定小框可能截断轮廓。四张相邻画面不能算四个独立工件。
- 第 03 至 06 张右上角的暗区易和边缘结构混淆。V2 涂色较大。V2.1 留下蓝框，第 05 张很适合观察这种取舍。第 11 至 12 张仍可能沿筋条误圈，全部需要人工检查。
- 没有人审真值，没有设计结构参考。这次只确认是否提出候选、提到哪里。候选更多会增加复核负担，未测得准确率或省时幅度。观察窗是看过样本后选定的描述工具，未输入算法。这批参加过调试，不用作独立测试集。

## 证据

|核对项目|结果|复查材料|
|---|---|---|
|素材与版本|117 张中取按文件名排序的前 12 张历史树脂图，每张 640×480。沿修订链定位 V1，首图保留人工草稿 r2。全部 214 个源文件在开工、运行前后和最终校验一致|Drive 的 source-before.json、source-after.json、各版 experiment.json，仓内 independent.json|
|同图覆盖|每张取二值掩码并集，跨图相加。大块按八连通、至少 1000 像素统计。轮廓数和连通块数定义不同，蓝框不计面积|[脱敏逐图统计](measurements.csv)、[独立复核](independent.json)|
|真实运算|本地 SAM 2.1 Hiera Tiny，旧版读取历史，另三版实际运行。结果生成 86.838 秒，含读写和计算，未含最终排版、人工与同步。未调用外部大模型|Drive 的 code.json、results.json 及 48 包。权重 SHA-256 为 7402e0d864fa82708a20fbd15bc84245c2f26dff0eb43a4b5b93452deb34be69|
|独立复验|从实例掩码独立重建 48 幅叠加，核对 60 幅内嵌图、48 行数据、637 个文件。清单自身 SHA-256 为 41941FBBB2CAE2DAAB7310D1EFC9AE6E92144309176C1E97894E479C1212EA08|[独立脚本](verify_comparison.py) 与 Drive 内 SHA256SUMS.txt。独立合成验收 14 项通过，含漏画轮廓、填满提示框、对角连通及拒绝候选冒充真值|
|功能|46 项 Python 通过。工作台合成浏览器 1440、1024、390、320 宽通过，seed 仍为草稿，117 份文件核对成功。真实对比页检查 12 行、60 图、07 号双图与同步放大 150%|实验目录 verify.py、tests、web/studio.contract.cjs。浏览器操作由执行者检查，独立脚本不评价界面|
|交付边界|未复验新采集组、独立手机、云同步或设备，未训练、未写 verified。Muse 独立复跑、ark 判定保留|[进度](../../context/STATUS.md)、[决策](../../context/DECISIONS.md)|

|版本|掩码|仅框|并集像素总和|千像素及以上连通块|07、08、09、10 窗内像素|
|---|---:|---:|---:|---:|---|
|V1 原机器草稿|41|0|6854|0|0 / 0 / 0 / 0|
|V1.1 解除前四名限制|88|0|13506|0|0 / 0 / 0 / 0|
|V2 多尺度|123|0|83338|16|1793 / 1732 / 1904 / 1874|
|V2.1 多提示|113|8|50922|15|2364 / 2748 / 2582 / 2449|

观察窗采用原图左上为原点，横坐标 [190,310)，纵坐标 [300,350)，每张 6000 像素。窗仅覆盖灰斑的一部分，不能把上表除以 6000 当作召回率。工作台当前统计只将 39 个掩码计入机器版本，因为第一张当前为人工草稿。首版对照使用历史 41 个，未回退任何修订。

## 怎么工作

- 实验目录为 `MicroCleaningVision/experiments/llm_preannotate`。frozen_review.py 校验原图、首版记录、实例。compare_local.py 不调用审核保存，只向 reports 新目录写入，检测到并行写库即拒绝声明完成。每包标记 draft、human_verified=false、train_allowed=false、test_ground_truth_allowed=false、gold_reference=null。
- pipeline.py 保留小暗点。V1.1 去掉前四项截断，超出现有 512 实例存储上限时明确失败。regional.py 增加多尺度亮度差、纹理与可用色差信息，检查区域内部和外缘，抑制细直线。V2 采用点加框。V2.1 在大块候选上比较原框、扩框、无框、多个正点以及可用时的反例点，检查提示内外、面积和分割稳定性，去除高度重复的轮廓。边界上仅一种提示通过时只留框。真实结构参考留空。
- gallery.py、gallery.html、render_comparison.py 仅生成只读报告，不回写工作台。先前试跑目录后缀 153757-532608 和 154045-595410 为调试记录，不与交付批混用。首轮边缘暗区误圈风险较大，第二轮第 05 张仍有孤立高分结果，故增加贴边候选的复核条件。
- server.py、web/studio.js 增加手动选择本机 V2 或 V2.1，仅限未标注的树脂图，默认本机 V1.1。旧进程没有重启，待下次启动后可选。未使用这些按钮改写旧图。测试另见 test_uncapped、test_regional、test_frozen_review、test_server 和浏览器合约。
- 下一步用不同工件的留出组，让熟悉打印件的人先盲看原图、标出能确定的未固化区与结构，模糊处标不确定。再展示随机顺序草稿，逐处记录命中、漏标、误圈结构、需修边界和每张人工用时。争议由 ark 复核。金标准结构将来可独立做同视野配准对照，本次没有模板替代品。

## 复验和复跑

在本提交仓库根目录使用 PowerShell，Windows、现有探针 Python 3.12 环境、CUDA、已核验权重、微软雅黑字体和相同 Drive 输入。Git 校验针对本交付提交。源库如有新修订，独立校验会报告与原始快照不同，切勿回滚新修订。

```powershell
$python = 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe'
$report = 'D:\Google drive\大创数据库\cured_uncured_v1\reports\local-comparison-20261219-154532-141113'
& $python -B -X utf8 acceptance/local-1219/verify_manifest.py
& $python -B -X utf8 acceptance/local-1219/test_audit.py
& $python -B -X utf8 acceptance/local-1219/verify_comparison.py $report
& $python -B -X utf8 MicroCleaningVision/experiments/llm_preannotate/verify.py
```

另起一次四版实跑并自动生成新对比页，只需以下一条命令。V1 读取历史，其余版本重新推理。输出带新时间戳，耗时、元数据和浮点边界可能变化，复核时将上面的 $report 换成新目录。

```powershell
& 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -B -X utf8 MicroCleaningVision/experiments/llm_preannotate/compare_local.py
```

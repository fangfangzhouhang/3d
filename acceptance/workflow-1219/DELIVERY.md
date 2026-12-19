# 从工作台导出 YOLO 分割数据 · 2026-12-19

分支 `exp/llm-preannotate`，起点 `36bff0024b7c0e4c50401380254dd11300e87371`，开工提交 `1ac8205`。完工提交包含本记录、交付清单和代码。未合入 main。原图、标注和训练包均留在 Google Drive，仓库仅存代码和去标识化的结果。未调用外部模型、未接入设备控制，不使用金标准参考。

## 上手和交付位置

[工作台第 10 张](http://127.0.0.1:8768/?sample=10) · [启动与操作](../../MicroCleaningVision/experiments/llm_preannotate/README.md) · [审核与训练数据约定](../../MicroCleaningVision/experiments/llm_preannotate/DATA.md)

1. 新组放到共享根下的 `MCV-Captures\dataset_inbox`，待组登记、照片及配套记录全部发布后刷新采集。对树脂图选择本机 V2.1 处理。首批 12 图沿用[已冻结的对照结果](../local-1219/DELIVERY.md)，预览不覆盖修订。
2. 进入「修订」，点编号补画、擦除、撤销，或用正负点和「替换选中」重新分割。蓝框仅提示位置。选择「检查轮廓」定位孔洞或碎片。「修整」会保留最大主体并填孔，先看改了多少像素，再决定是否采用。两个真实目标应分开描，确实有孔时不要强行填平。
3. 确认固化结构和未固化目标均已标齐。审核人、备注、退回说明可留空。只有确定其余全是基底时才勾选补齐。留有不可判区域可以存档，整张图会跳过导出。草稿和历史通过记录不参与本次训练。
4. 在本机「训练集」预检、查看跳过原因和实例编号。至少需要两组能分开的合格样本，训练侧要有目标。选择亮度或旋转后生成新包。用 `D:\Google drive\大创数据库\cured_uncured_v1\exports\yolo-seg-时间-随机号\data.yaml` 的绝对路径作为 Ultralytics 分割任务的 data 参数。包内含图片、同名多边形标签、来源和校验清单。不会覆盖上一次的包。

## 实测结果和证据

| 范围 | 实际操作 | 结果及边界 |
|---|---|---|
| 定向回归 | [verify.py](../../MicroCleaningVision/experiments/llm_preannotate/verify.py) | 78 项 Python 测试通过。合成浏览器测试覆盖 1440、1024、390、320 四个宽度。真实 seed v0 复算和项目库 117 张只读审计通过。窄屏使用模拟视口。 |
| 真实 12 图 | [check_previews.py](../../MicroCleaningVision/experiments/llm_preannotate/check_previews.py) 和 [preview.json](preview.json) | V2.1 原有 113 个掩码和 8 个框。工作台另将 10 个低分候选降为提示，保留 103 个轮廓、18 个蓝框。76 个轮廓可直接表示，27 个需检查。27 次内存修整预览均可转多边形，未保存，未判断是否符合实物。 |
| 实际界面 | 本机 8768，第 10 张 | 深色单图、左右对照、定位、检查轮廓和取消修整均实点。01 号预览显示填孔 14 像素，02、05 号提示碎片。训练集预检为 0。没有代审。 |
| 实际数据完整性 | 开工前后比对 catalog.json、raw 和 history 的相对路径及 SHA-256 | 214 个文件均一致。库中 117 张，105 张未处理、12 张草稿、人工通过 0 张。此次没有生成真实训练包。 |
| 隔离采集组与导出 | [verify_workflow.py](../../MicroCleaningVision/experiments/llm_preannotate/verify_workflow.py) 与 [loader.json](loader.json) | 临时中文目录模拟 4 组共 8 张，实际调用 HTTP 导入两次，第一次新增 8 张，第二次去重。对其中一张运行本机 CUDA SAM 2.1 Tiny，得到 2 个掩码并预览笔刷。仅在合成数据上用脚本模拟人工提交，标签来自预设几何图形。训练原图 6 张、增强 30 张、验证 2 张，78 项文件哈希匹配。 |
| 独立读取训练包 | [verify_loader.py](verify_loader.py) 实际调用 Ultralytics 8.4.249 的 check_det_dataset 和 YOLODataset | segment 任务加载训练 36 张共 72 个掩码、验证 2 张共 4 个掩码，无跳图。额外的重复标签反例被校验拒绝。未加载训练权重或启动训练。 |

## 复验

在仓库根执行。工作台复验需要本机探针环境、Node 和浏览器、seed 文件及本地库。独立加载复验需要 Python 环境能导入 Ultralytics 8.4.249、Pillow、NumPy 和兼容的 PyTorch。加 `--sam` 还需要本地 SAM 代码、权重和 CUDA。不加该参数可单独检验模拟审核和导出加载。此次独立加载使用临时依赖目录，没有修改原探针环境。

```powershell
$studio = 'MicroCleaningVision/experiments/llm_preannotate'
python -B -X utf8 "$studio/verify.py"
python -B -X utf8 "$studio/check_previews.py"
python -B -X utf8 acceptance/workflow-1219/verify_release.py --sam
python -B -X utf8 acceptance/workflow-1219/verify_manifest.py
```

[verify_release.py](verify_release.py) 在新临时目录生成隔离数据并读取，结束后清理。要单独保留一份模拟包，可运行 `python -B -X utf8 "$studio/verify_workflow.py" --sam --keep-fixture`。不要把模拟包移入真实数据集。[交付清单](SHA256SUMS.txt) 核对从起点到完工提交的 Git 文件内容，排除清单自身。在本交付提交上运行校验，避免后续提交被计入。

## 下一次真实验收

- 本机每 60 秒扫描一次采集目录。尚未观察到现场新发布的完整组。下一次用至少两组不同工件核对组号、照片数、角色和重复刷新，确认云端另机可读。此次没有验证实体手机或云端同步。
- 先让熟悉实物的人在原图独立圈出固化结构和未固化目标，再比对草稿。每个真实目标只能配对一次，类别正确且轮廓被认可才计命中。重复候选与错圈单列为误报，未覆盖的目标计漏报，边界需修改和无法判断另记。记录每张审核用时。0.60 是 SAM 轮廓评分的保守试用线，不能换算成材料概率或准确率。
- 导出前检查同一工件没有跨训练和验证组。历史散图按来源和时间推断连拍，不能保证同工件的多组照片一定在同侧。固定一份包比较模型。检查每组原图和旋转图上的轮廓是否同向，验证集仅用原图。真实识别精度、工时变化和训练泛化均待测。

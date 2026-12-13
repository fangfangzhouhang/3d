# 触摸屏体验复核 · 2026-12-13

本目录保存本轮界面复核的工具、首测反例、最新已验候选截图与摘要。先看 [离线看图页](index.html)：当前主画面突出 V5 的边缘目标、触控和微调回位结果，早期版本只放在后部存档，不把旧版回归数字套到新版上。V5 只有前端改动，没有重复第二版已完成的整套软件回归；定向浏览器全链通过，800 屏右上角缩放键仍有一处布局修订待复验，独立验收结果暂不写入。

## 首测现场

首测基于 `5bcc9ced2bef430e72e96c87c440cc0d969dc691`，模式为 Mock。应用在 1280×800 的浏览器窗口中运行。原始首测摘要报告浏览器流程通过，但另有可复现的交互和版面问题，需在后续修订中复验。图片见 [首测看图页](initial/index.html)。

- 第 4 步截图里，“完成本轮微调”提示和目标区域仍占据明显注意力，调完后的下一步不够突出。
- 第 5 步记录页右侧有大块空区，多个区域重复说明同一状态，操作重点分散。
- 标定教程显示静态三图，没有供用户选择并长期记住的“不再提示”选项。
- 短屏触摸复核在长按后打开维护 PIN 时，确认按钮发生重绘并脱离页面，自动化点击超时。失败现场截图显示页面回到报告视图。
- 相机断流拍照保护的首轮自动化检查有两项失败。修订后对应 photo 检查通过 2 项；camera 检查通过 41 项和 7 个子检查。两者都使用 Mock / 假 SDK，不能证明真实相机故障时的行为。

首轮浏览器摘要为通过，与后面独立发现的交互问题同时保留。自动化结果不是人工操作验收，也不证明真机可用。缺泵时六步必须走到报告并落盘；已有真实相机或运动能力不得被静默替换成模拟。

## 重跑工具

`runner/` 保存当前最新版五个便携文件：`run.py`、`prepare.py`、`offline.py`、`compare.py`、`README.md`。已逐一核对，它们与 `mcv-ux-qa/portable` 最新版 SHA-256 一致。工具会把待测文件复制到每次新建的临时副本，再运行指定检查；它会在工具目录下新建结果目录。因此执行前应把 `runner/` 整个复制到 Git 仓库以外的目录，并给 `--repo` 指向本分支检出。工具不会安装依赖。不要用真实设备配置、相机或串口。

示例命令只运行一个检查，完成后再运行下一条。路径按本机环境填写，浏览器和 Playwright 可显式用环境变量指定。

```powershell
$Runner = 'D:\qa\runner'
$Repo = 'D:\review\mcv-kiosk-1213'
$env:MCV_PLAYWRIGHT_PATH = 'D:\qa\node_modules\playwright'
$env:MCV_QA_BROWSER = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
python -X utf8 -I -B "$Runner\run.py" check --repo $Repo
python -X utf8 -I -B "$Runner\run.py" browser --repo $Repo
python -X utf8 -I -B "$Runner\run.py" photo --repo $Repo
python -X utf8 -I -B "$Runner\run.py" camera --repo $Repo
```

## 当前候选定向复验

V5 已验候选摘要为 `f173f416fcdaea2dc29bc912f92294edc8d24fe712215830a28158500261cb59`。针对边缘目标显示、触控微调、点动入口、回位和报告保存，复验命令为：

```powershell
python -X utf8 -I -B "$Runner\run.py" browser --repo $Repo --script webui/qa/ux-visit.mjs
```

V5 相较上一候选仅改前端；第二版已跑过的完整软件回归没有在 V5 重复整套执行。本候选浏览器摘要见 `final/results/final-candidate-summary.json`。定向检查不替代独立审核；当前仍有一处 800 屏缩放键布局复验，独立验收材料待收。

照片、摘要或报告中的路径、PIN、运行编号等本机信息不应直接外发。`SHA256SUMS.txt` 记录本目录交付文件的散列，不包含清单本身。

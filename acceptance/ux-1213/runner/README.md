# 触摸屏离线复验工具

将本目录完整复制到 Git 仓库外，打开 PowerShell，进入复制后的目录。以下示例中的仓库路径请改成独立候选检出的位置。不要在设备部署目录运行。

## 准备环境

需要 Git、Python 3.12、pytest 9、pyserial、NumPy、OpenCV、Pillow、matplotlib、Node、Playwright JS 和本机安装的 Chromium 兼容浏览器。工具不会安装依赖。环境变量只在当前 PowerShell 会话中使用。

~~~powershell
$Repo = 'D:\review\candidate'
$env:MCV_PLAYWRIGHT_PATH = 'D:\review\node_modules\playwright'
$env:MCV_QA_BROWSER = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
python -X utf8 -I -B .\run.py check --repo $Repo
~~~

预检会核对已有的 974 项基线身份清单、串口拦截、软件依赖和六步脚本语法。它不会运行网页测试。预检失败时先看输出目录中的 `summary.json`。

### 当前候选定向浏览器复验

V5 已验候选摘要 `f173f416fcdaea2dc29bc912f92294edc8d24fe712215830a28158500261cb59` 的定向命令：

~~~powershell
python -X utf8 -I -B .\run.py browser --repo $Repo --script webui/qa/ux-visit.mjs
~~~

这项针对 V5 前端调整复验边缘目标、触控微调、点动回位及报告路径。第二版已有完整软件回归；V5 仅改前端，没有重复跑完整套。800 屏缩放键布局复验仍在收尾；此命令不能替代独立审核或真机验收。

## 复查候选

一次只执行一个命令，检查结束再开始下一项。下述命令依次用于断流存证两例、相机与采集相关检查、六步浏览器操作、历史 Web 用例和原七阶段回归。最后一项涵盖前三类中的重叠范围，不能将各次数字相加。

~~~powershell
python -X utf8 -I -B .\run.py photo --repo $Repo
python -X utf8 -I -B .\run.py camera --repo $Repo
python -X utf8 -I -B .\run.py browser --repo $Repo
python -X utf8 -I -B .\run.py web --repo $Repo
python -X utf8 -I -B .\run.py full --repo $Repo
~~~

若需单独运行另一个已检查过设备隔离的浏览器用例，在 `browser` 命令末尾加 `--script webui/qa/文件名.mjs`。浏览器用例必须仅使用自己的回环 Mock 或协议替身。不要传入设备程序。

运行器会复制当前检出的跟踪文件，以及前端、桥、测试和算法目录中尚未跟踪的代码与常见静态资源。它跳过 Git 子模块和忽略文件。新增文件若未被复制，要先核对来源清单再复验。每次复验都在新建的临时副本中运行，使用仓库原有验收器的设备隔离、串口拦截和检查函数。原检出不必提交。源文件在复制期间发生变化时本次复验终止。

Windows 上部分 OpenCV 版本直接向带中文的路径写图时会返回失败。保留失败证据后，可在原命令末尾加 `--ascii-scratch` 复验。该选项仅将临时副本和测试工作目录放入不含中文的系统临时目录，输出证据仍留在原处。请分别报告两次结果。使用此选项通过不能证明中文路径有效，实际触摸屏流程仍须在原路径验证。

## 冻结和分项复验

需跨几轮对照同一份代码时，先执行 `freeze`。把命令输出的完整目录赋给下方的 `$Frozen`。冻结副本含项目跟踪资料，限本地复验使用，不能交给盲审者。每次从该目录复验都会重新核对逐项摘要。若测试代码和产品同时变化，请重新冻结并另列比较。

~~~powershell
python -X utf8 -I -B .\run.py freeze --repo $Repo
$Frozen = 'D:\review\freeze-示例'
python -X utf8 -I -B .\run.py browser --repo $Frozen
python -X utf8 -I -B .\run.py bridge --repo $Frozen
python -X utf8 -I -B .\run.py web --repo $Frozen
python -X utf8 -I -B .\run.py python --repo $Frozen --ascii-scratch
python -X utf8 -I -B .\run.py http --repo $Frozen
python -X utf8 -I -B .\run.py synthetic --repo $Frozen
python -X utf8 -I -B .\run.py limits --repo $Frozen
~~~

`python` 跑完整 Python 测试并检查原 974 项身份，`http` 测数据集接口，`synthetic` 跑四模块合成专项，`limits` 单独复验单轴限位显示。已有失败 XML 时可按原测试名逐个复验，输出目录与主轮分开。

~~~powershell
python -X utf8 -I -B .\run.py replay --repo $Frozen --ascii-scratch --failed-from 'D:\review\result\python.xml'
python -X utf8 -I -B .\compare.py 'D:\review\result' --repo $Repo
~~~

`compare.py` 会在本轮结果目录新增 `audit-counts.json`，独立列出测试身份、失败项和截图摘要核对情况。可加 `--revision` 指向隔离审核输入外层的 `version.json`，核对审核者看到的产品代码。如果对照中使用了另一轮材料，请明确标出来源。

每次命令都打印一个独立证据目录。

- `summary.json` 保存结果、版本和首个失败阶段。`base_commit` 仅代表出发点。以 `source-sha256.json` 的逐文件摘要核对实际被测内容，另看 `source-status.txt` 了解未提交项。
- `*.log` 和 `*.xml` 保留原始输出。使用 `full` 时还要核对具体测试身份和实际数量。仅达到脚本下限不足以确认覆盖没有下降。
- `screens/` 保存浏览器用例主动输出的截图。若有，会另存 `failure.png`。在支持标准六步目录的用例中，`records/` 截取生成的 HTML、JSON、原清单和复检数据库供核对。这里只保留部分文件，未随附清单中全部原图，不能把它当成完整运行包。
- 日志、XML 和生成的报告可能包含本机路径或临时会话信息。原件留在本地，向外提供前先做脱敏检查。离线测试不能证明真实设备接入、位置精度、喷射或显影效果。

## 生成隔离审核输入

~~~powershell
python -X utf8 -I -B .\prepare.py --repo $Repo
~~~

工具输出一个新建的 `view-…/input/` 目录，内含应用代码、必要静态资源、离线入口和一组明确标为合成的测微尺图。现场数据、原配置、仓库历史、测试代码、验收报告和施工记录不进入输入目录。只把 `input/` 给独立审核者，外层的 `version.json` 由交付方保留，用来核对应用文件、入口和样本的 SHA-256。

进入 `input/`，使用以下任一启动方式。默认空批次，第二种改为预置双轴合成量测输入。

~~~powershell
python -X utf8 -I -B .\offline.py
python -X utf8 -I -B .\offline.py --sample
~~~

服务仅绑定本机回环地址。命令窗口会显示临时网址、数据目录和本次生成的维护测试码。不要在报告中记录测试码。退出时按 Ctrl+C。要复查重启行为，可用 `--port` 指定同一个空闲端口，并用 `--data` 指向上次生成的独立数据目录。保留浏览器个人资料和网址来源一致，以便检查本机偏好。每次重启重新生成维护测试码。

离线入口禁止真实串口和相机，使用缩小的合成视场图，加 `--full-size` 可使用原始尺寸。页面点击与确认仍由审查者完成。禁止指向真实配置、上位机桥或现场数据目录。

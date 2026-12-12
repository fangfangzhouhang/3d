# 六步集成离线复跑

从已拉回的干净 Git 仓库根目录执行。只用合成图、Mock、协议替身和临时回环 HTTP 服务。无设备发现，无串口、相机或泵接入。开始前关闭其他占用相同设备锁的 Mock 验收进程。结果不能用于批准实机接入。

## 环境与命令

以下版本用于复核历史节点。Python 3.12.14、pytest 9.2.0、pyserial 3.5、numpy 2.3.5、opencv-python-headless 4.14.0.94、Pillow 13.0.0、matplotlib 3.10.8、Git、Node 24.22.3、Playwright JS 1.62.1 和配套 Chromium Headless Shell 151。另建离线测试环境，勿混装 headless 与桌面版 OpenCV。历史科学报告依赖文件将 Pillow 限定在 13 以下，本次验收环境与其不同。脚本不安装依赖、不下载浏览器。

在依赖已配置的环境中运行一条命令。若 Playwright 不在当前目录的 Node 搜索路径，设置 MCV_PLAYWRIGHT_PATH 指向含 index.mjs 的 playwright 包目录。默认使用其 Chromium 可执行文件，建议显式设置 MCV_QA_BROWSER 指向配套的 chrome-headless-shell。两种浏览器用途使用同一文件。

    python acceptance/verify-six-step.py

Linux 示例，已经激活独立 Python 环境并配置 Playwright。将浏览器路径换成实际文件。

    export MCV_QA_BROWSER=/opt/playwright/chrome-headless-shell
    python acceptance/verify-six-step.py --output-parent /var/tmp

Windows PowerShell 示例，示意 3.12 解释器和已安装的浏览器。多版本共存时选择与 Playwright 配套的版本。若使用虚拟环境，将 py -3.12 换为对应环境的 python.exe。未做 Windows 实跑。

    $env:MCV_QA_BROWSER = (Get-ChildItem "$env:LOCALAPPDATA\ms-playwright" -Recurse -Filter chrome-headless-shell.exe | Select-Object -First 1).FullName
    py -3.12 acceptance\verify-six-step.py --output-parent $env:TEMP

加 --check 只核对依赖、串口替身、浏览器文件、基线身份清单、Git 检出快照和六步脚本语法，不启动浏览器、HTTP 或测试。可用 --repo 指向另一份干净检出。完整运行的临时目录需有写权限、足够存储且各上级目录均不含 .git，归档测试会拒绝位于仓内的输出。预检和完整验收均不接受已修改的跟踪文件。脚本忽略未跟踪文件及无关 gitlink，不拉子模块。

## 读取结果

- 终端第一行给出独立结果目录。summary.json 记录模式、依赖、被测提交、各阶段退出码和日志散列。完整通过需要 mode 为 mock、status 为 passed、命令退出码为 0。check 模式通过仅表示预检通过。
- 每轮新建目录，不覆盖历史。阶段失败保留 first_failure 和原始日志，继续其余独立检查，最终返回非零。子进程单阶段超时为 30 分钟。Python 提供 JUnit XML，六步截图保存在 screens，散列见 screens_sha256。若六步脚本另存失败截图，保留为 failure.png。日志或 XML 可能包含本地路径和临时会话信息，外发前请脱敏。
- 运行使用独立的已跟踪文件副本，四张历史 report-upload 截图仅在副本更新。临时工作区退出时清理。子进程禁止 pyserial 真实打开，枚举替身返回空列表。现有真实路由测试仍用自己的协议替身。
- 依次核验全量 Python、数据集 HTTP、四模块合成专项、拼接 4 组共 40 例和全尺寸样本、串行 Web 49 项及 webui/qa/six-step.mjs。专项日志含 XY 误差、复检 120 团、对焦 72 主例及 520 压力例。低置信拒绝单独统计，不能把 520 视为全部成功对焦。
- 基线用 b748f3d 的全量 JUnit 中每个 testcase 的 classname 与 name 以双冒号连接后排序，保存为 UTF-8，每项一行。校验时统一成 LF，核对散列、唯一性和 974 个身份，缺一即失败。pytest 9 的 tests 包含子测试，减去 testcase 节点数得到子测试数。基线 1370 = 974 + 396。第四次集成已达 1121 + 412，完整脚本以此为最低数量，同时核对基线身份及零跳过、失败、错误。HTTP 至少 4 + 7，历史 Web 恰好 49 项全部通过。
- 本次核查的系统 Python 3.13.5 缺 pytest、cv2、serial。3.12.14 独立环境可用，不能据此推断 3.13 本身不兼容。预检要求 pytest 9 或更高版本，计数不符合时终止验收，保留原结果。

历史节点、异常和原始日志指纹见 regression-checkpoints.md 与 regression-sources.tsv。

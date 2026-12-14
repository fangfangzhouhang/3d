# 自动对焦浏览器验收 · 2026-12-15

- `browser.json` 与 8 张 PNG 来自全请求拦截的触控界面模拟。800×480 和 1920×1080 各检查授权、进度、故障和停止后的出口。画面中的高度和曲线为构造数据。状态流中断时仍允许发停止请求，模拟首次返回 503 后显示未确认提示，可再次点击。此处仅断言请求、应答和页面状态。
- `results.json` 保存依赖版本、Node 测试条目及两次六步程序的检查点。两条六步流程在 1280×800 连接各自的本机 Mock 桥，分别覆盖扫描起点对焦和兼容旧流程的目标对焦。每条流程含正常与低置信各一轮，浏览器每轮只点一次对焦授权。测试夹具只代答对焦以外的普通运动确认，人工归零由浏览器确认。以上均未验证实体停机、相机图像或实际位移。

## 复跑

Windows 环境使用 `results.json` 中的依赖版本，设置 `MCV_PLAYWRIGHT_PATH` 指向 Playwright 包目录，`MCV_QA_BROWSER` 指向 Chrome 可执行文件，确保 PATH 内的 Python 与 Node 对应同一套测试环境。从仓库根目录执行 `python acceptance/autofocus-1215/replay.py --browser-only`，脚本会在临时目录输出双尺寸页面证据和两条六步流程的结果。

附加回归在 `MicroCleaningVision` 下执行。将 `PYTHONPATH` 设为仓库内 `acceptance/power-focus-1214` 的绝对路径以启用串口拦截与空枚举，先确认导入的 `sitecustomize` 来自该目录。使用独立临时输出目录，避免与其他模拟进程同时占用同名模拟串口。

```powershell
node --test --test-reporter=tap --test-concurrency=1 webui/qa/test-autofocus-run.mjs webui/qa/test-z-soft-limit.mjs
node --test --test-reporter=tap --test-concurrency=1 webui/qa/test-real-jog-console.mjs webui/qa/test-scale-scan-nav.mjs
```

并发初跑时六步模拟桥出现 DEVICE_OR_POSITION_FILE_BUSY，另一次手动模拟归零超时。最终六步夹具在每个 Mock 子进程内将资源锁目录指向自己的临时目录。手动与导航组复测使用临时副本中的同一串口拦截脚本，将 resource_lease.DEFAULT_LOCK_DIR 指到该轮独立临时目录。上述隔离保留锁的获取、拒绝和释放逻辑，未更改生产锁路径。Node 统计含嵌套子项，复跑脚本与附加命令中重复执行的对焦用例仅计一次。

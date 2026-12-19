# 正式采集与工作台双端软件复验

两端共同状态以 [INTEGRATION](../../context/INTEGRATION.md) 和 [STATUS](../../context/STATUS.md) 为准。正式工作台入口及接收约定见 [README](../../MicroCleaningVision/experiments/llm_preannotate/README.md) 与 [CAPTURE](../../MicroCleaningVision/experiments/llm_preannotate/CAPTURE.md)。

首轮双页联调使用两个临时回环 HTTP 服务、正式 Web 页面和真实分支代码，触屏桥选 real 路径，相机输入为 5 张生成图，禁用真实设备与串口。工作台页面不发写请求，触屏点一次发送，1、3、5 进入工作台，2、4 只留本机。资料摘要、逐张原件、触屏 received 及未审核状态均核对通过。另测关组、断开后重启、重复发送和丢回执恢复。尚无现场共享或实机证据。

在工作台 MicroCleaningVision/experiments/llm_preannotate 中运行。Kiosk 指向配套正式触屏分支的 MicroCleaningVision 目录，需 Python 3.12、OpenCV、NumPy、Pillow、pyserial、Node、Playwright 和 Chrome。仅使用临时目录。收尾版本还会补齐固定提交、截图和交付清单。

```powershell
py -3.12 -B -X utf8 verify_link.py --kiosk $Kiosk
py -3.12 -B -X utf8 verify_capture.py --kiosk $Kiosk
```

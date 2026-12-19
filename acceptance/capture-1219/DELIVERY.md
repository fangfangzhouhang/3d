# 触屏选片和工作台收件 · 2026-12-19

[打开本机触屏收件页](http://127.0.0.1:8768/?inbox=1) · [触屏对接提示词](PROMPT.md) · [两端数据格式](../../MicroCleaningVision/experiments/llm_preannotate/CAPTURE.md)

## 已经验证的部分

工作台分支 `exp/llm-preannotate` 从 `439e432` 继续。开工版 `055bd59` 实现回执并交给触屏会话。收工版本包含接收页、快速检查、演练隔离和复验。游戏本本机 8768 已运行收件服务，正式 Google Drive 库有 117 张，含 31 张旧触屏单图、0 个分组收件。原图、历史和索引 214 个文件与开工校验一致。

| 验收 | 操作与结果 | 可确认的范围 |
|---|---|---|
| 触屏原型五选三 | 在 800 像素宽的演练画面勾选第 1、3、5 张，取消第 2 张、移除第 4 张。原型导出冻结包，隔离工具调用 055bd59 的 Store.ingest 并把回执交回原型读取。组号尾号 041694，重复发送新增 0 张。 | [同批记录](paired.json)。工作台在隔离副本中回读同一批索引及原件，核对每张哈希，再启动实际 HTTP 页面显示 53%、58%、66% 三档照明。未部署触屏应用。 |
| 现场基线归档程序 | 调用 5952fa7 的 CaptureStore。脚本模拟五张中选三张，发起时共享根不可用，恢复后原归档线程完成发布。工作台监测目录，索引落盘、读回，生成回执。实际 HTTP 按原文件及缩略图各回读 3 张，浏览器查看整组和采集备注。 | [独立运行记录](capture-check.json)。本机一次从启动自动扫描到看到回执 3.141 秒。共享根为临时目录，未测真实网络、相机、Drive 同步或用户操作时间。 |
| 工作台测试 | 95 项 Python 定向测试通过，含清单缺件、多选片、哈希错配、重复 ID、拒收演练数据、写索引失败、回执补发及检测周期。1440、1024、390、320 四种浏览器宽度的合成交互通过。 | [收件测试](../../MicroCleaningVision/experiments/llm_preannotate/tests/test_receipt.py) · [交互检查](../../MicroCleaningVision/experiments/llm_preannotate/web/studio.contract.cjs)。另外复算 seed，完成 117 张审计和合成训练包复验。本轮没有真实审核和训练。 |

## 给标注成员

在「样本库」的来源里点「触屏收件」，最新一组会显示缩略图、组号后六位、批次、时间和数量。「只看这组」精确限定批次，也可在来源列表选择历史组。点照片查看原图和采集备注，再按原流程预标注、人工修订。未收到新组时显示空队列。旧单张在「触摸屏」筛选内，不能算作已回执的新批次。

工作台约每 3 秒看一次收件目录是否变化，60 秒完整核对一次，另可点「刷新采集」。原型只处理演练包。正式工作台拒绝带模拟来源标记的输入。正式接入时由受控的触屏采集服务发布真实相机组，不能去掉演练标记把测试图转作实拍。

## 复跑

在已配置本机工作台和探针 Python 的环境，准备触屏版本 5952fa7 的 MicroCleaningVision 目录。以下在本实验分支根目录执行。截图文件必须为新文件。启用截图需要 Node、Playwright 与 Chrome，另可用 MCV_TEST_BROWSER 指定本机通道。

```powershell
$studio = 'MicroCleaningVision/experiments/llm_preannotate'
$kiosk = 'D:\翻墙ai\codex\worktrees\mcv-focus-integration-1215\3d\MicroCleaningVision'
$env:NODE_PATH = Join-Path $HOME '.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules'
$shot = Join-Path $env:TEMP ('mcv-check-' + [guid]::NewGuid().ToString('N') + '.png')
python -B -X utf8 "$studio/verify_capture.py" --kiosk $kiosk --screenshot $shot
python -B -X utf8 "$studio/verify.py"
```

[verify_capture.py](../../MicroCleaningVision/experiments/llm_preannotate/verify_capture.py) 只使用新临时目录与随机回环端口。另一组触屏原型的复跑入口在其独立分支 integration/kiosk-focus-layout-20261215 的 acceptance/kiosk-capture-1219 下。两次测试使用不同组号，不能混算耗时。旧工作台验收清单仍应在其发布提交 439e432 上复查。

## 现场验收还缺什么

1. 拿到现场授权后，在实际采集服务接入选片与读回执。检查旧版 close_dataset 后自动归档、启动补传与普通 camera-*.png 旁路，禁止未选图提前送出。现行旧组兼容导入不会给旧数据补发回执。
2. 验证触屏对共享根可发布、可读回执，游戏本只运行一个写服务。关闭或断开工作台时，触屏必须显示仍在等待。恢复后工作台与触屏核对组号、照片数及每张原件，禁止单靠共享目录可见提示成功。
3. 现场同样拍 5 选 3。记录发送前为 0、入库后为 3、重试再增 0。保留两端截图、回执和真实耗时。确认移除可撤销，未选图仅留本机，标注草稿和已核验历史均未变化。归档成功不等同于云端同步、人工审核、训练或显影效果验收。

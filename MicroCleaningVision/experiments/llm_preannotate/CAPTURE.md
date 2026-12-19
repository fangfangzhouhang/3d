# 触屏选片与工作台收件约定

工作台基线 439e432。接收方为审核工作台，发送方为触屏采集页。双方复用现有共享根 MCV-Captures，工作台只在游戏本单机写入。此约定不涉及六步流程的报告 ZIP。

## 发送

在本机挑选和预览，移除可撤销，重拍不能覆盖旧照片。对原图的显示调整不改变相机文件。点击发送后冻结本次选片，一组一个全新组号，一个提交号。未选图、回收站、缓存、缩略图不进共享目录，也不能平铺成共享根 camera-*.png。用临时目录准备完整内容，再同盘改名发布到 `dataset_inbox/<group_id>/uncured/` 或 `dataset_inbox/<group_id>/cured_standard/`。同一次重试使用相同目录和内容，不重复生成 ID。

沿用现有组登记、相机 PNG 和同名配套 JSON。登记继续含 group_id、design_id、batch_id、resin_batch、category。分类是「未固化」或「已固化的标准件」。配套记录中 source 为 camera，file 为同名原图，role 为 pre_develop、golden_clean、post_spray、recheck 之一。可选批注放在 notes。另在组登记内增加 workbench 对象，不额外增加组内文件。

```json
{
  "workbench": {
    "submission_id": "8845c52093414ca0be7087489363f859",
    "photos": [
      {"file":"camera-20261219T080000Z-0000000001.png","sha256":"<照片原始字节的 SHA-256，小写 64 位>"}
    ]
  }
}
```

## 工作台确认

提交号为 32 位小写十六进制。操作员确认送出的 PNG 与清单一一对应，哈希按二进制原件计算。工作台对照清单与组登记、实际照片、配套 JSON。只有整组完整入库后，才在共享根下原子发布 `dataset_receipts/<submission_id>.json`。字段如下。

| 字段 | 含义 |
|---|---|
| schema | mcv-workbench-receipt-v1 |
| submission_id / group_id | 与此次发送完全相同 |
| status | received 表示已接收。rejected 表示本次校验未通过，reason 给出原因 |
| photos / count | 成功时给出文件名和哈希列表、照片数。接收方可重排列表 |
| received_at | 成功时的 UTC ISO 8601 时间 |

触屏要检查版本、组号、提交号、状态、时间、数量及文件与哈希的一一匹配。无回执、回执损坏或不匹配时保留本机原件并显示等待或核对提示，不得把网络成功、已落共享目录或旧批次回执当成本批接收。收到回执只表示已在审核库登记。人工复核和训练导出是后续独立步骤。

旧格式没有 workbench 字段时沿用历史导入，不出具这类回执。样本库保留历史组的可见性。若工作台已入库但回执写入失败，下一次扫描应按原提交号补写，无须重复添加样本。

## 演练和正式收件

演练数据使用隔离目录，发送端保留 simulation_only 和原始来源。正式工作台默认拒绝演练标记。055bd59 是初版接收协议的固定复验版本，正式应用须使用此后包含演练隔离检查的收工版。需要复验时见[说明和脚本](../../../acceptance/capture-1219/DELIVERY.md)。

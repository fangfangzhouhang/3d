# 触屏选片与工作台收件约定

本轮从工作台 c5a481d 和正式触屏分支 c78b65f 接入，详见[双端共同记录](../../../context/INTEGRATION.md)。接收方为审核工作台，发送方为触屏采集页。双方复用现有共享根 MCV-Captures，工作台只在游戏本单机写入。此约定不涉及六步流程的报告 ZIP。

## 发送

在本机挑选和预览，移除可撤销，重拍不能覆盖旧照片。对原图的显示调整不改变相机文件。点击发送后冻结本次选片，一组一个全新组号，一个提交号。未选图、回收站、缓存、缩略图不进共享目录，也不能平铺成共享根 camera-*.png。用临时目录准备完整内容，再同盘改名发布到 `dataset_inbox/<group_id>/uncured/` 或 `dataset_inbox/<group_id>/cured_standard/`。同一次重试使用相同目录和内容，不重复生成 ID。

沿用现有组登记、相机 PNG 和同名配套 JSON。登记继续含 group_id、design_id、batch_id、resin_batch、category。分类是「未固化」或「已固化的标准件」。配套记录中 source 为 camera，file 为同名原图，role 为 pre_develop、golden_clean、post_spray、recheck 之一。可选批注放在 notes。另在组登记内增加 workbench 对象，不额外增加组内文件。

```json
{
  "workbench": {
    "submission_id": "8845c52093414ca0be7087489363f859",
    "metadata_sha256": "<本组登记和所有入选照片记录的 SHA-256，小写 64 位>",
    "photos": [
      {"file":"camera-20261219T080000Z-0000000001.png","sha256":"<照片原始字节的 SHA-256，小写 64 位>"}
    ]
  }
}
```

## 核对操作员修改

新触屏对最终发出的登记和入选照片配套记录一起计算摘要。预览放大、旋转与亮度不改原件。分类、角色与备注的修改会改变摘要。两端均以 Python 生成同一字节序列。

```python
payload = {
    "group": {k: v for k, v in group.items() if k != "workbench"},
    "sidecars": sorted(records, key=lambda row: row["file"]),
}
encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
metadata_sha256 = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
```

接收器核验发送目录，再核验已入库的资料。成功回执回显 metadata_sha256。已有清单但缺摘要的旧在途组只能核对文件名和照片哈希，保留兼容。新发送端不得把缺摘要的回执当成新组成功。访问权限由共享配置控制，文件摘要只用于内容核对。

## 工作台确认

提交号为 32 位小写十六进制。操作员确认送出的 PNG 与清单一一对应，哈希按二进制原件计算。工作台对照清单与组登记、实际照片、配套 JSON。只有整组完整入库后，才在共享根下原子发布 `dataset_receipts/<submission_id>.json`。字段如下。

| 字段 | 含义 |
|---|---|
| schema | mcv-workbench-receipt-v1 |
| submission_id / group_id | 与此次发送完全相同 |
| status | received 表示已接收。rejected 表示本次校验未通过，reason 给出原因 |
| photos / count | 成功时给出文件名和哈希列表、照片数。接收方可重排列表 |
| received_at | 成功时的 UTC ISO 8601 时间，界面换算本机时间 |
| metadata_sha256 | 新提交在成功时原样回显资料摘要 |

触屏要检查版本、组号、提交号、状态、时间、数量及文件与哈希的一一匹配。无回执、回执损坏或不匹配时保留本机原件并显示等待或核对提示，不得把网络成功、已落共享目录或旧批次回执当成本批接收。收到回执只表示已在审核库登记。人工复核和训练导出是后续独立步骤。

正式后台监听和网页刷新均跳过无 workbench 的老组及根目录散图。现有历史样本仍可查看。只有单独进行历史迁移时才能在离线代码中显式使用 Store.ingest 的 include_unselected=True。网页、监听和启动参数不开放这个开关。

缺照片、配套记录或文件暂时不可读，留待重试。重复字段、额外照片、哈希不符或资料不对应，不能入库。工作台入库后回执写入失败会自动重试。补发前重新验证共享照片和库内原件的内容，逐张核对索引、组、原图、选片和资料摘要。已有冲突回执不会被覆盖。若一直未收到，先查「触屏收件」异常列表及游戏本 launcher.py --check 的结果。

## 演练和正式收件

演练数据使用隔离目录，发送端保留 simulation_only 和原始来源。正式工作台默认拒绝演练标记。完整程序复验见[说明和脚本](../../../acceptance/capture-live-1219/DELIVERY.md)。早期原型只作历史参考。

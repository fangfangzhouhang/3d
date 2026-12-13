# 归档脱敏记录

离线验收完成后，归档副本只改了两处本机路径。以下 SHA-256 对应脱敏前的原始字节，原文件另存于仓外。核对当前归档请使用同目录的 SHA256SUMS.txt。

| 文件 | 原始 SHA-256 | 归档改动 |
| --- | --- | --- |
| audit.cjs | 5f78b98a96e4c66b345a5a5f5251274bc30c0aa86904924dd53a7ae1654a3aab | 第 2 行改用 Node.js 的 os.homedir() 定位本机用户目录，保留原依赖相对路径。 |
| normal02/events.jsonl | 2ecf4d23e579dc5f30ed179efb80b6e1a921a24c4d3cc6f241ccf12ff273cef3 | 仅将第 179 行 s.report.local_path 中的个人目录名替换为 [用户目录]，保留运行编号与其余路径。 |
| SHA256SUMS.txt | 99df1bcc5f710afa3e2a06006a94aaf729575739bb271cd4086c851f59767f45 | 更新上述两项校验值，加入本说明，清单不含自身。 |

事件顺序、时间、响应、模拟写入、截图和报告均保留。原验收结论见 VERDICT.md。可运行 python -X utf8 -I -B check.py 复核已有记录并与 summary.json 比较，无需启动产品。

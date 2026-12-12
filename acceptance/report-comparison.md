# 第 1 步 · 两份报告对照

**状态**　四支在原施工单反例修复并合入集成分支后，负责人追加了全新对话审核要求。独立审核者仅审核四个冻结提交，结论为 **HOLD，暂缓通过第 1 步**。负责人侧亲验报告待收到，分歧和主线合并均待 ark 裁决。

[审核规则](../context/HANDOFF.md) · [施工单](../context/大创-施工单-四模块修复与触摸屏六步整合-20261212.md) · [离线交付与已知限制](../DELIVERY.md)

## 对照材料

|来源|版本与证据|用途|
|---|---|---|
|独立审核者|[原文](blind-audit/INDEPENDENT_AUDIT.md) · [输入版本](blind-audit/evidence/commits.jsonl) · [判定汇总](blind-audit/evidence/findings.json) · [原件清单](blind-audit/SHA256SUMS)|新对话按施工单、context 与四支代码另造反例，只审不改|
|负责人侧亲验|待收到，未代填版本、实测值或判断|独立拉回复算，核对相同提交和各自用例|
|作者自测|[各支修复与交付记录](../DELIVERY.md) · [测试摘要](six-step/checkpoint.txt)|定位原反例和回归条件，仅作背景，不计入上述两份报告|

盲审原件及脚本按原始字节保留，清单内 54 项均已核对，审核正文 SHA-256 为 `d9dd96da8e120863427cf3b2c6947b647d494d08c65ac0732170592a921618fa`。对照表单独更新。核对时注明测试提交、输入或随机种子、参数、预期、观测、判断与原件行号。不同输入、版本或阈值分别记录。仅一方覆盖时标为「未对照」，不能推定一致或分歧。裁决记录须有 ark 给出的结论、日期与依据。

## 冻结版本

基线为 `main@b748f3d7f489eb739fb0a40815ee22520bbdc078`。下列 SHA 对应分支修复提交。后续集成提交的六步界面和报告测试独立列证。

|施工项|分支|原交接|双方应核对的修复提交|
|---|---|---|---|
|1A|feat/xy-auto-calibration|`aec12cf`|`6f62ae0ad4c66ac05023a06b6778f3c54707e627`|
|1B|feat/stitch-alignment|`bd15867`|`5c727a2e663defbf8da6af3676afccbecd512dee`|
|1C|feat/recheck-ledger|`c7a9f51`|`be42d93bc0092b46b3756342c49123017b3c045d`|
|1D|feat/autofocus-scoring|`f4ec9a5`|`37b45ced63760d892e7ed4148706457ab6e8cea4`|

## 施工单判据与独立观测

「指定例」记录施工单给定的样例条件，「同判据新例」记录独立审核围绕同一禁止项另造的输入。新输入若仍触发禁止的错误成功，必须计为未过。原有回归全部通过、974 个主测试身份齐全与新例失败可以同时成立。1E 排除后重启在集成基线单修，未进入四支盲审。

|版本|用例与判据|独立审核判断与证据|负责人亲验结论|差异|ark 裁决|
|---|---|---|---|---|---|
|1C · be42d93|指定例，后图整体提亮 8、12、20|[未误过](blind-audit/evidence/recheck-ledger-independent.txt)。前两档 0%，第三档转人工|待收到|未对照|待裁决|
|1C · be42d93|指定例，保护结构切断|[孤立直条切断](blind-audit/evidence/recheck-ledger-independent.txt)未通过金标准，符合预期|待收到|未对照|待裁决|
|1C · be42d93|同判据新例，闭环开口、断条同时丢失小岛|[② 未过](blind-audit/evidence/recheck-ledger-independent.txt)。交并比 0.98707、0.95291，两例均误判金标准及整团通过|待收到|未对照|待裁决|
|1C · be42d93|同任务换号复用后图、重开及 120 团|[同任务防重和复算](blind-audit/evidence/recheck-ledger-independent.txt)符合预期，[120/120](blind-audit/evidence/recheck-ledger-original120.txt)|待收到|未对照|待裁决|
|1B · 5c727a2|指定例，局部周期的真实位移 408、412、420 px|[无噪声轴向样例](blind-audit/evidence/stitch-alignment-independent.txt)拒绝 6/6，非周期对照对齐 2/2，均禁止复查图定位|待收到|未对照|待裁决|
|1B · 5c727a2|同判据新例，局部噪声 σ=16，种子 263|[① 未过](blind-audit/evidence/stitch-alignment-noise.txt)。42 组中 3 组误收，三种位移均被当作 360 px 成功对齐|待收到|未对照|待裁决|
|1B · 5c727a2|指定例，全景写盘失败后重开|[故障注入](blind-audit/evidence/stitch-alignment-restart.txt)保留错误、无旧图。③ 不能外推首次检查点也不可写的情形|待收到|未对照|待裁决|
|1B · 5c727a2|原压力及全尺寸|[40/40](blind-audit/evidence/stitch-alignment-stitch_stress.txt)，[全尺寸邻边 4/4](blind-audit/evidence/stitch-alignment-stitch_fullsize.txt)|待收到|未对照|待裁决|
|1D · 37b45ce|415/370 µm 双峰不同采样相位|[① 未过](blind-audit/evidence/autofocus-scoring-independent.txt)。起点 394 µm 时两种评分都可错 45 µm。图像振幅模型 2/12 错选，双区域模型 2/36 错选|待收到|未对照|待裁决|
|1D · 37b45ce|指定例，删除复核、目标参数不符及二者组合|[三项均拒写](blind-audit/evidence/autofocus-scoring-independent.txt)。[原 72/72，压力 500/520 输出](blind-audit/evidence/autofocus-scoring-original72.txt)|待收到|未对照|待裁决|
|1D · 37b45ce|同判据新例，删除已绑定的目标字段再换号|[② 绑定仍有缺口](blind-audit/evidence/autofocus-scoring-independent.txt)。原 T17 可换作 T18 保存|待收到|未对照|待裁决|
|1A · 6f62ae0|无长标记尺、纯纹理、隔条变淡与原防护|[指定例达标](blind-audit/evidence/xy-auto-calibration-independent.txt)。轴向步数误差均低于 0.025%，刻线淡化触发拒绝，候选不参与动作|待收到|未对照|待裁决|

## 扩展边界

下表保留独立审核另列的风险。是否要求跨轴或跨任务去重留待负责人明确。

|版本|新增用例|独立观测与证据|负责人亲验结论|差异|ark 裁决|
|---|---|---|---|---|---|
|1C · be42d93|低对比度局部提亮，材料未减少|[三档均误过](blind-audit/evidence/recheck-ledger-independent.txt)，均报 91.667%。整体提亮的结果仍单列|待收到|未对照|待裁决|
|1C · be42d93|更换任务号复用图像|[跨任务可重复](blind-audit/INDEPENDENT_AUDIT.md)，同任务换号仍拒绝|待收到|未对照|待裁决|
|1B · 5c727a2|副轴每周期偏移 7 px|[横纵六例](blind-audit/evidence/stitch-alignment-independent.txt)误收主轴 360、副轴 −7|待收到|未对照|待裁决|
|1B · 5c727a2|首个检查点及失败记录均写不出，或所有格无图|[前者重开恢复旧图，后者保留 missing 但提示丢失](blind-audit/evidence/stitch-alignment-restart.txt)。集成页的写盘故障样例未覆盖这两种条件|待收到|未对照|待裁决|
|1D · 37b45ce|报告与参数一起换号、末帧分数异常、缺首个粗扫样本|[仍可写入](blind-audit/evidence/autofocus-scoring-independent.txt)。桥端另有归档核验，未解决该离线接口的缺口|待收到|未对照|待裁决|
|1A · 6f62ae0|周期 659 px，真实位移 −350.385 px 超过 340 px 搜索半宽|[方向反转](blind-audit/evidence/xy-auto-calibration-independent.txt)，约 363.285 步/mm，误差 13.53%|待收到|未对照|待裁决|
|1A · 6f62ae0|两轴共用一张中心图|[12 帧仅 11 个唯一摘要仍可接受](blind-audit/INDEPENDENT_AUDIT.md)，同轴重复仍拒绝|待收到|未对照|待裁决|

## 复核入口与结论边界

在有四个提交及基线 Git 对象、已配置依赖的独立 Linux 检出根目录执行。以下命令以本地仓库为参数，输出在仓外，仅复跑独立反例与 Mock 重启。不要把原始证据目录作为输出。完整环境、浏览器包装器及其隔离限制见 [复现说明](blind-audit/REPRODUCE.md)，其中旧机器路径为示例。该审查与集成版一键验收分开运行。

```sh
( cd acceptance/blind-audit && sha256sum -c SHA256SUMS )
export AUDIT_TMP="$(mktemp -d /var/tmp/mcv-audit-XXXXXXXX)"
OUT="$AUDIT_TMP/run"
python -B acceptance/blind-audit/check.py --workspace "$PWD" --mode probes --out "$OUT"
python -B acceptance/blind-audit/check.py --workspace "$PWD" --mode restart --out "$OUT"
python -B acceptance/blind-audit/grade.py "$OUT" --gate
```

当前原始证据的判定为 HOLD，末行按设计返回 1，表示有未满足的判据。脚本运行成功与被测模块获准使用是两项不同判断。盲审只核对上述四支。集成版本的触屏和归档测试不在此报告范围内。未授权硬件，未接泵，没有实机结果。两份报告未对照完成，不能依据流程测试或单方报告宣告项目通过、批准算法上线或合入 main。

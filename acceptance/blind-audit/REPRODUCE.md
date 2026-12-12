# 独立审核复现说明

适用于本目录整体搬迁后的 Linux 环境。工作树可以换目录，只需指定含有四个提交及基线的本地 Git 仓库，或四个同名工作树的上级目录。复现不联网、不依赖作者工作日志。无需检出分支，不会更新 Git 引用。务必在自己的可信离线测试环境中执行。

## 环境

Python 3.12.14，OpenCV 4.14.0，NumPy 2.3.5，pytest 9.2.0，pyserial 3.5，Pillow 及原项目测试依赖。完整回归还需要允许 127.0.0.1 回环、可写且位于 Git 仓库外的临时目录、可用的无头浏览器。运行目录使用审核包根目录。复现默认向单独的新目录写入，原始证据保持只读。

```bash
sha256sum -c SHA256SUMS
PY=/workspace/venv/bin/python
REPOS=/workspace
export AUDIT_TMP=/var/tmp
export AUDIT_HEADLESS_SHELL=/workspace/browser/chromium_headless_shell-1234/chrome-headless-shell-linux64/chrome-headless-shell
OUT="$(mktemp -d "$AUDIT_TMP/mcv-blind-rerun-XXXXXXXX")"
chmod +x browser.sh
"$PY" -B provenance.py --workspace "$REPOS" > "$OUT/commits.jsonl"
"$PY" -B check.py --workspace "$REPOS" --mode all --out "$OUT"
"$PY" -B grade.py "$OUT"
printf 'Evidence %s\n' "$OUT"
```

如已配置离线浏览器包装器，可用 `MCV_IMAGE_BROWSER` 显式指定。随附的 `browser.sh` 仅接受测试临时目录下的本机 HTML 文件，使用临时配置、关闭后台网络，因容器浏览器限制带有 `--no-sandbox` 参数。只适合隔离环境和本地可信的测试输入。若压缩包未保留可执行位，可执行上面的 `chmod` 命令。

## 分段复现

```bash
"$PY" -B check.py --workspace "$REPOS" --mode probes --out "$OUT"
"$PY" -B check.py --workspace "$REPOS" --mode restart --out "$OUT"
"$PY" -B grade.py "$OUT" --gate
```

- `probes` 自建图像、模拟焦平面和本地 SQLite 账本。独立脚本只调用分支内的生产接口，不引用作者测试夹具。单支可加 `--only recheck-ledger` 等参数。
- `restart` 只执行单格、零位移的 Mock 桥写入故障注入。新建桥、请求正常扫描、触发重扫故障后重开。两次扫描均只用 Mock 场景。
- `grade.py` 汇总反例，不把脚本成功退出解释为分支通过。当前提交加 `--gate` 应退出 1，表示发现未满足项。无需重跑可执行 `"$PY" -B grade.py evidence`。
- `identity` 独立收集基线和各支完整节点名并按出现次数比对。基线与各支的集合摘要、缺失及新增列表保存在对应的 `*-identity.json`。
- `stress` 单独运行分支自带的拼接 40 组、全尺寸、复检 120 团、对焦 72 例及压力输出。只有该模式及完整回归使用作者提供的测试。
- `regression` 独立执行四支 `python -m pytest test -q -p no:cacheprovider --tb=short`，不删减用例。本次全量将两组日志分置于 `evidence/primary` 和 `evidence/secondary`，对应可选参数 `--lane primary` 与 `--lane secondary`。不传 lane 则顺序执行。记录中时间、临时路径、浮点最低位可能随环境改变。
- `all` 包含全部分段。所有测试在指定提交的临时归档中执行，源码根目录设空的 `.git` 边界标志，满足原有归档安全测试对项目边界的识别要求，临时数据与源码目录平级。未在被审仓库中建任何文件。串口与视频相机隔离见 [替身](isolation/sitecustomize.py)。

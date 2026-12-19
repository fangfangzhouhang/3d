"""Run the isolated selection → Store.ingest → receipt path. No server or device."""
import argparse
from base64 import b64encode
from html import escape
from pathlib import Path
import sys
import tempfile

import touch_exchange as tx


def compare(root, group, photos):
    """Compare original bytes in the input with the receiver's own catalog and raw files."""
    sid, expected = tx.identity(group)
    result = tx.check(root, sid)
    tx.ensure(result["status"] == "received", "尚未接收")
    catalog = root / "cured_uncured_v1"
    entries = tx.decode((catalog / "catalog.json").read_bytes())["images"]
    rows = {h: v for h, v in entries.items() if v["group"] == group["group_id"]}
    tx.ensure(set(rows) == set(expected.values()), "工作台同组实际清单有差异")
    records = []
    for file, h in expected.items():
        source, sidecar = photos[file]
        entry = rows[h]
        tx.ensure(entry["name"] == file and entry["sha256"] == h and tx.digest(source) == h,
                  "原图索引不匹配")
        tx.ensure(entry["status"] == "pending" and not entry["human_verified"]
                  and not entry["train_allowed"], "隔离数据应处于待审状态")
        raw = (catalog / "raw" / (h + ".png")).read_bytes()
        tx.ensure(raw == source, "两端字节不同")
        number = sidecar.get("ordinal", len(records) + 1)
        tx.ensure(type(number) is int and number >= 1, "样片序号无效")
        def figure(data, caption):
            return ('<figure><img alt="' + caption + '" src="data:image/png;base64,' +
                    b64encode(data).decode('ascii') + '"><figcaption>' + caption + '</figcaption></figure>')
        records.append(f'<section><h2>第 {number} 张 <small>逐字节一致</small></h2><div>' +
                       figure(source, '触屏选片') + figure(raw, '工作台原件 · 待审') +
                       f'</div><details><summary>{escape(file)}</summary><code>SHA-256　{h}</code></details></section>')
    doc = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>选片与回执核对 · 隔离演练</title><style>body{margin:0 auto;max-width:1040px;padding:4vw;background:#09090b;color:#f3f3f4;font:17px/1.65 Georgia,SimSun,serif}h1,h2{font-weight:500;margin:.5em 0}h1{font-size:clamp(24px,4vw,38px)}h2{font-size:22px}p,small,figcaption,code,summary{color:#bfc0c5}small{float:right;font-size:15px}section{border-top:1px solid #35353b;padding:16px 0 24px}div{display:grid;grid-template-columns:1fr 1fr;gap:2vw}figure{margin:0}img{width:100%;display:block;border-radius:12px}figcaption{padding-top:8px}summary{cursor:pointer;min-height:44px;display:flex;align-items:center;text-decoration:underline}code,summary{font-size:14px;overflow-wrap:anywhere}details{margin:.5rem 0}p{overflow-wrap:anywhere}</style>"""
    doc += (f'<p>MCV　 /　隔离演练　·　合成图　·　未接现场</p><h1>标注工作台已接收 {len(records)} 张</h1>'
            f'<p>两端分别读取选片原件和工作台入库文件。全部待人工审核，未用于训练。<br>'
            f'组号　{escape(group["group_id"])}<br>提交号　{sid}<br>接收时间　'
            f'{escape(result["received_at"])}　·　UTC</p>' + ''.join(records) + '</html>')
    return doc


def main():
    parser = argparse.ArgumentParser(description="隔离演练，默认合成五张选三张。可拖入独立原型导出的 ZIP。")
    parser.add_argument("packet", nargs="?", type=Path)
    parser.add_argument("--review", type=Path, help="本机含 055bd59 的仓库")
    parser.add_argument("--root", type=Path, help="本机空目录或本工具已有演练目录。默认新建临时目录")
    args = parser.parse_args()
    group, photos = tx.packet(args.packet) if args.packet else tx.fixture()
    root = tx.isolate(args.root or Path(tempfile.mkdtemp(prefix="mcv-selection-")), True)
    print("隔离演练目录", root)
    proof, _ = tx.publish(root, group, photos)
    sid = proof["submission_id"]
    print("提交号", sid, "　组号", group["group_id"])
    print("送达记录", root / f"delivery-{sid}.json")
    stats = tx.ingest(root, args.review)
    tx.ensure(stats["head"] == tx.RECEIPT_PIN, "接收版本错误")
    result = tx.check(root, sid)
    if result["status"] != "received":
        print("等待回执或拒收", result.get("reason", ""), stats.get("errors"))
        return 3 if result["status"] == "rejected" else 2
    page = compare(root, group, photos)
    _, again = tx.publish(root, group, photos)
    retry = tx.ingest(root, args.review)
    tx.ensure(again and retry["added"] == 0 and retry["skipped"] >= len(photos)
              and tx.check(root, sid) == result, "重试时清单或接收记录有变化")
    html = root / f"compare-{sid}.html"
    if not html.exists():
        with html.open("x", encoding="utf8") as out:
            out.write(page)
    else:
        tx.ensure(html.read_text(encoding="utf8") == page, "已有演练输出与本次不一致")
    print("工作台隔离接收", len(photos), "张，逐字节相同，重试新增 0 张，尚未人工审核。")
    print("两端对照", html)
    print("回执文件", root / "dataset_receipts" / f"{sid}.json")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"演练未完成。{exc}", file=sys.stderr)
        sys.exit(1)

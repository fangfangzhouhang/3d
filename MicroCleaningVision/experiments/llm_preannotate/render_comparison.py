"""Portable, same-pixel read-only views for the 12-photo development comparison."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from gallery import build_gallery

KEYS = ("v1", "v1.1", "v2", "v2.1")
TITLES = ("原图", "V1   首版", "V1.1   取消前四名限制", "V2   多尺度候选", "V2.1   多提示分割")
INK, TEAL, DIM, BG = "#153936", "#006756", "#4f6765", "#f4f7f6"
# An image-space inspection window, chosen visually, never a model input or ground truth.
DETAIL = (155, 228, 355, 378)
WINDOW = (190, 300, 310, 350)


def font(px, bold=False):
    return ImageFont.truetype("msyhbd.ttc" if bold else "msyh.ttc", px)


def paths(base, row):
    return [base / row["original"]] + [base / row["versions"][k]["overlay"] for k in KEYS]


def sheet(base, rows, width, crop=None):
    gap, margin = 10, 28
    h = width * 3 // 4
    unit = h + 64
    size = (margin*2 + 5*(width+gap)-gap, 136 + unit*len(rows)+16)
    dest = Image.new("RGB", size, BG)
    draw = ImageDraw.Draw(dest)
    heading = "局部放大    横沟下方" if crop else "显微标注    同图四版对照"
    draw.text((margin, 12), heading, font=font(31, True), fill=INK)
    draw.text((margin, 60), "橙红为待核候选，蓝框为未得到轮廓的提示。下方数值为整图统计。无金标准参考，面积不代表准确率。",font=font(18),fill=DIM)
    for j, title in enumerate(TITLES):
        draw.text((margin+j*(width+gap), 98),title,font=font(21, True),fill=TEAL)
    for i,row in enumerate(rows):
        y = 136 + i*unit
        for j,path in enumerate(paths(base,row)):
            x = margin+j*(width+gap)
            with Image.open(path) as image:
                frame = image.crop(crop) if crop else image
                dest.paste(frame.resize((width,h),Image.Resampling.LANCZOS), (x,y))
            if j:
                stats = row["versions"][KEYS[j-1]]
                detail = f'{stats["count"]} 个掩码   最大 {stats["largest"]:,} px   覆盖 {stats["area"]:,} px'
                if stats["boxes"]:
                    detail += f'   仅框 {stats["boxes"]}'
            else:
                detail = f'{row["n"]:02}    {row["name"]}'
            draw.text((x,y+h+8),detail,font=font(16,j==0),fill=INK)
        draw.line((margin,y+unit-10,size[0]-margin,y+unit-10),fill="#cfddd8")
    return dest


def save_png(image, dest):
    with dest.open("xb") as stream:
        image.save(stream, format="PNG")


def render(base: Path):
    rows = json.loads((base/"results.json").read_bytes())["rows"]
    build_gallery(base, rows)
    save_png(sheet(base,rows,400),base/"overview.png")
    save_png(sheet(base,rows[6:10],400,DETAIL),base/"detail_07_10.png")
    for row in rows:
        save_png(sheet(base,[row],640),base/f'{row["n"]:02}'/"strip.png")
    with (base/"measurements.csv").open("x",newline="",encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["序号","文件名","版本","候选数","掩码数","仅框数","去重像素","最大单掩码像素",
                         "最大连通块像素","千像素连通块数","横沟下方观察窗内候选像素（仅07至10）"])
        for row in rows:
            for version in KEYS:
                stats = row["versions"][version]
                overlap = ""
                if 7 <= row["n"] <= 10:
                    with Image.open((base/stats["overlay"]).with_name("label.png")) as img:
                        overlap = img.crop(WINDOW).histogram()[1]
                writer.writerow([row["n"],row["name"],version,stats["proposals"],stats["count"],stats["boxes"],
                                 stats["area"],stats["largest"],stats["largest_connected"],stats["components_1000px"],overlap])
    with (base/"SHA256SUMS.txt").open("x",encoding="utf-8",newline="\n") as stream:
        for path in sorted(base.rglob("*")):
            if path.is_file() and path != base/"SHA256SUMS.txt":
                stream.write(f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(base).as_posix()}\n")
    print("VIEW",base/"index.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    render(parser.parse_args().run)

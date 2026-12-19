"""Image-space only. Offline proposals and SAM 2 point prompts never certify a label.

Pixel boxes are inclusive XYXY. The SAM 2 setup and point conventions follow
exp/probe-annotation@18aa016c, annotate/predict.py. A result is always a draft.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import threading
import time
import urllib.request
from urllib.parse import urlsplit
from uuid import uuid4

import numpy as np
from PIL import Image, ImageFilter

PROBE = Path(r"D:\大创\3d\MicroCleaningVision\experiments\probe_annotation")
CHECKPOINT = "sam2.1_hiera_tiny.pt"
SHA = "7402e0d864fa82708a20fbd15bc84245c2f26dff0eb43a4b5b93452deb34be69"
CONFIG = "configs/sam2.1/sam2.1_hiera_t.yaml"
CLASSES = (0, 1, 2, 255)
PROMPT_VERSION = "resin-v1"
PROMPT = """这是微纳 3D 打印件的显微照片。先辨认可保护的已固化几何结构 (cls=0)，
再找附着于沟槽或边缘的疑似未固化树脂团 (cls=1)。规则边缘、阴影或反光不能直接当作残胶。
不确定时跳过，不要臆测位置。仅返回 JSON 对象 {"objects":[{"cls":1,"box":[x1,y1,x2,y2],
"point":[x,y]}]}。原点在左上，坐标为原图整数像素，两端包含。point 必须在框内且实际
落在目标内部，不要机械取框中心。允许只提供 box 或只提供 point。最多 32 个对象，无目标返回空数组。"""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _check_point(x, y, w, h):
    if type(x) is not int or type(y) is not int or not (0 <= x < w and 0 <= y < h):
        raise ValueError("提示点超出原图或不是整数像素")


def _points(points, w, h):
    if not isinstance(points, list) or not 1 <= len(points) <= 128:
        raise ValueError("请提供 1–128 个点")
    for p in points:
        if not isinstance(p, list) or len(p) != 3 or type(p[2]) is not int or p[2] not in (0, 1):
            raise ValueError("点须为 [x, y, 1 或 0]")
        _check_point(p[0], p[1], w, h)
    if not any(p[2] for p in points):
        raise ValueError("至少需要一个正点")


def parse_proposals(text, w, h):
    """Reject the whole reply on schema failure; never infer missing coordinates."""
    data = json.loads(text)
    objects = data.get("objects") if isinstance(data, dict) else None
    if not isinstance(objects, list) or len(objects) > 32:
        raise ValueError("模型必须返回最多 32 个 objects")
    proposals = []
    for obj in objects:
        if not isinstance(obj, dict) or type(obj.get("cls")) is not int or obj["cls"] not in (0, 1):
            raise ValueError("大模型候选类别只能为 0 或 1")
        box, point = obj.get("box"), obj.get("point")
        if box is None and point is None:
            raise ValueError("候选缺失框和内部点")
        if box is not None:
            if not isinstance(box, list) or len(box) != 4:
                raise ValueError("框必须为四个整数像素")
            x1, y1, x2, y2 = box
            _check_point(x1, y1, w, h)
            _check_point(x2, y2, w, h)
            if x2 <= x1 or y2 <= y1:
                raise ValueError("候选框方向或面积无效")
        if point is not None:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError("内部点必须为两个整数像素")
            x, y = point
            _check_point(x, y, w, h)
            if box is not None and not (x1 <= x <= x2 and y1 <= y <= y2):
                raise ValueError("候选点在框外")
        proposals.append({"cls": obj["cls"], "box": box, "point": point})
    return proposals


def local_proposals(image):
    """Local contrast on a bounded preview, no material or physical inference."""
    small = image.convert("L")
    small.thumbnail((800, 800), Image.Resampling.LANCZOS)
    w, h = small.size
    if min(w, h) < 16:
        return []
    gray = np.asarray(small, dtype=np.float32)
    dark = np.asarray(small.filter(ImageFilter.BoxBlur(11)), dtype=np.float32) - gray
    cutoff = max(24.0, float(np.percentile(dark, 97)))
    selected = (dark >= cutoff) & (gray < np.median(gray) - 22)
    # Suppress hairline outlines. Dilate surviving interiors to reconnect speckles.
    binary = Image.fromarray(selected.astype(np.uint8) * 255)
    cores = binary.filter(ImageFilter.MinFilter(5))
    active = np.asarray(cores.filter(ImageFilter.MaxFilter(5))) > 0
    interior = np.asarray(cores) > 0
    sx, sy = image.width / w, image.height / h
    ranked = []
    for y, x in zip(*np.nonzero(active)):
        x, y = int(x), int(y)
        if not active[y, x]:
            continue
        stack = [(x, y)]
        active[y, x] = False
        pixels = []
        while stack:
            u, v = stack.pop()
            pixels.append((u, v))
            for j in range(max(0, v - 1), min(h, v + 2)):
                for i in range(max(0, u - 1), min(w, u + 2)):
                    if active[j, i]:
                        active[j, i] = False
                        stack.append((i, j))
        n = len(pixels)
        if not 50 <= n <= w * h * 0.025:
            continue
        xs, ys = zip(*pixels)
        l, r, t, b = min(xs), max(xs), min(ys), max(ys)
        rw, rh = r - l + 1, b - t + 1
        if min(rw, rh) < 6 or max(rw, rh) > 2.8 * min(rw, rh) or n < .40 * rw * rh:
            continue
        if l == 0 or t == 0 or r == w - 1 or b == h - 1:
            continue
        u, v = max(((i, j) for i, j in pixels if interior[j, i]), key=lambda p: dark[p[1], p[0]])
        margin = 3
        box = [max(0, int((l - margin) * sx)), max(0, int((t - margin) * sy)),
               min(image.width - 1, math.ceil((r + margin + 1) * sx) - 1),
               min(image.height - 1, math.ceil((b + margin + 1) * sy) - 1)]
        point = [int((u + .5) * sx), int((v + .5) * sy)]
        ranked.append((float(dark[v, u]) * math.sqrt(n), {"cls": 1, "box": box, "point": point}))
    return [p for _, p in sorted(ranked, key=lambda item: -item[0])]


def _png(mask):
    out = io.BytesIO()
    Image.fromarray(mask.astype(np.uint8) * 255).save(out, format="PNG", compress_level=2)
    return base64.b64encode(out.getvalue()).decode("ascii")


def _pick(masks, scores, points, box):
    """Keep prompt-consistent masks, reject gross spills without editing the mask."""
    candidates = []
    for mask, score in zip(masks, scores):
        mask = np.asarray(mask, dtype=bool)
        if not math.isfinite(float(score)) or any(bool(mask[y, x]) != bool(t) for x, y, t in points):
            continue
        size = int(mask.sum())
        if not size:
            continue
        if box:
            x1, y1, x2, y2 = box
            overlap = int(mask[y1:y2 + 1, x1:x2 + 1].sum())
            if overlap < .65 * size or size > 2 * (x2 - x1 + 1) * (y2 - y1 + 1):
                continue
        candidates.append((float(score), mask))
    if not candidates:
        raise ValueError("轮廓未满足点或框约束，请修正提示点")
    score, mask = max(candidates, key=lambda c: c[0])
    ys, xs = np.nonzero(mask)
    extent = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    return {"box": extent, "mask": _png(mask)}, score


class _SAM:
    def __init__(self):
        self.path = Path(os.getenv("MCV_SAM_ROOT") or PROBE) / "weights" / CHECKPOINT
        self.predictor = None
        self.encoded = None

    def available(self):
        return self.path.is_file() and all(importlib.util.find_spec(pkg) is not None for pkg in ("torch", "sam2"))

    def _load(self):
        if not self.available():
            raise RuntimeError("未找到 SAM 2 依赖或权重")
        with self.path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
                raise RuntimeError("SAM 2 权重校验失败")
        import torch
        from sam2.build_sam import build_sam2
        from sam2.sam2_image_predictor import SAM2ImagePredictor
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA 不可用")
        torch.set_num_threads(4)
        model = build_sam2(CONFIG, str(self.path), device="cuda", mode="eval", apply_postprocessing=False)
        self.predictor = SAM2ImagePredictor(model, mask_threshold=0.0, max_hole_area=0, max_sprinkle_area=0)
        self.torch = torch

    def prepare(self, image, sha, meta):
        if self.predictor is None:
            start = time.perf_counter()
            self._load()
            self.torch.cuda.synchronize()
            meta["load_seconds"] = time.perf_counter() - start
        torch = self.torch
        meta.update(sam_checkpoint_sha256=SHA, sam_checkpoint=CHECKPOINT, torch_version=str(torch.__version__))
        if self.encoded == sha:
            meta["encode_seconds"] = 0.0
            return
        self.encoded = None
        start = time.perf_counter()
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            self.predictor.set_image(np.array(image, copy=True))
        torch.cuda.synchronize()
        self.encoded = sha
        meta["encode_seconds"] = time.perf_counter() - start

    def predict(self, points, box):
        torch = self.torch
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            masks, scores, _ = self.predictor.predict(
                point_coords=np.array([p[:2] for p in points], dtype=np.float32),
                point_labels=np.array([p[2] for p in points], dtype=np.int32),
                box=None if box is None else np.array(box, dtype=np.float32),
                multimask_output=True, normalize_coords=True)
        return _pick(masks, scores, points, box)


def _read(path):
    raw = Path(path).read_bytes()
    with Image.open(io.BytesIO(raw)) as opened:
        if opened.width * opened.height > 25_000_000:
            raise ValueError("原图尺寸超出处理上限")
        return opened.convert("RGB"), _sha(raw)


def _meta(sha, method):
    return {"method": method, "image_sha256": sha, "warnings": [], "source": "model",
            "status": "draft", "human_verified": False, "test_ground_truth_allowed": False}


def _result(instances, meta, start):
    meta["seconds"] = round(time.perf_counter() - start, 5)
    return {"instances": instances, "provenance": meta}


class Pipeline:
    def __init__(self, cache_dir: Path):
        self.cache = Path(cache_dir)
        self.sam = _SAM()
        self.lock = threading.RLock()

    def capabilities(self):
        return {"sam": self.sam.available(), "llm": bool(_settings())}

    def segment(self, image_path: Path, points: list[list[int]], cls: int) -> dict:
        start = time.perf_counter()
        if type(cls) is not int or cls not in CLASSES:
            raise ValueError("无效类别")
        image, sha = _read(image_path)
        _points(points, *image.size)
        meta = _meta(sha, "人工点选 · SAM 2")
        meta.update(points=points, cls=cls)
        with self.lock:
            self.sam.prepare(image, sha, meta)
            instance, score = self.sam.predict(points, None)
        meta["sam_internal_score"] = score
        instance.update(id="P" + uuid4().hex[:10], cls=cls, origin="point_sam")
        return _result([instance], meta, start)

    def process(self, image_path: Path, mode: str = "local") -> dict:
        start = time.perf_counter()
        if mode not in ("local", "v2", "v2.1", "llm"):
            raise ValueError("处理方式无效")
        image, sha = _read(image_path)
        meta = _meta(sha, "本地暗区候选" if mode != "llm" else "多模态模型定位")
        meta["mode"] = mode
        if mode != "llm":
            proposals = local_proposals(image)
            meta["heuristic_version"] = "local-dark-v1.1"
            if mode in ("v2", "v2.1"):
                from regional import propose
                proposals = propose(image, proposals)
                meta["method"] = "多尺度暗区候选 " + mode.upper()
                meta["heuristic_version"] = "local-regions-" + mode
                meta["warnings"].append("面积大不代表未固化，结构边缘、反光和阴影需人工复查。")
            if len(proposals) > 512:
                raise ValueError("候选超出 512 个实例的存储容量，请拆图检查。未截断或写入。")
            meta["warnings"].append("暗区可能是沟槽或阴影，请逐团核对类别与边界。")
        else:
            with self.lock:
                proposals = _llm(image, sha, self.cache, meta)
        meta["proposals"] = proposals
        meta["locate_seconds"] = time.perf_counter() - start
        if not proposals:
            meta["warnings"].append("没有候选，请人工检查，不能据此判定无残胶。")
            return _result([], meta, start)
        instances = []
        masks = 0
        with self.lock:
            ready = False
            if any(p["point"] is not None for p in proposals):
                try:
                    self.sam.prepare(image, sha, meta)
                    ready = True
                except Exception as e:
                    meta["warnings"].append(f"SAM 2 暂不可用，保留有效框（{type(e).__name__}）")
            for k, p in enumerate(proposals, 1):
                idx = f"A{k:02d}"
                box, point = p["box"], p["point"]
                item = {"id": idx, "cls": p["cls"], "origin": mode + "_box", "box": box}
                if ready and point is not None:
                    decoded = time.perf_counter()
                    try:
                        if mode == "v2.1" and p.get("kind") == "region":
                            from regional import choose
                            result, score = choose(self.sam, p, image.size)
                        else:
                            result, score = self.sam.predict([[*point, 1]], box)
                        item.update(**result, origin=mode + "_sam")
                        p["sam_internal_score"] = score
                        masks += 1
                    except Exception as e:
                        if p.get("choice") == "review_box":
                            meta["warnings"].append(f"{idx} 结构附近或轮廓不稳定，仅框待查。")
                        else:
                            meta["warnings"].append(f"{idx} 分割失败或超出提示范围（{type(e).__name__}）")
                    p["decode_seconds"] = time.perf_counter() - decoded
                if item["box"] is not None:
                    instances.append(item)
                else:
                    meta["warnings"].append(f"{idx} 只有点且分割失败，待人工处理。")
        if mode == "v2.1":
            from regional import deduplicate
            instances, meta["duplicates"] = deduplicate(instances)
            masks = sum("mask" in item for item in instances)
        if masks:
            meta["method"] += " + SAM 2"
        if len(instances) > masks:
            meta["warnings"].append(f"其中 {len(instances) - masks} 个仅有框，需补全轮廓。")
            if not masks:
                meta["method"] += "（仅框）"
        meta.update(box_only=len(instances) - masks, mask_count=masks)
        return _result(instances, meta, start)


def _settings():
    if os.getenv("MCV_ALLOW_IMAGE_UPLOAD") != "1":
        return None
    url = os.getenv("MCV_LLM_URL", "").strip()
    model = os.getenv("MCV_LLM_MODEL", "").strip()
    key = os.getenv("MCV_LLM_API_KEY", "").strip()
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment or not model or not key):
        return None
    return url, model, key


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("不允许重定向上传")


def _request(url, model, key, prompt, image):
    # Re-encode just the pixels. Never transmit the original EXIF, paths or metadata.
    pixels = io.BytesIO()
    clean = Image.fromarray(np.asarray(image))
    clean.save(pixels, format="PNG")
    data_uri = "data:image/png;base64," + base64.b64encode(pixels.getvalue()).decode("ascii")
    body = {"model": model, "messages": [{"role": "user", "content": [
        {"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": data_uri}}]}]}
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.build_opener(_NoRedirect).open(request, timeout=60) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("服务返回内容超限")
    return raw


def _llm(image, sha, cache, meta):
    settings = _settings()
    if not settings:
        raise ValueError("图像外发未启用，或未配置 HTTPS 接口、模型与密钥")
    url, model, key = settings
    prompt = PROMPT + f"\n原图宽 {image.width} 高 {image.height}，x < {image.width}，y < {image.height}。"
    spec = {"image_sha256": sha, "prompt_version": PROMPT_VERSION, "prompt_sha256": _sha(prompt.encode()),
            "model": model, "endpoint_sha256": _sha(url.encode())}
    digest = _sha(json.dumps(spec, sort_keys=True).encode())
    folder = cache / "llm" / digest
    folder.mkdir(parents=True, exist_ok=True)
    response = folder / "response.bin"
    intent = folder / "request.json"
    meta.update(spec, request_id=digest, response_cached=response.is_file())
    if not response.is_file():
        try:
            with intent.open("x", encoding="utf-8") as f:
                json.dump({**spec, "started_unix": time.time(), "prompt": prompt}, f, ensure_ascii=False)
        except FileExistsError:
            raise RuntimeError(f"调用状态未确认，禁止重复扣费。请核对请求 {digest[:12]}") from None
        try:
            raw = _request(url, model, key, prompt, image)
            if key.encode() in raw:
                raise ValueError("服务返回敏感字段")
            tmp = folder / "response.partial"
            tmp.write_bytes(raw)
            tmp.replace(response)
        except Exception as exc:
            (folder / "failure.json").write_text(json.dumps({"error": type(exc).__name__}), encoding="utf-8")
            raise RuntimeError(f"调用未确认，已暂停自动重试。请核对请求 {digest[:12]}") from None
    raw = response.read_bytes()
    meta["response_sha256"] = _sha(raw)
    try:
        text = json.loads(raw)["choices"][0]["message"]["content"]
        return parse_proposals(text, *image.size)
    except (KeyError, TypeError, ValueError, IndexError, RecursionError):
        (folder / "invalid.json").write_text(json.dumps({"error": "invalid_response", "sha256": _sha(raw)}),
                                             encoding="utf-8")
        raise ValueError(f"模型返回或坐标无效，该图已跳过。记录 {digest[:12]}") from None

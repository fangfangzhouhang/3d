"""Offline Ultralytics loader check on a synthetic export. No models or training."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import math
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch


def require(condition, error):
    if not condition:
        raise ValueError(error)


def truth(label):
    classes = []
    for row in label.read_text(encoding="utf-8").splitlines():
        if not row.strip():
            continue
        fields = row.split()
        require(len(fields) >= 7 and len(fields) % 2 == 1, "expected a polygon, not a bounding box")
        require(fields[0] in ("0", "1"), "invalid class")
        xy = [float(x) for x in fields[1:]]
        require(all(math.isfinite(x) and 0 <= x <= 1 for x in xy), "invalid normalized coordinates")
        require(len(set(zip(xy[::2], xy[1::2]))) >= 3, "degenerate polygon")
        classes.append(int(fields[0]))
    return Counter(classes)


def validate(path, runtime):
    # Configure before importing the loader. The package creates its own settings.
    for key in ("YOLO_CONFIG_DIR", "TORCH_HOME", "MPLCONFIGDIR", "XDG_CACHE_HOME", "HOME", "USERPROFILE"):
        os.environ[key] = runtime
    os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", YOLO_VERBOSE="false",
                      CUDA_VISIBLE_DEVICES="-1", MPLBACKEND="Agg", OMP_NUM_THREADS="1")
    import ultralytics
    import torch
    from ultralytics.cfg import get_cfg
    from ultralytics.data import dataset as engine
    from ultralytics.data.utils import check_det_dataset

    torch.set_num_threads(1)
    data = check_det_dataset(str(path), autodownload=False)
    require(data["names"] == {0: "cured_structure", 1: "uncured_target"}, "unexpected class map")
    root = path.parent
    report = {"status": "PASS", "evidence": "synthetic", "ultralytics": str(ultralytics.__version__),
              "task": "segment", "mask_ratio": 1, "overlap_mask": False, "training_started": False}
    hyp = get_cfg(overrides={"mask_ratio": 1, "overlap_mask": False})
    for split in ("train", "val"):
        images = (root / "images" / split).resolve(strict=True)
        labels = (root / "labels" / split).resolve(strict=True)
        require(Path(data[split]).resolve(strict=True) == images and images.is_relative_to(root)
                and labels.is_relative_to(root), "split is outside the supplied package")
        expected = {f.resolve(): truth(labels / (f.stem + ".txt")) for f in images.iterdir()
                    if f.suffix.lower() in {".png", ".jpg", ".jpeg"}}
        require(expected and len(list(labels.glob("*.txt"))) == len(expected), "image/label count mismatch")
        # Force a fresh parse without creating .cache files in the supplied export.
        save_cache = engine.save_dataset_cache_file

        def save_temp_cache(prefix, path, record, version):
            return save_cache(prefix, Path(runtime) / path.name, record, version)

        with patch.object(engine, "load_dataset_cache_file", side_effect=FileNotFoundError), \
                patch.object(engine, "save_dataset_cache_file", side_effect=save_temp_cache):
            dataset = engine.YOLODataset(img_path=str(images), data=data, task="segment",
                                         imgsz=640, augment=False, cache=False, hyp=hyp)
        require(len(expected) == len(dataset) and set(map(Path, dataset.im_files)) == set(expected),
                "the loader skipped one or more files")
        rows = Counter()
        masks = 0
        for index, name in enumerate(dataset.im_files):
            sample = dataset[index]
            image, mask = sample["img"], sample["masks"]
            cls = Counter(sample["cls"].reshape(-1).tolist())
            require(cls == expected[Path(name)], "the loader dropped labels or changed classes")
            n = sum(cls.values())
            require(image.ndim == 3 and image.numel() > 0 and mask.shape == (n, *image.shape[-2:]),
                    "expected one native-scale instance mask per annotation")
            require(sample["bboxes"].shape == (n, 4), "incorrect label dimensions")
            if n:
                require(bool((mask.flatten(1).sum(1) > 0).all()), "empty rasterized mask")
            masks += n
            rows.update(cls)
        require(masks > 0, "use a positive synthetic fixture in each split for this test")
        report[split] = {"images": len(dataset), "masks": masks, "class_counts": dict(sorted(rows.items())),
                         "skipped_images": 0, "image_shape": list(image.shape), "mask_hw": list(mask.shape[-2:])}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_yaml", type=Path, help="data.yaml in a disposable synthetic export")
    args = parser.parse_args()
    source = args.data_yaml.resolve(strict=True)
    require(source.name == "data.yaml", "expected the export's data.yaml")
    output = io.StringIO()
    try:
        with TemporaryDirectory(prefix="mcv-loader-") as runtime, redirect_stdout(output), redirect_stderr(output):
            result = validate(source, runtime)
    except Exception:
        print(output.getvalue()[-1200:], file=sys.stderr)
        raise
    print(json.dumps(result, ensure_ascii=False))

"""Read the original two probe drafts and test v2 assembly in an isolated folder."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np
from PIL import Image

from store import Store


def verify(probe):
    classes = dict(residue=1, structure=0, substrate=2, ignore=255)
    totals = dict.fromkeys(classes, 0)
    with tempfile.TemporaryDirectory(prefix="mcv-review-test-") as tmp:
        tmp = Path(tmp)
        legacy = tmp / "import"
        for name in ("树脂", "塑料"):
            (legacy / name).mkdir(parents=True)
        data = Store(tmp / "test-set")
        areas = []
        for name in ("realpart_img1", "realpart_img2"):
            folder = probe / "dataset" / "seed_v0" / name
            source = probe / "inputs" / (name + ".jpg")
            key = hashlib.sha256(source.read_bytes()).hexdigest()
            session = json.loads((folder / "session.json").read_text(encoding="utf-8-sig"))
            if key != session["image_sha256"]:
                raise ValueError("seed input mismatch")
            shutil.copyfile(source, legacy / "树脂" / source.name)
            report = data.ingest(tmp, legacy)
            if report["errors"]:
                raise ValueError(report["errors"])
            instances = []
            for obj in json.loads((folder / "instances.json").read_text(encoding="utf-8-sig")):
                mask = (folder / obj["mask"]).resolve()
                if not mask.is_relative_to((folder / "masks").resolve()):
                    raise ValueError("unexpected seed path")
                raw = mask.read_bytes()
                if hashlib.sha256(raw).hexdigest() != obj["mask_sha256"]:
                    raise ValueError("seed mask mismatch")
                totals[obj["label"]] += 1
                instances.append(dict(id=str(obj["id"]), cls=classes[obj["label"]],
                                      origin="seed_v0", mask=base64.b64encode(raw).decode("ascii")))
            data.save(key, 0, "process", instances, provenance={"method": "seed_v0"})
            audit = data.audit(key)
            if audit["status"] != "draft" or audit["human_verified"]:
                raise ValueError("seed status changed")
            version = data._read()["images"][key]["version_dir"]
            with Image.open(data.history / key / version / "label.png") as im:
                areas.append(int((np.asarray(im) == 1).sum()))
            if hashlib.sha256(source.read_bytes()).hexdigest() != key:
                raise ValueError("original changed")
    if totals != dict(residue=2, structure=8, substrate=0, ignore=11) or areas != [0, 851]:
        raise ValueError((totals, areas))
    return dict(instances=totals, uncured_pixels=areas, status="draft", human_verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", type=Path, required=True)
    print(json.dumps(verify(parser.parse_args().probe)))

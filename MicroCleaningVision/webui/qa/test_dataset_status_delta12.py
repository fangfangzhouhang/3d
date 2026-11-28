"""Delta 12 additive dataset status fields, using a real loopback HTTP server."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from demo.run_package import canonical_zip
from demo.web_bridge import Bridge, Server


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWQAAAABJRU5ErkJggg==")
DEFAULT_DEST = r"D:\ShareCache\孙佳俊\数据集\触摸屏"
STATUS_ADDITIONS = {"zip_bytes", "file_count", "dest_label"}


class DatasetStatusTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="mcv_dataset_status_")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        environment = patch.dict(os.environ, {"MCV_DATA_DIR": str(self.root / "data")})
        environment.start()
        self.addCleanup(environment.stop)
        self.bridge = Bridge(self.root / "bridge", config_path=self.root / "kiosk.json")
        self.addCleanup(self.bridge.close)
        report = dict(mode="mock", targets=[dict(id="T1", latest=dict(rate=75))], rounds=[])
        self.row = self.bridge.dataset.create(report, {"panorama_before": PNG, "panorama_after": PNG})
        self.run = self.row["run_id"]
        self.server = Server(("127.0.0.1", 0), self.bridge)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def http(self, path, data=None, *, token=True):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-MCV-Token"] = self.bridge.token
        request = Request(self.base + path, headers=headers,
            data=None if data is None else json.dumps(data).encode("utf-8"))
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 200)
            return json.load(response)

    def status(self):
        return self.http("/api/dataset/status?run_id=" + self.run)

    def test_status_defaults_types_and_package_sources_without_index_mutation(self):
        with patch.dict(os.environ):
            os.environ.pop("MCV_DATASET_DEST_LABEL", None)
            before = self.bridge.dataset.index_path.read_bytes()
            result = self.status()
        self.assertEqual(set(result), set(self.row) | STATUS_ADDITIONS)
        self.assertEqual({key: result[key] for key in self.row}, self.row)
        self.assertIs(type(result["zip_bytes"]), int)
        self.assertIs(type(result["file_count"]), int)
        self.assertIs(type(result["dest_label"]), str)
        self.assertEqual(result["dest_label"], DEFAULT_DEST)
        folder = self.bridge.dataset.runs / self.run
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(any(item["bytes"] is None for item in manifest["files"]))
        self.assertEqual(result["file_count"], len(manifest["files"]))
        self.assertEqual(result["zip_bytes"], len(canonical_zip(folder)))
        self.assertGreater(result["zip_bytes"], 0)
        self.assertEqual(self.bridge.dataset.index_path.read_bytes(), before)

    def test_destination_environment_override_is_literal_even_when_empty(self):
        for label in ("E:\\游戏本\\接收目录\\", "", "  自定义显示名  "):
            with self.subTest(label=label), patch.dict(os.environ, {"MCV_DATASET_DEST_LABEL": label}):
                self.assertEqual(self.status()["dest_label"], label)

    def test_status_additions_leave_request_list_download_and_ack_contracts_intact(self):
        queued = self.http("/api/dataset/request-upload", dict(run_id=self.run))
        self.assertEqual(set(queued), set(self.row))
        self.assertEqual(queued["state"], "queued")
        status = self.status()
        self.assertEqual({key: status[key] for key in queued}, queued)
        packages = self.http("/api/dataset/packages")
        self.assertEqual(packages, [dict(run_id=self.run, zip_bytes=status["zip_bytes"], zip_sha256=queued["zip_sha256"])])
        with urlopen(self.base + "/api/dataset/package/" + self.run, timeout=5) as response:
            self.assertEqual(response.headers.get_content_type(), "application/zip")
            self.assertEqual(len(response.read()), status["zip_bytes"])
        remote = "E:\\游戏本\\实收\\" + self.run + "  "
        uploaded = self.http("/api/dataset/ack", dict(run_id=self.run, zip_sha256=queued["zip_sha256"], remote_path=remote))
        self.assertEqual(set(uploaded), set(self.row))
        self.assertEqual(uploaded["state"], "uploaded")
        final = self.status()
        self.assertEqual({key: final[key] for key in uploaded}, uploaded)
        self.assertEqual(final["remote_path"], remote)
        self.assertEqual(final["zip_bytes"], status["zip_bytes"])
        self.assertEqual(final["file_count"], status["file_count"])
        self.assertEqual(self.http("/api/dataset/packages"), [])

    def test_existing_validation_and_token_status_codes_are_preserved(self):
        checks = (
            ("/api/dataset/status", None, True, 400, "INVALID_FIELDS"),
            ("/api/dataset/status?run_id=" + self.run + "&run_id=" + self.run, None, True, 400, "INVALID_FIELDS"),
            ("/api/dataset/status?run_id=missing", None, True, 404, "PACKAGE_NOT_FOUND"),
            ("/api/dataset/request-upload", dict(run_id=self.run), False, 403, "TOKEN_DENIED"),
        )
        for path, body, token, code, error in checks:
            with self.subTest(path=path), self.assertRaises(HTTPError) as refused:
                self.http(path, body, token=token)
            self.assertEqual(refused.exception.code, code)
            self.assertEqual(json.load(refused.exception)["error"], error)
        self.assertEqual(self.bridge.dataset.status(self.run), self.row)


if __name__ == "__main__":
    unittest.main(verbosity=2)

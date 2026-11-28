"""Stdlib puller failure/identity tests; real bridge roundtrip is separate QA."""
from http.client import IncompleteRead
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


PROJECT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT / "tools/dataset_pull.py"
spec = importlib.util.spec_from_file_location("dataset_pull_delta11", SCRIPT)
puller = importlib.util.module_from_spec(spec)
spec.loader.exec_module(puller)


class FixtureClient:
    def __init__(self, packages):
        self.packages = packages
        self.downloads = []
        self.acks = []
        self.fail_ack_once = False

    def request(self, path, payload=None):
        if path == "/api/dataset/packages":
            return json.dumps([item[0] for item in self.packages.values()]).encode()
        run_id = path.rsplit("/", 1)[-1]
        self.downloads.append(run_id)
        return self.packages[run_id][1]

    def ack(self, run_id, digest, destination):
        self.acks.append((run_id, digest, destination))
        if self.fail_ack_once:
            self.fail_ack_once = False
            raise puller.PackageError("fixture lost ack response")
        del self.packages[run_id]


class PullTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mcv_delta11_pull_")
        self.root = Path(self.temp.name)
        self.dest = self.root / "dataset"
        self.dest.mkdir()
        self.results = []

    def tearDown(self):
        self.temp.cleanup()

    def package(self, run_id="run_001"):
        folder = self.root / ("source-" + run_id)
        (folder / "images").mkdir(parents=True)
        (folder / "focus").mkdir()
        (folder / "images/panorama_before.png").write_bytes(b"same-run-png-fixture")
        (folder / "focus/focus_index.json").write_bytes(b'{"T1":{"mode":"single","z_focus_mm":null,"clarity_score":null}}')
        files = []
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                data = path.read_bytes()
                files.append({"path": path.relative_to(folder).as_posix(), "sha256": puller.sha256(data), "bytes": len(data)})
        files.append({"path": "images/T1_after.png", "sha256": None, "bytes": None})
        manifest = {"schema_version": 1, "run_id": run_id, "created_at": "2026-11-14T00:00:00+00:00",
                    "data_kind": "mock", "sample_id": None, "resin_batch": None,
                    "totals": {"rounds": 1, "overall_rate": 75}, "targets": [], "files": files}
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return self.pack(folder, run_id), folder

    def pack(self, folder, run_id):
        data = puller.canonical_zip(folder)
        return ({"run_id": run_id, "zip_bytes": len(data), "zip_sha256": puller.sha256(data)}, data)

    def test_download_verifies_exact_tree_and_second_pull_has_no_duplicate(self):
        item, source = self.package()
        client = FixtureClient({"run_001": item})
        self.assertEqual(puller.pull(client, self.dest, self.results.append), 0)
        final = self.dest / "run_001"
        self.assertEqual(puller.canonical_zip(final), puller.canonical_zip(source))
        self.assertEqual(client.downloads, ["run_001"])
        self.assertEqual(client.acks, [("run_001", item[0]["zip_sha256"], final)])
        self.assertEqual(puller.pull(client, self.dest, self.results.append), 0)
        self.assertEqual(list(self.dest.iterdir()), [final])
        self.assertEqual(len(client.downloads), 1)
        self.assertEqual(len(self.results), 1)

    def test_existing_identical_package_is_acked_without_download(self):
        item, source = self.package()
        shutil.copytree(source, self.dest / "run_001")
        client = FixtureClient({"run_001": item})
        self.assertEqual(puller.pull(client, self.dest, self.results.append), 0)
        self.assertEqual(client.downloads, [])
        self.assertEqual(len(client.acks), 1)
        self.assertEqual(json.loads(self.results[0])["result"], "already_present_acked")

    def test_ack_failure_preserves_published_data_and_retry_skips_download(self):
        item, _ = self.package()
        client = FixtureClient({"run_001": item})
        client.fail_ack_once = True
        self.assertEqual(puller.pull(client, self.dest, self.results.append), 1)
        self.assertTrue((self.dest / "run_001/manifest.json").is_file())
        self.assertEqual(puller.pull(client, self.dest, self.results.append), 0)
        self.assertEqual(client.downloads, ["run_001"])
        self.assertEqual(len(client.acks), 2)

    def test_sha_failure_has_no_ack_and_other_packages_continue(self):
        first, _ = self.package("bad")
        second, _ = self.package("good")
        bad = (dict(first[0], zip_sha256="0" * 64), first[1])
        client = FixtureClient({"bad": bad, "good": second})
        self.assertEqual(puller.pull(client, self.dest, self.results.append), 1)
        self.assertFalse((self.dest / "bad").exists())
        self.assertTrue((self.dest / "good").is_dir())
        self.assertEqual([item[0] for item in client.acks], ["good"])
        self.assertEqual([json.loads(line)["result"] for line in self.results], ["failed", "downloaded_verified_acked"])

    def test_partial_http_response_does_not_abort_other_packages(self):
        first, _ = self.package("bad")
        second, _ = self.package("good")
        client = FixtureClient({"bad": first, "good": second})
        request = client.request

        def fail_first(path, payload=None):
            if path.endswith("/bad"):
                raise IncompleteRead(b"partial", 100)
            return request(path, payload)

        client.request = fail_first
        self.assertEqual(puller.pull(client, self.dest, self.results.append), 1)
        self.assertEqual([item[0] for item in client.acks], ["good"])
        self.assertEqual(len(self.results), 2)

    def test_manifest_mismatch_missing_extra_wrong_size_and_null_slot_rejected(self):
        for change in ("missing", "extra", "hash", "size", "null"):
            with self.subTest(change=change):
                run_id = "run_" + change
                _, source = self.package(run_id)
                manifest_path = source / "manifest.json"
                manifest = json.loads(manifest_path.read_bytes())
                if change == "missing":
                    (source / "images/panorama_before.png").unlink()
                elif change == "extra":
                    (source / "images/unlisted.png").write_bytes(b"unlisted")
                elif change == "hash":
                    manifest["files"][0]["sha256"] = "0" * 64
                elif change == "size":
                    manifest["files"][0]["bytes"] += 1
                else:
                    (source / "images/T1_after.png").write_bytes(b"must be missing")
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                client = FixtureClient({run_id: self.pack(source, run_id)})
                self.assertEqual(puller.pull(client, self.dest, self.results.append), 1)
                self.assertEqual(client.acks, [])
                self.assertFalse((self.dest / run_id).exists())
                self.assertFalse((self.dest / (".tmp-" + run_id)).exists())

    def test_zip_path_attacks_duplicates_symlinks_rejected_without_escape(self):
        item, _ = self.package()
        for name, mode in (("../escape.txt", 0o100644), ("/absolute.txt", 0o100644),
                           ("C:/escape.txt", 0o100644), ("images\\escape.txt", 0o100644),
                           ("manifest.json", 0o100644), ("images/link", stat.S_IFLNK | 0o777),
                           ("IMAGES/", 0o40755)):
            with self.subTest(name=name):
                data = io.BytesIO(item[1])
                with zipfile.ZipFile(data, "a") as archive:
                    info = zipfile.ZipInfo(name)
                    info.create_system = 3
                    info.external_attr = mode << 16
                    with self.assertWarns(UserWarning) if name == "manifest.json" else _NoWarning():
                        archive.writestr(info, b"attack")
                body = data.getvalue()
                client = FixtureClient({"run_001": ({"run_id": "run_001", "zip_bytes": len(body), "zip_sha256": puller.sha256(body)}, body)})
                self.assertEqual(puller.pull(client, self.dest, self.results.append), 1)
                self.assertEqual(client.acks, [])
                self.assertFalse((self.root / "escape.txt").exists())
                self.assertEqual(list(self.dest.iterdir()), [])

    def test_existing_different_manifest_or_file_is_never_overwritten_or_acked(self):
        item, source = self.package()
        final = self.dest / "run_001"
        shutil.copytree(source, final)
        manifest = final / "manifest.json"
        manifest.write_bytes(manifest.read_bytes() + b"\n")
        before = manifest.read_bytes()
        client = FixtureClient({"run_001": item})
        self.assertEqual(puller.pull(client, self.dest, self.results.append), 1)
        self.assertEqual(manifest.read_bytes(), before)
        self.assertEqual(client.downloads, [])
        self.assertEqual(client.acks, [])

    def test_existing_temporary_directory_is_preserved(self):
        item, _ = self.package()
        temporary = self.dest / ".tmp-run_001"
        temporary.mkdir()
        sentinel = temporary / "operator-data.txt"
        sentinel.write_text("keep", encoding="utf-8")
        client = FixtureClient({"run_001": item})
        self.assertEqual(puller.pull(client, self.dest, self.results.append), 1)
        self.assertEqual(sentinel.read_text(), "keep")
        self.assertEqual(client.acks, [])

    def test_missing_dest_is_cli_error_and_environment_dest_is_used(self):
        env = dict(os.environ)
        env.pop("MCV_DATASET_DIR", None)
        result = subprocess.run([sys.executable, str(SCRIPT), "--bridge", "http://127.0.0.1:1"],
                                env=env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"MCV_DATASET_DIR", result.stderr)
        client = FixtureClient({})
        with patch.dict(os.environ, {"MCV_DATASET_DIR": str(self.dest)}), patch.object(puller, "BridgeClient", return_value=client):
            self.assertEqual(puller.main(["--bridge", "http://127.0.0.1:1", "--once"]), 0)

    def test_canonical_zip_fixed_metadata_unicode_and_directory_order(self):
        _, source = self.package()
        extra = source / "focus/帧"
        extra.mkdir()
        (extra / "帧.png").write_bytes(b"fixture")
        first = puller.canonical_zip(source)
        for path in source.rglob("*"):
            os.utime(path, (1800000000, 1800000000))
        self.assertEqual(first, puller.canonical_zip(source))
        with zipfile.ZipFile(io.BytesIO(first)) as archive:
            self.assertEqual(archive.namelist(), sorted(archive.namelist()))
            for info in archive.infolist():
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(info.compress_type, zipfile.ZIP_STORED)
                self.assertEqual(info.create_system, 3)
                self.assertEqual(info.external_attr, (0o40755 << 16) | 0x10 if info.is_dir() else 0o100644 << 16)

    def test_invalid_run_ids_are_one_failure_line_and_do_not_escape(self):
        for run_id in ("../x", "..", "x/y", "x\\y", "evil\nname", "CON"):
            with self.subTest(run_id=run_id):
                client = FixtureClient({"bad": ({"run_id": run_id, "zip_bytes": 1, "zip_sha256": "0" * 64}, b"x")})
                lines = []
                self.assertEqual(puller.pull(client, self.dest, lines.append), 1)
                self.assertEqual(len(lines), 1)
                self.assertEqual(len(lines[0].splitlines()), 1)
                self.assertEqual(client.downloads, [])
                self.assertEqual(client.acks, [])


class _NoWarning:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


if __name__ == "__main__":
    unittest.main(verbosity=2)

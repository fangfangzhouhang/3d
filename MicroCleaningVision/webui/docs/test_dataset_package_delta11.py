"""Delta 11 package, HTTP and real CLI round-trip evidence; all runs are Mock."""
from __future__ import annotations
import base64
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4
import zipfile

from demo.run_package import DatasetError, RunPackageStore, canonical_zip
from demo.web_bridge import Bridge, Server, VERSION

PROJECT = Path(__file__).resolve().parents[2]
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWQAAAABJRU5ErkJggg==')


def fixture(mode="mock"):
    target = dict(id="T1", shape="circle", area_before=12.5, latest=dict(rate=75), z_focus_mm=1.2, clarity_score=9.5)
    return dict(mode=mode, targets=[target], rounds=[dict(round=1, mean_rate=75,
        per_target=[dict(id="T1", area_after=3.125, rate=75, settings=dict(voltage_v=12, duration_s=.5, shots=1, offset_mm=dict(x=.1, y=-.2)))])])


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mcv_package_")
        self.addCleanup(self.temp.cleanup)
        self.store = RunPackageStore(self.temp.name)

    def make(self, report=None):
        return self.store.create(report or fixture(), {"panorama_before": PNG, "panorama_after": PNG})

    def manifest(self, row):
        return json.loads((self.store.runs / row["run_id"] / "manifest.json").read_text(encoding="utf-8"))

    def test_manifest_fields_and_hashes_and_missing_slots(self):
        row = self.make()
        manifest = self.manifest(row)
        self.assertEqual(set(manifest), {"schema_version", "run_id", "created_at", "data_kind", "sample_id", "resin_batch", "totals", "targets", "files"})
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["totals"], dict(rounds=1, overall_rate=75))
        target = manifest["targets"][0]
        self.assertEqual(set(target), {"target_id", "area_before_mm2", "z_focus_mm", "clarity_score", "rounds", "final_removal_rate"})
        self.assertEqual(target["rounds"][0], dict(round=1, voltage_v=12, duration_s=.5, shots=1, offset_mm=dict(x=.1,y=-.2), area_after_mm2=3.125, removal_rate=75))
        folder = self.store.runs / row["run_id"]
        for item in manifest["files"]:
            path = folder / item["path"]
            if item["sha256"] is None:
                self.assertIsNone(item["bytes"])
                self.assertFalse(path.exists())
            else:
                data = path.read_bytes()
                self.assertEqual((hashlib.sha256(data).hexdigest(), len(data)), (item["sha256"], item["bytes"]))
        actual = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
        self.assertEqual(actual, {"manifest.json"} | {item["path"] for item in manifest["files"] if item["sha256"]})
        self.assertEqual((folder / "images/panorama_before.png").read_bytes(), PNG)
        focus = json.loads((folder / "focus/focus_index.json").read_text(encoding="utf-8"))
        self.assertEqual(focus, [dict(target_id="T1", mode="single", z_focus_mm=1.2, clarity_score=9.5)])
        self.assertFalse(any(p.name in ("state.json", "index.json") for p in folder.rglob("*")))

    def test_mode_comes_from_bridge_and_unscaled_areas_stay_unknown(self):
        report = fixture("real")
        self.assertEqual(self.manifest(self.make(report))["data_kind"], "real")
        report = fixture()
        del report["targets"][0]["shape"]
        target = self.manifest(self.make(report))["targets"][0]
        self.assertIsNone(target["area_before_mm2"])
        self.assertIsNone(target["rounds"][0]["area_after_mm2"])

    def test_focus_stack_only_when_actual_frames_supplied(self):
        report = fixture()
        report["targets"][0]["focus_frames"] = [dict(image=PNG, z_mm=1.1, clarity=8), dict(image=PNG, z_mm=1.2, clarity=9.5)]
        row = self.make(report)
        folder = self.store.runs / row["run_id"]
        focus = json.loads((folder / "focus/focus_index.json").read_text(encoding="utf-8"))[0]
        self.assertEqual(focus, dict(target_id="T1", mode="stack", frames=[dict(file="focus/T1_0000.png",z_mm=1.1,clarity=8),dict(file="focus/T1_0001.png",z_mm=1.2,clarity=9.5)]))

    def test_state_machine_bad_ack_and_idempotent_restart(self):
        row = self.make()
        run = row["run_id"]
        self.assertEqual(self.store.packages(), [])
        with self.assertRaises(DatasetError) as refused:
            self.store.download(run)
        self.assertEqual(refused.exception.status, 409)
        queued = self.store.request_upload(run)
        self.assertEqual(self.store.request_upload(run), queued)
        with self.assertRaises(DatasetError) as refused:
            self.store.ack(run, "0"*64, "dest/run")
        self.assertEqual(refused.exception.status, 409)
        self.assertEqual(self.store.status(run), queued)
        uploaded = self.store.ack(run, row["zip_sha256"], "dest/run")
        self.assertEqual(uploaded["state"], "uploaded")
        self.assertEqual(self.store.request_upload(run), uploaded)
        self.assertEqual(self.store.ack(run, row["zip_sha256"], "different/path"), uploaded)
        self.assertEqual(RunPackageStore(self.temp.name).status(run), uploaded)
        self.assertEqual(self.store.packages(), [])

    def test_zip_determinism_including_changed_mtime(self):
        row = self.make()
        folder = self.store.runs / row["run_id"]
        a = canonical_zip(folder)
        for path in folder.rglob("*"):
            os.utime(path, (1234567890, 1234567890))
        b = canonical_zip(folder)
        self.assertEqual(a, b)
        self.assertEqual(hashlib.sha256(a).hexdigest(), row["zip_sha256"])
        with zipfile.ZipFile(io.BytesIO(a)) as archive:
            self.assertEqual(archive.namelist(), sorted(archive.namelist()))
            self.assertTrue(all(item.date_time == (1980,1,1,0,0,0) for item in archive.infolist()))

    def test_mutation_rejected_and_zero_images_never_published(self):
        with self.assertRaises(DatasetError) as refused:
            self.store.create(fixture(), {})
        self.assertEqual(refused.exception.code, "NO_RUN_IMAGES")
        self.assertEqual(list(self.store.runs.iterdir()), [])
        row = self.make()
        (self.store.runs / row["run_id"] / "report.json").write_text("tampered")
        with self.assertRaises(DatasetError) as refused:
            self.store.request_upload(row["run_id"])
        self.assertEqual(refused.exception.code, "PACKAGE_CHANGED")
        self.assertEqual(self.store.status(row["run_id"])["state"], "local")


class BridgeRoundTripTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mcv_round_trip_")
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {"MCV_DATA_DIR": str(self.root / "data")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.bridge = Bridge(self.root / "bridge", tick=.005, timeout=3, config_path=self.root / "kiosk.json")
        self.addCleanup(self.bridge.close)
        self.server = Server(("127.0.0.1",0), self.bridge)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def wait(self, predicate):
        until = time.monotonic()+15
        while time.monotonic() < until:
            state = self.bridge.snapshot()
            if predicate(state): return state
            time.sleep(.01)
        self.fail("Mock fixture did not settle")

    def send(self, action, args=None):
        return self.bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent=action, args=args or {}))

    def run_report(self, stopped=False):
        self.send("camera.open")
        self.send("detect")
        self.wait(lambda s:s["phase"] == "review" and not s["busy"])
        self.send("clean")
        pending = self.wait(lambda s:s["confirmation"])["confirmation"]
        self.send("confirm", dict(id=pending["id"],answer=True))
        self.wait(lambda s:s["phase"] == "recheck_decision" and not s["busy"])
        if stopped: self.send("stop")
        self.send("recheck.finish")
        return self.bridge.snapshot()["report"]

    def http(self, path, data=None, token=True):
        headers = {"Content-Type":"application/json"}
        if token: headers["X-MCV-Token"] = self.bridge.token
        request = Request(self.base+path, data=json.dumps(data).encode() if data is not None else None, headers=headers)
        with urlopen(request, timeout=15) as response:
            return json.load(response)

    def test_http_round_trip_real_pull_and_existing_destination_retry(self):
        report = self.run_report()
        run = report["run_id"]
        source = self.root / "data/runs" / run
        self.assertEqual((source / "images/panorama_before.svg").read_text(encoding="utf-8"), base64.b64decode(self.bridge.dataset_sources["panorama_before"].split(",",1)[1]).decode("utf-8"))
        self.assertNotEqual((source / "images/panorama_before.png").read_bytes(), (source / "images/panorama_after.png").read_bytes())
        self.assertEqual(self.http('/api/dataset/status?run_id='+run)["state"], "local")
        with self.assertRaises(HTTPError) as refused:
            self.http('/api/dataset/request-upload',dict(run_id=run),token=False)
        self.assertEqual(refused.exception.code, 403)
        queued = self.http('/api/dataset/request-upload',dict(run_id=run))
        self.assertEqual(queued["state"], "queued")
        item, = self.http('/api/dataset/packages')
        self.assertEqual(set(item), {"run_id","zip_bytes","zip_sha256"})
        with self.assertRaises(HTTPError) as refused:
            self.http('/api/dataset/ack',dict(run_id=run,zip_sha256='0'*64,remote_path='wrong'))
        self.assertEqual(refused.exception.code, 409)
        self.assertEqual(self.http('/api/dataset/status?run_id='+run)["state"], "queued")
        destination = self.root / "dataset"
        command = [sys.executable, str(PROJECT / "tools/dataset_pull.py"), "--bridge", self.base, "--dest", str(destination), "--once"]
        first = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", env=dict(os.environ,PYTHONUTF8="1"))
        print('ROUND_TRIP first:',first.stdout.strip(),first.stderr.strip(),flush=True)
        self.assertEqual(first.returncode, 0,first.stderr)
        landed = destination / run
        self.assertEqual({p.relative_to(source).as_posix():p.read_bytes() for p in source.rglob('*') if p.is_file()},
            {p.relative_to(landed).as_posix():p.read_bytes() for p in landed.rglob('*') if p.is_file()})
        self.assertEqual(hashlib.sha256(canonical_zip(landed)).hexdigest(), item['zip_sha256'])
        status = self.http('/api/dataset/status?run_id='+run)
        self.assertEqual(status['state'],'uploaded')
        self.assertEqual(status['remote_path'],str(landed.resolve()))
        second = subprocess.run(command,capture_output=True,text=True,encoding='utf-8')
        print('ROUND_TRIP second:',second.stdout.strip(),second.stderr.strip(),flush=True)
        self.assertEqual(second.returncode,0,second.stderr)
        self.assertEqual(list(destination.iterdir()),[landed])
        # Lost ACK: requeue only inside this test fixture, then prove no download.
        rows=json.loads(self.bridge.dataset.index_path.read_text(encoding='utf-8'))
        rows[0].update(state='queued',uploaded_at=None,remote_path=None)
        self.bridge.dataset._write(rows)
        with patch.object(self.bridge.dataset,'download',side_effect=AssertionError('idempotent client downloaded again')):
            retry=subprocess.run(command,capture_output=True,text=True,encoding='utf-8')
        print('ROUND_TRIP lost_ack_retry:',retry.stdout.strip(),retry.stderr.strip(),flush=True)
        self.assertEqual(retry.returncode,0,retry.stderr)
        self.assertEqual(self.http('/api/dataset/status?run_id='+run)['state'],'uploaded')
        print('ROUND_TRIP PASS: exact file bytes, canonical ZIP SHA256, uploaded receipt, one destination; lost-ACK retry skips download',flush=True)
        evidence=os.environ.get('MCV_DELTA11_EVIDENCE')
        if evidence:
            directory=Path(evidence)
            directory.mkdir(parents=True,exist_ok=True)
            (directory/'sample-manifest-delta11.json').write_bytes((source/'manifest.json').read_bytes())
            (directory/'round-trip-delta11.json').write_text(json.dumps(dict(status='PASS',run_id=run,zip_sha256=item['zip_sha256'],files=len(list(source.rglob('*'))),first=first.stdout,second=second.stdout,lost_ack_retry=retry.stdout,bridge_status=self.http('/api/dataset/status?run_id='+run)),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

    def test_stopped_report_is_packaged_without_resuming_motion(self):
        report=self.run_report(stopped=True)
        self.assertEqual(self.bridge.snapshot()['phase'],'stopped')
        self.assertFalse(self.bridge.snapshot()['pump'])
        self.assertEqual(self.bridge.dataset.status(report['run_id'])['state'],'local')
        self.send('recheck.finish')
        self.assertEqual(self.bridge.snapshot()['report']['run_id'],report['run_id'])
        self.assertEqual(len(json.loads(self.bridge.dataset.index_path.read_text(encoding='utf-8'))),1)


if __name__ == '__main__':
    unittest.main(verbosity=2)

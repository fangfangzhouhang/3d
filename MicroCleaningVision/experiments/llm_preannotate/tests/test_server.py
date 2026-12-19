"""Tests on isolated synthetic data, including two-client and remote permission checks."""
import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Access, ReviewServer, Store, Studio


class FakePipeline:
    def __init__(self):
        self.started = threading.Event()
        self.finish = threading.Event()
        self.calls = 0

    def capabilities(self):
        return {"sam": True, "llm": True}

    def process(self, path, mode):
        self.calls += 1
        self.mode = mode
        self.started.set()
        self.finish.wait(5)
        return {"instances": [], "provenance": {"method": "fixture"}}


class ServiceTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        folder = Path(root.name)
        photo = folder / "legacy" / "树脂" / "demo.png"
        photo.parent.mkdir(parents=True)
        (folder / "legacy" / "塑料").mkdir()
        Image.new("L", (32, 20), 90).save(photo)
        app = self.app = Studio(Store(folder / "dataset"), folder, FakePipeline())
        app.ingest(folder / "legacy")
        self.key = app.store.items()[0]["id"]
        self.addCleanup(app.close)
        self.addCleanup(app.pipeline.finish.set)
        self.server = ReviewServer(app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, url, body=None, headers=None):
        h = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json",
             "X-CSRF": self.app.access.csrf}
        h.update(headers or {})
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            conn.request("GET" if body is None else "POST", url,
                         body=None if body is None else json.dumps(body), headers=h)
            r = conn.getresponse()
            raw = r.read()
            return r.status, json.loads(raw) if r.getheader("Content-Type").startswith("application/json") else raw
        finally:
            conn.close()

    def test_host_csrf_origin_and_no_arbitrary_commands(self):
        self.assertEqual(self.request("/api/state", headers={"Host":"other.invalid"})[0], 403)
        self.assertEqual(self.request("/api/ingest", {}, {"X-CSRF":""})[0], 403)
        self.assertEqual(self.request("/api/ingest", {}, {"Origin":"https://other.invalid"})[0], 403)
        for path in ("/server.py", "/../catalog.json", "/api/run", "/api/image/../../config"):
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request("/api/review", {"action":"process"})[0], 400)
        self.assertEqual(self.request("/api/process", {"ids":[self.key], "mode":"llm"})[0], 403)
        self.assertEqual(self.request("/api/segment", {"id":self.key, "cls":1, "points":[[32,2,1]]})[0], 400)

    def test_remote_cookie_pair_once_revoke(self):
        # Simulate the second listener without requiring a VPN in a unit test.
        access = self.app.access
        self.server.server_address = ("100.64.0.12", self.port)
        access.remote_url = f"http://100.64.0.12:{self.port}"
        h = {"Host":f"100.64.0.12:{self.port}"}
        for path in ("/api/state", "/api/image/" + self.key, "/api/item/" + self.key):
            self.assertEqual(self.request(path, headers=h)[0], 401)
        pair = access.pair()
        key = access.login(pair["token"])
        with self.assertRaises(PermissionError):
            access.login(pair["token"])
        h["Cookie"] = "mcv_pair=" + key
        status, data = self.request("/api/state", headers=h)
        self.assertEqual(status, 200)
        self.assertFalse(data["local"] or data["capabilities"]["llm"])
        self.assertNotEqual(data["csrf"], access.csrf)
        h["X-CSRF"] = data["csrf"]
        self.assertEqual(self.request("/api/pair", {}, h)[0], 404)
        self.assertEqual(self.request("/api/logout", {}, h)[0], 200)
        self.assertEqual(self.request("/api/state", headers=h)[0], 401)

    def test_login_expiry_rate_and_reset(self):
        access = Access()
        access.remote_url = "test"
        token = access.pair()["token"]
        access.code = (token, 0)
        with self.assertRaises(PermissionError):
            access.login(token)
        code = access.pair()["token"]
        for _ in range(6):
            with self.assertRaises(PermissionError):
                access.login("x")
        with self.assertRaises(PermissionError):
            access.login(code)
        self.assertTrue(access.check(access.login(access.pair()["token"])))

    def test_revision_approval_and_draft_protection(self):
        self.assertEqual(self.request("/api/image/" + self.key + "?thumb=1")[1][:2], b"\xff\xd8")
        args = dict(id=self.key, action="approve", revision=0, reviewer="fixture", instances=[])
        self.assertEqual(self.request("/api/review", args)[0], 400)
        args.update(confirmed_empty=True)
        status, data = self.request("/api/review", args)
        self.assertEqual((status, data["status"]), (200, "verified"))
        self.assertEqual(self.request("/api/review", args)[0], 409)
        self.assertEqual(self.request("/api/process", {"ids":[self.key]})[0], 409)
        check = self.request("/api/item/" + self.key)[1]
        self.assertEqual(check["reviewer"], "fixture")
        self.assertEqual(check["revision"], 1)

    def test_new_modes_are_for_unannotated_resin_only(self):
        self.assertTrue(self.request("/api/state")[1]["capabilities"]["local_regions"])
        p = self.app.pipeline
        p.finish.set()
        args = dict(ids=[self.key], mode="v2.1")
        self.assertEqual(self.request("/api/process", args)[0], 200)
        self.app.pool.shutdown(wait=True)
        self.assertEqual(p.mode, "v2.1")
        self.assertEqual(self.app.store.detail(self.key)["revision"], 1)
        for mode in ("v2", "v2.1"):
            self.assertEqual(self.request("/api/process", dict(args,mode=mode))[0], 409)
        self.assertEqual(p.calls, 1)

    def test_inflight_worker_cannot_overwrite_human_save(self):
        p = self.app.pipeline
        self.assertEqual(self.app.queue([self.key, self.key], "local", True)["queued"], 1)
        self.assertTrue(p.started.wait(2))
        self.assertEqual(self.app.queue([self.key], "local", True)["queued"], 0)
        self.app.review(dict(id=self.key, revision=0, action="draft", note="人工修改", instances=[]))
        p.finish.set()
        self.app.pool.shutdown(wait=True)
        self.assertEqual(p.calls, 1)
        self.assertEqual(self.app.jobs[self.key]["state"], "error")
        self.assertEqual(self.app.store.detail(self.key)["note"], "人工修改")


if __name__ == "__main__":
    unittest.main()

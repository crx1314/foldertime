import json
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from testlib import TempCase

from foldertime.core import Repo
from foldertime.demo import build_demo
from foldertime.web import create_server, make_handler


class WebCase(TempCase):
    def setUp(self):
        super().setUp()
        self.root = build_demo(self.tmp / "product-launch")
        self.repo = Repo.find(self.root)
        self.server = create_server(self.repo, 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()

    # -- request helpers ---------------------------------------------------

    def request(self, method, path, body=None, headers=None):
        data = None
        hdrs = dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def get_json(self, path, expect=200):
        status, _headers, body = self.request("GET", path)
        self.assertEqual(status, expect, body[:300])
        return json.loads(body)

    def post_json(self, path, body, headers=None, expect=200):
        status, _headers, raw = self.request("POST", path, body=body, headers=headers)
        self.assertEqual(status, expect, raw[:300])
        return json.loads(raw)

    @staticmethod
    def auth_headers():
        return {"X-Foldertime": "1"}

    @staticmethod
    def q(path):
        return urllib.parse.quote(path, safe="")


class TestWebApi(WebCase):
    def test_index_serves_ui(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn(b"Foldertime", body)
        self.assertIn(b"/api/overview", body)
        self.assertIn(b"X-Foldertime", body)

    def test_overview(self):
        ov = self.get_json("/api/overview")
        self.assertEqual(ov["name"], "product-launch")
        self.assertEqual(len(ov["snapshots"]), 5)
        self.assertEqual(ov["snapshots"][0]["message"], "Add landing page draft and update waitlist")
        self.assertEqual(ov["snapshots"][-1]["message"], "Initial import")
        self.assertEqual(ov["workdir"]["counts"], {"added": 1, "modified": 1, "deleted": 1})
        self.assertEqual(ov["stats"]["snapshots"], 5)
        self.assertEqual(ov["stats"]["tracked_files"], 10)
        for key in ("id", "created_at", "message", "kind", "file_count", "total_size", "added", "modified", "deleted"):
            self.assertIn(key, ov["snapshots"][0])

    def test_snapshot_detail(self):
        ov = self.get_json("/api/overview")
        latest = ov["snapshots"][0]["id"]
        detail = self.get_json("/api/snapshot/" + latest)
        self.assertEqual(detail["snapshot"]["id"], latest)
        self.assertEqual(detail["prev"], ov["snapshots"][1]["id"])
        self.assertEqual(len(detail["files"]), 10)
        statuses = {f["path"]: f["status"] for f in detail["files"]}
        self.assertEqual(statuses["site/index.html"], "added")
        self.assertEqual(statuses["site/style.css"], "added")
        self.assertEqual(statuses["data/waitlist.csv"], "modified")
        self.assertEqual(statuses["proposal.md"], "unchanged")
        self.assertEqual([d["path"] for d in detail["deleted"]], [])

        # A snapshot where a file was deleted.
        budget_snap = [s for s in ov["snapshots"] if s["message"].startswith("Update budget")][0]["id"]
        detail = self.get_json("/api/snapshot/" + budget_snap)
        self.assertEqual([d["path"] for d in detail["deleted"]], ["old-outline.md"])
        statuses = {f["path"]: f["status"] for f in detail["files"]}
        self.assertEqual(statuses["notes/vendor-quotes.md"], "added")
        self.assertEqual(statuses["budget.csv"], "modified")

        # The very first snapshot has no previous one.
        first_id = ov["snapshots"][-1]["id"]
        first = self.get_json("/api/snapshot/" + first_id)
        self.assertIsNone(first["prev"])
        self.assertTrue(all(f["status"] == "unchanged" for f in first["files"]))

        # Prefix ids work.
        prefix = self.get_json("/api/snapshot/" + latest[:15])
        self.assertEqual(prefix["snapshot"]["id"], latest)

    def test_snapshot_detail_errors(self):
        status, _h, raw = self.request("GET", "/api/snapshot/does-not-exist")
        self.assertEqual(status, 400)
        self.assertIn("Snapshot not found", json.loads(raw)["error"])

    def test_file_preview(self):
        ov = self.get_json("/api/overview")
        sid = ov["snapshots"][0]["id"]
        data = self.get_json(f"/api/file?id={sid}&path={self.q('budget.csv')}")
        self.assertFalse(data["binary"])
        self.assertFalse(data["too_large"])
        self.assertIn("Certification consulting", data["text"])
        self.assertEqual(data["lines"], 7)

        png = self.get_json(f"/api/file?id={sid}&path={self.q('assets/logo.png')}")
        self.assertTrue(png["binary"])
        self.assertIsNone(png["text"])
        self.assertEqual(png["size"], 467)

        # Files that do not exist in this snapshot are not found.
        status, _h, raw = self.request("GET", f"/api/file?id={sid}&path={self.q('notes/todo.md')}")
        self.assertEqual(status, 404)
        self.assertIn("not in snapshot", json.loads(raw)["error"])

    def test_file_raw_download(self):
        ov = self.get_json("/api/overview")
        sid = ov["snapshots"][0]["id"]
        status, headers, body = self.request("GET", f"/api/file?id={sid}&path={self.q('assets/logo.png')}&raw=1")
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(len(body), 467)
        self.assertEqual(headers.get("Content-Type"), "image/png")
        self.assertIn("attachment", headers.get("Content-Disposition", ""))

        status, headers, body = self.request("GET", f"/api/file?id={sid}&path={self.q('budget.csv')}&raw=1")
        self.assertEqual(status, 200)
        self.assertIn(b"Certification consulting", body)
        self.assertIn("text/csv", headers.get("Content-Type", ""))

    def test_file_path_traversal_is_rejected(self):
        ov = self.get_json("/api/overview")
        sid = ov["snapshots"][0]["id"]
        for bad in ("../../etc/passwd", "..\\..\\etc\\passwd", "/etc/passwd", "a/../../b"):
            status, _h, raw = self.request("GET", f"/api/file?id={sid}&path={self.q(bad)}")
            self.assertEqual(status, 400, bad)
            self.assertIn("error", json.loads(raw))
        # Even a correctly-formed path that is not in the snapshot is refused.
        status, _h, _raw = self.request("GET", f"/api/file?id={sid}&path={self.q('.foldertime/config.json')}")
        self.assertEqual(status, 404)

    def test_diff_endpoint(self):
        ov = self.get_json("/api/overview")
        latest = ov["snapshots"][0]["id"]
        prev = ov["snapshots"][1]["id"]

        res = self.get_json(f"/api/diff?from={prev}&to={latest}")
        self.assertEqual(res["from"], prev)
        self.assertEqual(res["to"], latest)
        by_path = {c["path"]: c["status"] for c in res["files"]}
        self.assertEqual(
            by_path,
            {
                "data/waitlist.csv": "modified",
                "notes/kickoff.md": "modified",
                "site/index.html": "added",
                "site/style.css": "added",
            },
        )

        res = self.get_json(f"/api/diff?from={prev}&to={latest}&path={self.q('data/waitlist.csv')}")
        detail = res["detail"]
        self.assertEqual(detail["status"], "modified")
        self.assertEqual(detail["additions"], 3)
        self.assertEqual(detail["deletions"], 0)
        self.assertIn("+2027-W11", detail["diff"])

        # Compare a snapshot with the live working folder.
        res = self.get_json(f"/api/diff?from={latest}&to=workdir")
        by_path = {c["path"]: c["status"] for c in res["files"]}
        self.assertEqual(by_path, {"budget.csv": "modified", "notes/todo.md": "added", "src/app.py": "deleted"})

        res = self.get_json(f"/api/diff?from={latest}&to=workdir&path={self.q('src/app.py')}")
        self.assertEqual(res["detail"]["status"], "deleted")
        self.assertGreater(res["detail"]["deletions"], 5)

        # Diffing a snapshot with itself yields no files.
        res = self.get_json(f"/api/diff?from={latest}&to={latest}")
        self.assertEqual(res["files"], [])

        # Missing path on both sides → 400.
        status, _h, raw = self.request("GET", f"/api/diff?from={prev}&to={latest}&path={self.q('nope.txt')}")
        self.assertEqual(status, 400)

        # Invalid snapshot reference → 400.
        status, _h, raw = self.request("GET", "/api/diff?from=nope&to=workdir")
        self.assertEqual(status, 400)

    def test_timeline_endpoint(self):
        ov = self.get_json("/api/overview")
        res = self.get_json(f"/api/timeline?path={self.q('proposal.md')}")
        self.assertEqual(res["path"], "proposal.md")
        self.assertEqual(len(res["versions"]), 5)
        # proposal.md: initial → draft launch (modified) → budget (same) → typo fix (modified) → landing (same)
        self.assertEqual([v["status"] for v in res["versions"]], ["same", "modified", "same", "modified", "added"])
        # newest first
        times = [v["created_at"] for v in res["versions"]]
        self.assertEqual(times, sorted(times, reverse=True))

        status, _h, _raw = self.request("GET", "/api/timeline?path=" + self.q("../x"))
        self.assertEqual(status, 400)

    def test_post_requires_csrf_header_and_same_origin(self):
        status, _h, raw = self.request("POST", "/api/snapshot", body={"message": "no header"})
        self.assertEqual(status, 403)
        self.assertIn("Forbidden", json.loads(raw)["error"])

        status, _h, raw = self.request(
            "POST", "/api/snapshot", body={}, headers={"X-Foldertime": "1", "Origin": "http://evil.example"}
        )
        self.assertEqual(status, 403)

        status, _h, raw = self.request(
            "POST", "/api/snapshot", body={}, headers={"X-Foldertime": "1", "Origin": self.base}
        )
        self.assertEqual(status, 200, raw)

        status, _h, raw = self.request(
            "POST", "/api/restore", body={"snapshot": "x"}, headers={"X-Foldertime": "1", "Origin": "http://evil.example"}
        )
        self.assertEqual(status, 403)

    def test_post_snapshot(self):
        ov = self.get_json("/api/overview")
        res = self.post_json("/api/snapshot", {"message": "from the browser"}, headers=self.auth_headers())
        self.assertTrue(res["ok"])
        self.assertTrue(res["result"]["changed"])
        self.assertEqual(res["result"]["message"], "from the browser")
        new_id = res["result"]["snapshot_id"]
        ov2 = self.get_json("/api/overview")
        self.assertEqual(len(ov2["snapshots"]), 6)
        self.assertEqual(ov2["snapshots"][0]["id"], new_id)
        self.assertEqual(ov2["workdir"]["changes"], [])

        # Snapshotting again without changes reports changed=False and reuses the id.
        res = self.post_json("/api/snapshot", {}, headers=self.auth_headers())
        self.assertFalse(res["result"]["changed"])
        self.assertEqual(res["result"]["snapshot_id"], new_id)

    def test_post_restore_file(self):
        ov = self.get_json("/api/overview")
        latest = ov["snapshots"][0]["id"]
        before = (self.root / "budget.csv").read_text()
        self.assertIn("Launch event", before)

        res = self.post_json(
            "/api/restore",
            {"snapshot": latest, "path": "budget.csv", "dry_run": True},
            headers=self.auth_headers(),
        )
        self.assertTrue(res["result"]["dry_run"])
        self.assertTrue(res["result"]["changed"])
        self.assertEqual((self.root / "budget.csv").read_text(), before)

        res = self.post_json(
            "/api/restore", {"snapshot": latest, "path": "budget.csv"}, headers=self.auth_headers()
        )
        self.assertTrue(res["result"]["changed"])
        self.assertEqual(res["result"]["restored"], 1)
        self.assertIsNotNone(res["result"]["pre_snapshot"])
        after = (self.root / "budget.csv").read_text()
        self.assertNotIn("Launch event", after)
        ov2 = self.get_json("/api/overview")
        self.assertEqual(ov2["snapshots"][0]["kind"], "pre-restore")
        self.assertIn("budget.csv", [c["path"] for c in ov2["workdir"]["changes"]])

    def test_post_restore_whole_folder(self):
        ov = self.get_json("/api/overview")
        target = ov["snapshots"][2]["id"]  # "Update budget after vendor quotes"
        res = self.post_json("/api/restore", {"snapshot": target}, headers=self.auth_headers())
        self.assertTrue(res["result"]["changed"])
        self.assertGreater(res["result"]["restored"], 0)
        self.assertGreater(res["result"]["deleted"], 0)
        ov2 = self.get_json("/api/overview")
        self.assertEqual(ov2["snapshots"][0]["kind"], "pre-restore")
        self.assertFalse((self.root / "site" / "index.html").exists())
        self.assertFalse((self.root / "notes" / "todo.md").exists())
        self.assertTrue((self.root / "src" / "app.py").exists())
        # The working folder now matches the target snapshot exactly...
        check = self.get_json(f"/api/diff?from={target}&to=workdir")
        self.assertEqual(check["files"], [])
        # ...and the only "changes" relative to the new latest snapshot (the
        # pre-restore safety snapshot) are the effects of the restore itself.
        changed = {c["path"] for c in ov2["workdir"]["changes"]}
        self.assertIn("site/index.html", changed)
        self.assertIn("src/app.py", changed)

    def test_post_validation(self):
        status, _h, raw = self.request("POST", "/api/snapshot", body=[1, 2], headers=self.auth_headers())
        self.assertEqual(status, 400)

        status, _h, raw = self.request("POST", "/api/restore", body={}, headers=self.auth_headers())
        self.assertEqual(status, 400)
        self.assertIn("snapshot", json.loads(raw)["error"])

        status, _h, raw = self.request("POST", "/api/restore", body={"snapshot": "nope"}, headers=self.auth_headers())
        self.assertEqual(status, 400)

        status, _h, raw = self.request("POST", "/api/restore", body={"snapshot": "latest", "path": "../../x"}, headers=self.auth_headers())
        self.assertEqual(status, 400)

        status, _h, raw = self.request("POST", "/api/unknown", body={}, headers=self.auth_headers())
        self.assertEqual(status, 404)

        status, _h, raw = self.request("POST", "/api/snapshot", body=None, headers={"X-Foldertime": "1"})
        self.assertEqual(status, 200)  # empty body = defaults

        raw_body = b"{not json"
        req = urllib.request.Request(
            self.base + "/api/snapshot",
            data=raw_body,
            method="POST",
            headers={"Content-Type": "application/json", "X-Foldertime": "1"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(ctx.exception.code, 400)

    def test_unknown_get_routes(self):
        status, _h, raw = self.request("GET", "/api/nope")
        self.assertEqual(status, 404)
        self.assertIn("Not found", json.loads(raw)["error"])
        status, _h, _raw = self.request("GET", "/favicon.ico")
        self.assertEqual(status, 204)

    def test_port_conflict_raises_helpful_error(self):
        from foldertime.core import FoldertimeError

        with self.assertRaises(FoldertimeError) as ctx:
            create_server(self.repo, self.port)
        self.assertIn("already in use", str(ctx.exception))

    def test_handler_factory_is_reusable(self):
        # make_handler should only depend on the repo, not on server state.
        self.assertTrue(callable(make_handler(self.repo)))


if __name__ == "__main__":
    unittest.main()
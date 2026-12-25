import contextlib
import io
import json
import os
import subprocess
import sys
import unittest

from testlib import TempCase, delete, write

from foldertime import cli
from foldertime.core import Repo


def run_cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(list(argv))
    return code, out.getvalue()


class TestCli(TempCase):
    def _repo(self):
        root = self.tmp / "notes"
        root.mkdir()
        write(root, "a.txt", "hello\nworld\n")
        code, out = run_cli("init", str(root))
        self.assertEqual(code, 0, out)
        return root

    def test_init_output(self):
        root = self.tmp / "fresh"
        code, out = run_cli("init", str(root))
        self.assertEqual(code, 0)
        self.assertIn("Initialized Foldertime folder", out)
        self.assertIn("Next steps", out)
        self.assertTrue((root / ".foldertime" / "index.db").is_file())
        code, out = run_cli("init", str(root))
        self.assertEqual(code, 1)
        self.assertIn("Already a Foldertime folder", out)

    def test_module_version(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(self._src())
        proc = subprocess.run(
            [sys.executable, "-m", "foldertime", "--version"],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("foldertime 0.1.0", proc.stdout)

    @staticmethod
    def _src():
        from pathlib import Path

        return Path(__file__).resolve().parents[1] / "src"

    def test_full_flow(self):
        root = self._repo()
        code, out = run_cli("snap", "-C", str(root), "-m", "first snapshot")
        self.assertEqual(code, 0, out)
        self.assertIn("Snapshot saved", out)
        self.assertIn("first snapshot", out)
        self.assertIn("+1", out)
        self.assertIn("1 file tracked", out)

        code, out = run_cli("snap", "-C", str(root), "-m", "again")
        self.assertEqual(code, 0)
        self.assertIn("No changes", out)

        write(root, "a.txt", "hello\nworld\nagain\n")
        write(root, "b.md", "# new\n")
        delete(root, "b.md")  # added then removed again → no change for b.md
        write(root, "c.txt", "brand new\n")

        code, out = run_cli("status", "-C", str(root))
        self.assertEqual(code, 0)
        self.assertIn("modified", out)
        self.assertIn("added", out)
        self.assertIn("a.txt", out)
        self.assertIn("c.txt", out)
        self.assertIn("Changes since last snapshot", out)

        code, out = run_cli("diff", "-C", str(root), "--name-only")
        self.assertIn("M  a.txt", out)
        self.assertIn("A  c.txt", out)

        code, out = run_cli("diff", "-C", str(root), "--file", "a.txt")
        self.assertIn("+again", out)
        self.assertIn("modified", out)
        self.assertNotIn("\x1b[", out)  # colors are disabled when not writing to a terminal

        code, out = run_cli("snap", "-C", str(root), "-m", "second")
        self.assertIn("+1 ~1", out)

        code, out = run_cli("status", "-C", str(root))
        self.assertIn("Nothing to save", out)

        code, out = run_cli("log", "-C", str(root))
        self.assertIn("2 total", out)
        self.assertIn("second", out)
        self.assertIn("first snapshot", out)

        code, out = run_cli("log", "-C", str(root), "--json")
        data = json.loads(out)
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["message"], "second")

        code, out = run_cli("info", "-C", str(root))
        self.assertIn("Snapshots", out)
        self.assertIn("Objects", out)

        code, out = run_cli("info", "-C", str(root), "--json")
        info = json.loads(out)
        self.assertEqual(info["snapshots"], 2)

    def test_diff_between_snapshots(self):
        root = self._repo()
        run_cli("snap", "-C", str(root), "-m", "one")
        snaps = Repo.find(root).list_snapshots()
        s1 = snaps[0]["id"]
        write(root, "a.txt", "hello\nthere\n")
        write(root, "new.txt", "new\n")
        run_cli("snap", "-C", str(root), "-m", "two")
        s2 = Repo.find(root).list_snapshots()[0]["id"]

        code, out = run_cli("diff", "-C", str(root), "--from", s1, "--to", s2, "--name-only")
        self.assertEqual(code, 0)
        self.assertIn("M  a.txt", out)
        self.assertIn("A  new.txt", out)

        # Only --to given: compares with the snapshot before it.
        code, out = run_cli("diff", "-C", str(root), "--to", s2, "--name-only")
        self.assertIn("M  a.txt", out)

        code, out = run_cli("diff", "-C", str(root), "--from", s1, "--to", s2, "--file", "new.txt")
        self.assertIn("+new", out)

        code, out = run_cli("diff", "-C", str(root), "--from", s2, "--to", s2)
        self.assertIn("No differences", out)

        # First snapshot has no earlier one to compare against.
        code, out = run_cli("diff", "-C", str(root), "--to", s1)
        self.assertEqual(code, 1)
        self.assertIn("first snapshot", out)

        # Prefix ids resolve too (as long as the prefix is unambiguous).
        k = 1
        while s1[:k] == s2[:k]:
            k += 1
        code, out = run_cli("diff", "-C", str(root), "--from", s1, "--to", s2[:k], "--name-only")
        self.assertEqual(code, 0, out)
        self.assertIn("M  a.txt", out)

        # An ambiguous prefix is rejected instead of guessing.
        if k > 1:
            code, out = run_cli("diff", "-C", str(root), "--from", s1, "--to", s2[:1], "--name-only")
            self.assertEqual(code, 1)
            self.assertIn("Ambiguous", out)

    def test_restore_cli(self):
        root = self._repo()
        run_cli("snap", "-C", str(root), "-m", "good version")
        s_good = Repo.find(root).list_snapshots()[0]["id"]
        write(root, "a.txt", "broken\n")
        # dry run does not touch files
        code, out = run_cli("restore", "-C", str(root), s_good, "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("Dry run", out)
        self.assertEqual((root / "a.txt").read_text(), "broken\n")

        code, out = run_cli("restore", "-C", str(root), s_good)
        self.assertEqual(code, 0)
        self.assertIn("Restored folder", out)
        self.assertIn("Safety snapshot", out)
        self.assertEqual((root / "a.txt").read_text(), "hello\nworld\n")

        code, out = run_cli("restore", "-C", str(root), s_good)
        self.assertIn("Already identical", out)

        code, out = run_cli("restore", "-C", str(root), "latest", "--file", "a.txt", "--dry-run")
        self.assertEqual(code, 0)

        code, out = run_cli("restore", "-C", str(root), "nope")
        self.assertEqual(code, 1)
        self.assertIn("Snapshot not found", out)

        code, out = run_cli("restore", "-C", str(root), s_good, "--file", "missing.txt")
        self.assertEqual(code, 1)
        self.assertIn("not in snapshot", out)

    def test_restore_file_without_dirty_state_mentions_undo_snapshot(self):
        root = self._repo()
        run_cli("snap", "-C", str(root), "-m", "v1")
        s1 = Repo.find(root).list_snapshots()[0]["id"]
        write(root, "a.txt", "v2\n")
        run_cli("snap", "-C", str(root), "-m", "v2")
        s2 = Repo.find(root).list_snapshots()[0]["id"]
        code, out = run_cli("restore", "-C", str(root), s1, "--file", "a.txt")
        self.assertEqual(code, 0)
        self.assertIn("Restored a.txt", out)
        self.assertIn("already saved as snapshot " + s2, out)
        self.assertEqual((root / "a.txt").read_text(), "hello\nworld\n")

    def test_snap_allow_empty_and_rehash(self):
        root = self._repo()
        run_cli("snap", "-C", str(root))
        code, out = run_cli("snap", "-C", str(root), "--allow-empty", "-m", "checkpoint")
        self.assertEqual(code, 0)
        self.assertIn("Snapshot saved", out)
        self.assertEqual(out.count("No changes"), 0)
        code, out = run_cli("snap", "-C", str(root), "--rehash")
        self.assertIn("No changes", out)

    def test_watch_once(self):
        root = self._repo()
        run_cli("snap", "-C", str(root), "-m", "base")
        code, out = run_cli("watch", "-C", str(root), "--once")
        self.assertEqual(code, 0)
        self.assertIn("No changes since the last snapshot", out)

        write(root, "a.txt", "changed\n")
        code, out = run_cli("watch", "-C", str(root), "--once")
        self.assertEqual(code, 0)
        self.assertIn("saved", out)
        latest = Repo.find(root).latest_snapshot()
        self.assertEqual(latest["kind"], "auto")
        self.assertEqual(latest["message"], "auto snapshot")

    def test_gc_cli(self):
        root = self._repo()
        for i in range(3):
            write(root, "a.txt", f"version {i}\n")
            run_cli("snap", "-C", str(root), "-m", f"v{i}")
        code, out = run_cli("gc", "-C", str(root), "--keep-last", "1", "--keep-days", "0", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("Dry run: would remove 2 old snapshots", out)
        self.assertEqual(len(Repo.find(root).list_snapshots()), 3)

        code, out = run_cli("gc", "-C", str(root), "--keep-last", "1", "--keep-days", "0")
        self.assertEqual(code, 0)
        self.assertIn("Removed 2 old snapshots", out)
        self.assertEqual(len(Repo.find(root).list_snapshots()), 1)

        code, out = run_cli("gc", "-C", str(root), "--keep-last", "1", "--keep-days", "0")
        self.assertIn("Removed 0 old snapshots", out)

    def test_demo_cli(self):
        path = self.tmp / "demo-folder"
        code, out = run_cli("demo", str(path))
        self.assertEqual(code, 0, out)
        self.assertIn("Demo folder ready", out)
        repo = Repo.find(path)
        self.assertEqual(len(repo.list_snapshots()), 5)
        self.assertEqual(len(repo.workdir_changes()["changes"]), 3)

        code, out = run_cli("demo", str(path))
        self.assertEqual(code, 1)
        self.assertIn("not empty", out)

    def test_errors_outside_repo(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        code, out = run_cli("snap", "-C", str(plain))
        self.assertEqual(code, 1)
        self.assertIn("Not a Foldertime folder", out)
        code, out = run_cli("status", "-C", str(plain))
        self.assertEqual(code, 1)

    def test_empty_repo_messages(self):
        root = self._repo()
        code, out = run_cli("log", "-C", str(root))
        self.assertEqual(code, 0)
        self.assertIn("No snapshots yet", out)
        code, out = run_cli("status", "-C", str(root))
        self.assertIn("none yet", out)
        code, out = run_cli("diff", "-C", str(root))
        self.assertEqual(code, 1)
        self.assertIn("No snapshots yet", out)


if __name__ == "__main__":
    unittest.main()
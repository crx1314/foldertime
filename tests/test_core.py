import os
import stat
import time
import unittest
from datetime import datetime

from testlib import TempCase, delete, write

from foldertime.core import (
    REPO_DIRNAME,
    WORKDIR,
    FoldertimeError,
    NotARepository,
    Repo,
    SnapshotNotFound,
    count_statuses,
    diff_maps,
    is_ignored,
    normalize_rel_path,
)


class TestIgnoreRules(unittest.TestCase):
    def test_default_directory_names_match_anywhere(self):
        patterns = ["node_modules", "__pycache__", "*.pyc"]
        self.assertTrue(is_ignored("node_modules", True, patterns))
        self.assertTrue(is_ignored("packages/web/node_modules/react/index.js", False, patterns))
        self.assertTrue(is_ignored("src/__pycache__/x.cpython-312.pyc", False, patterns))
        self.assertFalse(is_ignored("src/app.py", False, patterns))

    def test_trailing_slash_means_directory_only(self):
        patterns = ["cache/"]
        self.assertTrue(is_ignored("cache", True, patterns))
        self.assertTrue(is_ignored("a/b/cache/x.txt", False, patterns))
        self.assertFalse(is_ignored("cache", False, patterns))
        self.assertFalse(is_ignored("src/cache.py", False, patterns))

    def test_path_patterns(self):
        patterns = ["docs/drafts/*.md", "*.log"]
        self.assertTrue(is_ignored("docs/drafts/one.md", False, patterns))
        self.assertFalse(is_ignored("docs/final/one.md", False, patterns))
        self.assertTrue(is_ignored("logs/deep/error.log", False, patterns))

    def test_negation_last_match_wins(self):
        patterns = ["*.log", "!important.log"]
        self.assertTrue(is_ignored("debug.log", False, patterns))
        self.assertFalse(is_ignored("important.log", False, patterns))
        # Re-including a file inside an ignored folder.
        patterns = ["build/", "!build/keep.txt"]
        self.assertTrue(is_ignored("build/out.js", False, patterns))
        self.assertFalse(is_ignored("build/keep.txt", False, patterns))

    def test_unsafe_relative_paths_are_rejected(self):
        self.assertEqual(normalize_rel_path("a\\b\\c.txt"), "a/b/c.txt")
        self.assertEqual(normalize_rel_path("./a//b.txt"), "a/b.txt")
        for bad in ["../x", "a/../../x", "/etc/passwd", "C:\\Windows\\win.ini", "", "   "]:
            with self.assertRaises(ValueError, msg=bad):
                normalize_rel_path(bad)

    def test_diff_maps(self):
        a = {"a": {"hash": "1", "size": 1}, "b": {"hash": "2", "size": 2}}
        b = {"b": {"hash": "3", "size": 3}, "c": {"hash": "4", "size": 4}}
        changes = diff_maps(a, b)
        self.assertEqual(
            [(c["path"], c["status"]) for c in changes],
            [("a", "deleted"), ("b", "modified"), ("c", "added")],
        )
        self.assertEqual(count_statuses(changes), {"added": 1, "modified": 1, "deleted": 1})


class TestRepository(TempCase):
    def test_init_and_find(self):
        repo, root = self.make_repo()
        self.assertTrue((root / REPO_DIRNAME / "index.db").is_file())
        self.assertTrue((root / REPO_DIRNAME / "objects").is_dir())
        self.assertTrue((root / ".foldertime" / "config.json").is_file())
        found = Repo.find(root)
        self.assertEqual(found.root, root.resolve())
        nested = root / "a" / "b"
        nested.mkdir(parents=True)
        self.assertEqual(Repo.find(nested).root, root.resolve())

    def test_double_init_fails(self):
        repo, root = self.make_repo()
        with self.assertRaises(FoldertimeError):
            Repo.init(root)

    def test_find_outside_repo(self):
        outside = self.tmp / "plain"
        outside.mkdir()
        with self.assertRaises(NotARepository):
            Repo.find(outside)

    def test_ignore_file_and_config_are_merged(self):
        repo, root = self.make_repo()
        (root / ".foldertimeignore").write_text("# comment\n*.tmp\n!keep.tmp\n", encoding="utf-8")
        cfg = repo.load_config()
        cfg["ignore"] = ["secret-stuff"]
        repo.save_config(cfg)
        patterns = repo.ignore_patterns()
        self.assertIn("*.tmp", patterns)
        self.assertIn("secret-stuff", patterns)
        self.assertNotIn("# comment", patterns)
        write(root, "a.tmp", "x")
        write(root, "keep.tmp", "x")
        write(root, "secret-stuff/x.txt", "x")
        write(root, "ok.txt", "x")
        res = repo.snapshot()
        self.assertEqual(res["file_count"], 3)  # keep.tmp, ok.txt and .foldertimeignore itself
        paths = set(repo.snapshot_map(res["snapshot_id"]))
        self.assertEqual(paths, {".foldertimeignore", "keep.tmp", "ok.txt"})

    def test_meta_folder_is_never_tracked(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "a")
        res = repo.snapshot()
        self.assertTrue(all(not p.startswith(".foldertime") for p in repo.snapshot_map(res["snapshot_id"])))


class TestObjectStore(TempCase):
    def test_roundtrip_and_dedup(self):
        repo, root = self.make_repo()
        text = "hello world\n" * 500
        write(root, "a.txt", text)
        write(root, "b.txt", text)  # same content, different name
        write(root, "c.bin", bytes(range(256)) * 4)
        res = repo.snapshot()
        self.assertEqual(res["file_count"], 3)
        files = repo.snapshot_map(res["snapshot_id"])
        self.assertEqual(files["a.txt"]["hash"], files["b.txt"]["hash"])
        info = repo.info()
        self.assertEqual(info["objects"], 2)  # one text object + one binary object
        self.assertEqual(repo.read_object(files["a.txt"]["hash"]).decode(), text)
        self.assertEqual(repo.read_object(files["c.bin"]["hash"]), bytes(range(256)) * 4)

    def test_compression_shrinks_repetitive_data(self):
        repo, root = self.make_repo()
        write(root, "big.txt", "abcabcabc" * 2000)
        res = repo.snapshot()
        digest = repo.snapshot_map(res["snapshot_id"])["big.txt"]["hash"]
        stored = repo.object_path(digest).stat().st_size
        self.assertLess(stored, 6000)
        self.assertEqual(repo.read_object(digest), b"abcabcabc" * 2000)

    def test_missing_object_raises(self):
        repo, _root = self.make_repo()
        with self.assertRaises(FoldertimeError):
            repo.read_object("0" * 64)


class TestSnapshots(TempCase):
    def test_first_snapshot(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "one")
        write(root, "notes/b.md", "two")
        res = repo.snapshot(message="first")
        self.assertTrue(res["changed"])
        self.assertEqual(res["added"], 2)
        self.assertEqual(res["modified"], 0)
        self.assertEqual(res["deleted"], 0)
        self.assertEqual(res["file_count"], 2)
        self.assertRegex(res["snapshot_id"], r"^\d{8}-\d{6}-[0-9a-f]{4}$")
        self.assertEqual(res["message"], "first")
        snaps = repo.list_snapshots()
        self.assertEqual(len(snaps), 1)
        self.assertEqual(snaps[0]["kind"], "manual")
        self.assertIsNone(snaps[0]["parent_id"])

    def test_no_change_does_not_create_snapshot(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "one")
        first = repo.snapshot()
        second = repo.snapshot()
        self.assertFalse(second["changed"])
        self.assertEqual(second["snapshot_id"], first["snapshot_id"])
        self.assertEqual(len(repo.list_snapshots()), 1)

    def test_allow_empty_creates_snapshot(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "one")
        repo.snapshot()
        res = repo.snapshot(allow_empty=True, message="empty checkpoint")
        self.assertTrue(res["changed"])
        self.assertEqual(res["added"] + res["modified"] + res["deleted"], 0)
        self.assertEqual(len(repo.list_snapshots()), 2)

    def test_add_modify_delete_counts(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "one")
        write(root, "b.txt", "two")
        write(root, "dir/c.txt", "three")
        s1 = repo.snapshot(message="one")
        write(root, "a.txt", "one changed")
        delete(root, "b.txt")
        write(root, "dir/new.txt", "new")
        s2 = repo.snapshot(message="two")
        self.assertEqual((s2["added"], s2["modified"], s2["deleted"]), (1, 1, 1))
        self.assertEqual(s2["parent_id"], s1["snapshot_id"])
        files2 = repo.snapshot_map(s2["snapshot_id"])
        self.assertEqual(set(files2), {"a.txt", "dir/c.txt", "dir/new.txt"})
        self.assertEqual(repo.read_object(files2["a.txt"]["hash"]), b"one changed")

    def test_rewrite_with_same_content_is_not_modified(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "same")
        s1 = repo.snapshot()
        write(root, "a.txt", "same")  # new mtime, same bytes
        s2 = repo.snapshot()
        self.assertFalse(s2["changed"])
        self.assertEqual(s2["snapshot_id"], s1["snapshot_id"])

    def test_force_rehash_still_detects_nothing_when_identical(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "same")
        repo.snapshot()
        write(root, "a.txt", "same")
        res = repo.snapshot(force_hash=True)
        self.assertFalse(res["changed"])

    def test_large_files_are_skipped(self):
        repo, root = self.make_repo(max_file_size_mb=0.001)  # ~1 KB
        write(root, "small.txt", "x" * 100)
        write(root, "big.bin", "x" * 5000)
        res = repo.snapshot()
        self.assertEqual(res["skipped_large"], 1)
        self.assertEqual(res["file_count"], 1)
        self.assertIn("small.txt", repo.snapshot_map(res["snapshot_id"]))

    def test_symlinks_are_skipped(self):
        repo, root = self.make_repo()
        write(root, "real.txt", "hello")
        try:
            os.symlink(root / "real.txt", root / "link.txt")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not supported here")
        res = repo.snapshot()
        self.assertEqual(res["file_count"], 1)
        self.assertIn("real.txt", repo.snapshot_map(res["snapshot_id"]))

    def test_ignored_directories_are_not_walked(self):
        repo, root = self.make_repo()
        write(root, "keep.txt", "k")
        write(root, "node_modules/pkg/index.js", "js")
        write(root, ".git/config", "git")
        write(root, "__pycache__/x.pyc", "pyc")
        res = repo.snapshot()
        self.assertEqual(res["file_count"], 1)
        self.assertEqual(res["skipped_large"], 0)

    def test_empty_directories_are_not_tracked(self):
        repo, root = self.make_repo()
        (root / "empty" / "nested").mkdir(parents=True)
        write(root, "a.txt", "a")
        res = repo.snapshot()
        self.assertEqual(res["file_count"], 1)

    def test_resolve_snapshot(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "one")
        s1 = repo.snapshot(created_at=1_700_000_000.0)
        write(root, "a.txt", "two")
        s2 = repo.snapshot(created_at=1_700_000_060.0)
        self.assertEqual(repo.resolve_snapshot_row("latest")["id"], s2["snapshot_id"])
        self.assertEqual(repo.resolve_snapshot_row(s1["snapshot_id"])["id"], s1["snapshot_id"])
        self.assertEqual(repo.resolve_snapshot_row(s1["snapshot_id"][:15])["id"], s1["snapshot_id"])
        with self.assertRaises(SnapshotNotFound):
            repo.resolve_snapshot_row("nope")
        with self.assertRaises(SnapshotNotFound):
            repo.resolve_snapshot_row("29600101")

    def test_resolve_without_snapshots(self):
        repo, _root = self.make_repo()
        with self.assertRaises(SnapshotNotFound):
            repo.resolve_snapshot_row("latest")

    def test_ambiguous_prefix(self):
        repo, _root = self.make_repo()
        with repo._db() as conn:
            for sid in ("20260101-000000-aaaa", "20260101-000000-aabb"):
                conn.execute(
                    "INSERT INTO snapshots(id, created_at, message, kind) VALUES (?,?,?,?)",
                    (sid, 1000.0, "x", "manual"),
                )
        with self.assertRaises(SnapshotNotFound) as ctx:
            repo.resolve_snapshot_row("20260101-000000-aa")
        self.assertIn("Ambiguous", str(ctx.exception))

    def test_previous_snapshot_and_ordering(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "1")
        s1 = repo.snapshot(created_at=1000.0)
        write(root, "a.txt", "2")
        s2 = repo.snapshot(created_at=2000.0)
        write(root, "a.txt", "3")
        s3 = repo.snapshot(created_at=3000.0)
        self.assertEqual([s["id"] for s in repo.list_snapshots()], [s3["snapshot_id"], s2["snapshot_id"], s1["snapshot_id"]])
        row = repo.resolve_snapshot_row(s3["snapshot_id"])
        self.assertEqual(repo.previous_snapshot(row)["id"], s2["snapshot_id"])
        row = repo.resolve_snapshot_row(s1["snapshot_id"])
        self.assertIsNone(repo.previous_snapshot(row))

    def test_kinds_get_default_messages(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "1")
        s = repo.snapshot(kind="auto", created_at=1000.0)
        self.assertEqual(s["message"], "auto snapshot")
        write(root, "a.txt", "2")
        s2 = repo.snapshot(kind="pre-restore", created_at=2000.0)
        self.assertEqual(s2["message"], "before restore")


class TestWorkdirAndDiff(TempCase):
    def _history(self):
        repo, root = self.make_repo()
        write(root, "notes/a.txt", "line1\nline2\nline3\n")
        write(root, "gone.txt", "bye\n")
        write(root, "image.bin", b"\x00\x01\x02\x03")
        s1 = repo.snapshot(message="one", created_at=1000.0)
        write(root, "notes/a.txt", "line1\nline2 changed\nline3\nline4\n")
        write(root, "new.txt", "hello\nworld\n")
        delete(root, "gone.txt")
        s2 = repo.snapshot(message="two", created_at=2000.0)
        return repo, root, s1, s2

    def test_workdir_changes(self):
        repo, root, _s1, s2 = self._history()
        wd = repo.workdir_changes()
        self.assertEqual(wd["latest"], s2["snapshot_id"])
        self.assertEqual(wd["changes"], [])
        write(root, "new.txt", "hello\nworld\nmore\n")
        write(root, "extra.md", "x")
        wd = repo.workdir_changes()
        by_path = {c["path"]: c["status"] for c in wd["changes"]}
        self.assertEqual(by_path, {"new.txt": "modified", "extra.md": "added"})

    def test_diff_refs_and_file_details(self):
        repo, _root, s1, s2 = self._history()
        res = repo.diff_refs(s1["snapshot_id"], s2["snapshot_id"])
        by_path = {c["path"]: c["status"] for c in res["files"]}
        self.assertEqual(
            by_path,
            {"notes/a.txt": "modified", "gone.txt": "deleted", "new.txt": "added"},
        )
        d = repo.diff_file(s1["snapshot_id"], s2["snapshot_id"], "notes/a.txt")
        self.assertEqual(d["status"], "modified")
        self.assertEqual(d["additions"], 2)
        self.assertEqual(d["deletions"], 1)
        self.assertIn("+line4", d["diff"])
        self.assertIn("-line2", d["diff"])
        self.assertIn("+line2 changed", d["diff"])

        added = repo.diff_file(s1["snapshot_id"], s2["snapshot_id"], "new.txt")
        self.assertEqual(added["status"], "added")
        self.assertEqual(added["additions"], 2)
        self.assertEqual(added["deletions"], 0)

        removed = repo.diff_file(s1["snapshot_id"], s2["snapshot_id"], "gone.txt")
        self.assertEqual(removed["status"], "deleted")
        self.assertEqual(removed["deletions"], 1)

        binary = repo.diff_file(s1["snapshot_id"], s2["snapshot_id"], "image.bin")
        self.assertEqual(binary["status"], "unchanged")

        same = repo.diff_file(s2["snapshot_id"], s2["snapshot_id"], "new.txt")
        self.assertEqual(same["status"], "unchanged")
        self.assertEqual(same["diff"], "")

    def test_diff_binary_modified(self):
        repo, root = self.make_repo()
        write(root, "data.bin", b"\x00\x01\x02")
        s1 = repo.snapshot(created_at=1000.0)
        write(root, "data.bin", b"\x00\x01\x03\x04")
        s2 = repo.snapshot(created_at=2000.0)
        d = repo.diff_file(s1["snapshot_id"], s2["snapshot_id"], "data.bin")
        self.assertEqual(d["status"], "modified")
        self.assertTrue(d["binary"])
        self.assertEqual(d["diff"], "")

    def test_diff_to_workdir(self):
        repo, root, _s1, s2 = self._history()
        write(root, "new.txt", "hello\nthere\n")
        d = repo.diff_file(s2["snapshot_id"], WORKDIR, "new.txt")
        self.assertEqual(d["status"], "modified")
        self.assertIn("+there", d["diff"])
        self.assertIn("-world", d["diff"])
        fresh = repo.diff_refs(s2["snapshot_id"], WORKDIR)
        self.assertEqual([c["path"] for c in fresh["files"]], ["new.txt"])

    def test_diff_file_missing_on_both_sides_raises(self):
        repo, _root, s1, s2 = self._history()
        with self.assertRaises(FoldertimeError):
            repo.diff_file(s1["snapshot_id"], s2["snapshot_id"], "never-existed.txt")

    def test_large_text_not_diffed(self):
        repo, root = self.make_repo()
        write(root, "big.txt", "a" * 10)
        s1 = repo.snapshot(created_at=1000.0)
        write(root, "big.txt", "b" * (2 * 1024 * 1024 + 10))
        s2 = repo.snapshot(created_at=2000.0)
        d = repo.diff_file(s1["snapshot_id"], s2["snapshot_id"], "big.txt")
        self.assertTrue(d["too_large"])
        self.assertEqual(d["diff"], "")

    def test_file_timeline(self):
        repo, _root, s1, s2 = self._history()
        timeline = repo.file_timeline("notes/a.txt")
        self.assertEqual([v["snapshot_id"] for v in timeline], [s2["snapshot_id"], s1["snapshot_id"]])
        self.assertEqual([v["status"] for v in timeline], ["modified", "added"])
        gone = repo.file_timeline("gone.txt")
        self.assertEqual(len(gone), 1)  # only exists in s1


class TestRestore(TempCase):
    def _repo_with_history(self):
        repo, root = self.make_repo()
        write(root, "docs/a.txt", "alpha v1\n")
        write(root, "docs/b.txt", "beta v1\n")
        write(root, "keep.bin", b"\x00\xff\x10")
        write(root, "script.sh", "#!/bin/sh\necho hi\n")
        os.chmod(root / "script.sh", 0o755)
        s1 = repo.snapshot(message="v1", created_at=1000.0)
        write(root, "docs/a.txt", "alpha v2\nalpha v2b\n")
        delete(root, "docs/b.txt")
        write(root, "docs/new.txt", "new file\n")
        write(root, "other/deep/file.txt", "deep\n")
        s2 = repo.snapshot(message="v2", created_at=2000.0)
        return repo, root, s1, s2

    def test_full_restore_rolls_back_and_creates_safety_snapshot(self):
        repo, root, s1, _s2 = self._repo_with_history()
        write(root, "draft.txt", "unsaved work\n")  # not in any snapshot yet
        res = repo.restore(s1["snapshot_id"])
        self.assertTrue(res["changed"])
        self.assertEqual(res["restored"], 2)  # a.txt restored, b.txt restored
        self.assertEqual(res["deleted"], 3)  # new.txt, other/deep/file.txt, draft.txt
        self.assertEqual((root / "docs/a.txt").read_text(), "alpha v1\n")
        self.assertEqual((root / "docs/b.txt").read_text(), "beta v1\n")
        self.assertFalse((root / "docs/new.txt").exists())
        self.assertFalse((root / "other").exists())
        self.assertFalse((root / "draft.txt").exists())
        self.assertTrue((root / "keep.bin").exists())
        if os.name != "nt":  # POSIX permission bits are not meaningful on Windows
            self.assertEqual((root / "script.sh").stat().st_mode & 0o777, 0o755)
        # A safety snapshot of the pre-restore state exists and is the latest.
        latest = repo.latest_snapshot()
        self.assertEqual(latest["kind"], "pre-restore")
        self.assertEqual(latest["id"], res["pre_snapshot"])
        self.assertEqual(
            set(repo.snapshot_map(latest["id"])),
            {"docs/a.txt", "keep.bin", "script.sh", "docs/new.txt", "other/deep/file.txt", "draft.txt"},
        )
        # Undo by restoring the safety snapshot.
        undone = repo.restore(latest["id"])
        self.assertTrue(undone["changed"])
        self.assertEqual((root / "docs/a.txt").read_text(), "alpha v2\nalpha v2b\n")
        self.assertEqual((root / "draft.txt").read_text(), "unsaved work\n")
        self.assertTrue((root / "docs/new.txt").exists())
        self.assertTrue((root / "other/deep/file.txt").exists())
        self.assertFalse((root / "docs/b.txt").exists())

    def test_full_restore_is_noop_when_identical(self):
        repo, root, _s1, s2 = self._repo_with_history()
        count_before = len(repo.list_snapshots())
        res = repo.restore(s2["snapshot_id"])
        self.assertFalse(res["changed"])
        self.assertEqual(len(repo.list_snapshots()), count_before)

    def test_dry_run_changes_nothing(self):
        repo, root, s1, _s2 = self._repo_with_history()
        count_before = len(repo.list_snapshots())
        res = repo.restore(s1["snapshot_id"], dry_run=True)
        self.assertTrue(res["dry_run"])
        self.assertEqual(res["restored"], 2)
        self.assertGreaterEqual(res["deleted"], 2)
        self.assertEqual(len(repo.list_snapshots()), count_before)
        self.assertEqual((root / "docs/a.txt").read_text(), "alpha v2\nalpha v2b\n")
        self.assertTrue((root / "docs/new.txt").exists())
        self.assertIn({"path": "docs/new.txt", "action": "delete"}, res["files"])

    def test_single_file_restore(self):
        repo, root, s1, s2 = self._repo_with_history()
        # The working folder still matches s2, so no extra safety snapshot is needed —
        # s2 itself is the undo point.
        res = repo.restore(s1["snapshot_id"], path="docs/a.txt")
        self.assertTrue(res["changed"])
        self.assertEqual(res["restored"], 1)
        self.assertEqual(res["deleted"], 0)
        self.assertIsNone(res["pre_snapshot"])
        self.assertEqual((root / "docs/a.txt").read_text(), "alpha v1\n")
        self.assertEqual((root / "docs/new.txt").read_text(), "new file\n")  # untouched
        self.assertEqual(repo.latest_snapshot()["id"], s2["snapshot_id"])
        # Undo by restoring the file from s2.
        repo.restore(s2["snapshot_id"], path="docs/a.txt")
        self.assertEqual((root / "docs/a.txt").read_text(), "alpha v2\nalpha v2b\n")

    def test_single_file_restore_creates_safety_snapshot_when_dirty(self):
        repo, root, s1, _s2 = self._repo_with_history()
        write(root, "docs/a.txt", "alpha v3 unsaved\n")
        res = repo.restore(s1["snapshot_id"], path="docs/a.txt")
        self.assertTrue(res["changed"])
        self.assertIsNotNone(res["pre_snapshot"])
        latest = repo.latest_snapshot()
        self.assertEqual(latest["kind"], "pre-restore")
        self.assertEqual(latest["id"], res["pre_snapshot"])
        self.assertEqual(latest["message"], "Before restoring docs/a.txt from " + s1["snapshot_id"])
        self.assertEqual((root / "docs/a.txt").read_text(), "alpha v1\n")

    def test_single_file_restore_noop_when_identical(self):
        repo, _root, s1, s2 = self._repo_with_history()
        repo.restore(s1["snapshot_id"], path="docs/a.txt")
        res = repo.restore(s1["snapshot_id"], path="docs/a.txt")
        self.assertFalse(res["changed"])

    def test_restore_deleted_file_comes_back(self):
        repo, root, s1, _s2 = self._repo_with_history()
        self.assertFalse((root / "docs/b.txt").exists())
        res = repo.restore(s1["snapshot_id"], path="docs/b.txt")
        self.assertEqual(res["restored"], 1)
        self.assertEqual((root / "docs/b.txt").read_text(), "beta v1\n")

    def test_restore_missing_file_raises(self):
        repo, _root, s1, _s2 = self._repo_with_history()
        with self.assertRaises(FoldertimeError):
            repo.restore(s1["snapshot_id"], path="does/not/exist.txt")
        with self.assertRaises(ValueError):
            repo.restore(s1["snapshot_id"], path="../../etc/passwd")

    def test_restore_handles_file_to_directory_conflicts(self):
        repo, root = self.make_repo()
        write(root, "thing", "i am a file\n")
        s1 = repo.snapshot(created_at=1000.0)
        delete(root, "thing")
        write(root, "thing/inner.txt", "i am inside a directory\n")
        s2 = repo.snapshot(created_at=2000.0)
        self.assertTrue((root / "thing").is_dir())
        res = repo.restore(s1["snapshot_id"])
        self.assertTrue(res["changed"])
        self.assertTrue((root / "thing").is_file())
        self.assertEqual((root / "thing").read_text(), "i am a file\n")
        # And back again: a file must become a directory.
        res = repo.restore(s2["snapshot_id"])
        self.assertTrue(res["changed"])
        self.assertEqual((root / "thing/inner.txt").read_text(), "i am inside a directory\n")

    def test_restore_does_not_touch_ignored_files(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "a")
        s1 = repo.snapshot(created_at=1000.0)
        write(root, "a.txt", "a2")
        write(root, "node_modules/x/index.js", "ignored")
        repo.snapshot(created_at=2000.0)
        repo.restore(s1["snapshot_id"])
        self.assertTrue((root / "node_modules/x/index.js").exists())
        # Restoring to s1 does not delete ignored files, and the pre-restore
        # snapshot also excludes them.
        self.assertNotIn("node_modules/x/index.js", repo.snapshot_map(repo.latest_snapshot()["id"]))

    def test_restore_preserves_mtime_and_mode(self):
        repo, root = self.make_repo()
        p = write(root, "x.sh", "echo x\n")
        os.chmod(p, 0o754)
        before_ns = p.stat().st_mtime_ns
        s1 = repo.snapshot(created_at=1000.0)
        write(root, "x.sh", "changed\n")
        os.chmod(p, 0o600)
        repo.restore(s1["snapshot_id"], path="x.sh")
        st = p.stat()
        self.assertEqual(st.st_mtime_ns, before_ns)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(st.st_mode), 0o754)


class TestGC(TempCase):
    def _many_snapshots(self, repo, root):
        now = time.time()
        # A deterministic local-noon timestamp that is always within 24h of now.
        base = datetime.fromtimestamp(now).replace(hour=12, minute=0, second=0, microsecond=0).timestamp()
        if base > now:
            base -= 86400
        # old snapshot (10 days ago)
        write(root, "a.txt", "old unique content")
        s_old = repo.snapshot(message="old", created_at=now - 10 * 86400)
        # two snapshots on the same recent day, inside the last 24 hours
        write(root, "a.txt", "today v1")
        s_today1 = repo.snapshot(message="today1", created_at=base - 600)
        write(root, "b.txt", "brand new file")
        s_today2 = repo.snapshot(message="today2", created_at=base - 60)
        return s_old, s_today1, s_today2

    def test_gc_removes_old_snapshots_and_unused_objects(self):
        repo, root = self.make_repo()
        s_old, s_today1, s_today2 = self._many_snapshots(repo, root)
        old_hash = repo.snapshot_map(s_old["snapshot_id"])["a.txt"]["hash"]
        self.assertTrue(repo.object_path(old_hash).is_file())
        res = repo.gc(keep_last=1, keep_days=1)
        self.assertEqual(res["snapshots_removed"], 2)
        self.assertEqual([s["id"] for s in repo.list_snapshots()], [s_today2["snapshot_id"]])
        self.assertFalse(repo.object_path(old_hash).is_file())
        with repo._db() as conn:
            remaining_hashes = [r["hash"] for r in conn.execute("SELECT hash FROM objects")]
        self.assertNotIn(old_hash, remaining_hashes)
        # remaining snapshot is intact
        self.assertEqual(repo.read_object(repo.snapshot_map(s_today2["snapshot_id"])["b.txt"]["hash"]), b"brand new file")

    def test_gc_keeps_last_n(self):
        repo, root = self.make_repo()
        for i in range(5):
            write(root, "n.txt", f"v{i}")
            repo.snapshot(message=f"s{i}", created_at=1000.0 + i * 100)
        res = repo.gc(keep_last=2, keep_days=0)
        self.assertEqual(res["snapshots_removed"], 3)
        self.assertEqual([s["message"] for s in repo.list_snapshots()], ["s4", "s3"])
        self.assertEqual(res["kept"], 2)

    def test_gc_dry_run_changes_nothing(self):
        repo, root = self.make_repo()
        for i in range(4):
            write(root, "n.txt", f"v{i}")
            repo.snapshot(message=f"s{i}", created_at=1000.0 + i * 100)
        before = len(repo.list_snapshots())
        res = repo.gc(keep_last=1, keep_days=0, dry_run=True)
        self.assertEqual(res["snapshots_removed"], 3)
        self.assertEqual(len(repo.list_snapshots()), before)

    def test_gc_never_removes_all_snapshots(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "a")
        repo.snapshot()
        res = repo.gc(keep_last=0, keep_days=0)
        self.assertEqual(res["snapshots_removed"], 0)
        self.assertEqual(len(repo.list_snapshots()), 1)

    def test_gc_removes_orphan_object_files(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "a")
        s1 = repo.snapshot()
        h = repo.snapshot_map(s1["snapshot_id"])["a.txt"]["hash"]
        orphan = repo.object_path("f" * 64)
        orphan.parent.mkdir(parents=True, exist_ok=True)
        orphan.write_bytes(b"Rjunk")
        tmp = repo.object_path(h).with_name(repo.object_path(h).name + ".tmp-1-abc")
        tmp.write_bytes(b"junk")
        res = repo.gc(keep_last=5, keep_days=30)
        self.assertFalse(orphan.exists())
        self.assertFalse(tmp.exists())
        self.assertTrue(repo.object_path(h).is_file())
        self.assertGreaterEqual(res["freed_bytes"], len(b"Rjunk"))


class TestInfo(TempCase):
    def test_info_statistics(self):
        repo, root = self.make_repo()
        write(root, "a.txt", "hello" * 100)
        write(root, "b.txt", "hello" * 100)
        repo.snapshot()
        info = repo.info()
        self.assertEqual(info["snapshots"], 1)
        self.assertEqual(info["tracked_files"], 2)
        self.assertEqual(info["objects"], 1)
        self.assertEqual(info["logical_bytes"], 1000)
        self.assertEqual(info["unique_bytes"], 500)
        self.assertGreater(info["disk_bytes"], 0)
        self.assertIsNotNone(info["first_snapshot_at"])
        self.assertEqual(info["last_snapshot"]["file_count"], 2)

    def test_info_empty_repo(self):
        repo, _root = self.make_repo()
        info = repo.info()
        self.assertEqual(info["snapshots"], 0)
        self.assertIsNone(info["last_snapshot"])
        self.assertEqual(info["tracked_files"], 0)


if __name__ == "__main__":
    unittest.main()
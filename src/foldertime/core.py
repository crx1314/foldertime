"""Core engine for Foldertime.

A repository is a hidden ``.foldertime`` folder inside the folder being
tracked.  It holds:

* ``index.db``  – SQLite index (snapshots, files, objects)
* ``objects/``  – content-addressed, zlib-compressed file contents
* ``config.json`` – user settings
* ``lock``      – advisory lock file

Everything here uses the Python standard library only.
"""

from __future__ import annotations

import difflib
import fnmatch
import hashlib
import json
import os
import secrets
import sqlite3
import stat as stat_mod
import time
import zlib
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path, PurePosixPath

from .util import human_size

REPO_DIRNAME = ".foldertime"
IGNORE_FILE = ".foldertimeignore"
WORKDIR = "workdir"
TEXT_DIFF_LIMIT = 2 * 1024 * 1024  # don't line-diff text files larger than this
PREVIEW_LIMIT = 512 * 1024
MAX_DIFF_LINES = 2000

# Ignored everywhere unless a user pattern (``!``) re-includes them.
DEFAULT_IGNORES = [
    ".foldertime",
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".DS_Store",
    "Thumbs.db",
    "*.pyc",
]

DEFAULT_CONFIG = {
    "version": 1,
    "max_file_size_mb": 50,
    "watch": {"interval": 15, "quiet_seconds": 3, "min_gap_seconds": 60},
    "ignore": [],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    parent_id TEXT,
    kind TEXT NOT NULL DEFAULT 'manual',
    file_count INTEGER NOT NULL DEFAULT 0,
    total_size INTEGER NOT NULL DEFAULT 0,
    added INTEGER NOT NULL DEFAULT 0,
    modified INTEGER NOT NULL DEFAULT 0,
    deleted INTEGER NOT NULL DEFAULT 0,
    bytes_added INTEGER NOT NULL DEFAULT 0,
    skipped_large INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS files (
    snapshot_id TEXT NOT NULL,
    path TEXT NOT NULL,
    hash TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    mode INTEGER NOT NULL,
    PRIMARY KEY (snapshot_id, path)
);
CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);
CREATE INDEX IF NOT EXISTS idx_files_hash ON files(hash);
CREATE TABLE IF NOT EXISTS objects (
    hash TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    stored_size INTEGER NOT NULL,
    created_at REAL NOT NULL
);
"""


class FoldertimeError(Exception):
    """Base class for expected, user-facing errors."""


class NotARepository(FoldertimeError):
    pass


class SnapshotNotFound(FoldertimeError):
    pass


# ---------------------------------------------------------------------------
# Ignore rules
# ---------------------------------------------------------------------------

def _glob_match(rel: str, pat: str) -> bool:
    if "/" in pat:
        try:
            return PurePosixPath(rel).match(pat)
        except ValueError:
            return False
    return any(fnmatch.fnmatchcase(part, pat) for part in rel.split("/"))


def _pattern_match(rel: str, is_dir: bool, pat: str, dir_only: bool) -> bool:
    if dir_only:
        parts = rel.split("/")
        upper = len(parts) if is_dir else len(parts) - 1
        candidates = ["/".join(parts[:i]) for i in range(1, upper + 1)]
        return any(_glob_match(c, pat) for c in candidates)
    return _glob_match(rel, pat)


def is_ignored(rel: str, is_dir: bool, patterns) -> bool:
    """Evaluate patterns in order; a later match wins (``!`` negates)."""
    ignored = False
    for raw in patterns:
        pat = raw.strip()
        if not pat or pat.startswith("#"):
            continue
        negate = pat.startswith("!")
        if negate:
            pat = pat[1:].strip()
        dir_only = pat.endswith("/")
        if dir_only:
            pat = pat.rstrip("/")
        if not pat:
            continue
        if _pattern_match(rel, is_dir, pat, dir_only):
            ignored = not negate
    return ignored


def has_negations(patterns) -> bool:
    return any(p.strip().startswith("!") for p in patterns)


# ---------------------------------------------------------------------------
# Paths and small helpers
# ---------------------------------------------------------------------------

def normalize_rel_path(path: str) -> str:
    """Validate a workspace-relative POSIX path and return it normalized."""
    if not isinstance(path, str):
        raise ValueError("path must be a string")
    p = path.replace("\\", "/").strip()
    if not p:
        raise ValueError("path is empty")
    if p.startswith("/") or (len(p) >= 2 and p[1] == ":"):
        raise ValueError("absolute paths are not allowed")
    parts = [part for part in p.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"unsafe relative path: {path!r}")
    return "/".join(parts)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def diff_maps(a: dict, b: dict) -> list:
    """Compare two ``{path: {"hash", "size"}}`` maps."""
    out = []
    for path in sorted(set(a) | set(b)):
        if path not in a:
            out.append({"path": path, "status": "added", "old_size": 0, "new_size": int(b[path].get("size", 0))})
        elif path not in b:
            out.append({"path": path, "status": "deleted", "old_size": int(a[path].get("size", 0)), "new_size": 0})
        elif a[path]["hash"] != b[path]["hash"]:
            out.append({"path": path, "status": "modified", "old_size": int(a[path].get("size", 0)), "new_size": int(b[path].get("size", 0))})
    return out


def count_statuses(changes) -> dict:
    counts = {"added": 0, "modified": 0, "deleted": 0}
    for c in changes:
        counts[c["status"]] += 1
    return counts


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------

class Repo:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.meta = self.root / REPO_DIRNAME
        self.objects_dir = self.meta / "objects"
        self.db_path = self.meta / "index.db"
        self.config_path = self.meta / "config.json"

    # -- lifecycle ---------------------------------------------------------

    @classmethod
    def init(cls, path, max_file_size_mb=None) -> "Repo":
        root = Path(path).expanduser().resolve()
        if root.exists() and not root.is_dir():
            raise FoldertimeError(f"Not a folder: {root}")
        root.mkdir(parents=True, exist_ok=True)
        meta = root / REPO_DIRNAME
        if (meta / "index.db").exists():
            raise FoldertimeError(f"Already a Foldertime folder: {root}")
        (meta / "objects").mkdir(parents=True, exist_ok=True)
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        if max_file_size_mb is not None:
            cfg["max_file_size_mb"] = float(max_file_size_mb)
        repo = cls(root)
        repo.save_config(cfg)
        with repo._db() as conn:
            conn.executescript(SCHEMA)
        return repo

    @classmethod
    def find(cls, path=".") -> "Repo":
        p = Path(path).expanduser().resolve()
        if p.is_file():
            p = p.parent
        for cur in [p, *p.parents]:
            if (cur / REPO_DIRNAME / "index.db").is_file():
                return cls(cur)
        raise NotARepository(
            f"Not a Foldertime folder (or any parent folder): {p}\n"
            f"Run `foldertime init` in the folder you want to track first."
        )

    @classmethod
    def exists_at(cls, path) -> bool:
        return (Path(path).expanduser().resolve() / REPO_DIRNAME / "index.db").is_file()

    # -- database ----------------------------------------------------------

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    @contextmanager
    def _db(self):
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # -- locking -----------------------------------------------------------

    @contextmanager
    def lock(self, timeout: float = 30.0):
        self.meta.mkdir(parents=True, exist_ok=True)
        path = self.meta / "lock"
        fh = open(path, "a+b")
        deadline = time.monotonic() + timeout
        try:
            if os.name == "nt":
                import msvcrt

                while True:
                    try:
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() > deadline:
                            raise FoldertimeError("Another Foldertime process is busy with this folder. Try again in a moment.")
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    fh.seek(0)
                    try:
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
            else:
                import fcntl

                while True:
                    try:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError:
                        if time.monotonic() > deadline:
                            raise FoldertimeError("Another Foldertime process is busy with this folder. Try again in a moment.")
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()

    # -- config ------------------------------------------------------------

    def load_config(self) -> dict:
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        try:
            user = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            user = {}
        if not isinstance(user, dict):
            user = {}
        if "max_file_size_mb" in user:
            try:
                cfg["max_file_size_mb"] = float(user["max_file_size_mb"])
            except (TypeError, ValueError):
                pass
        watch = user.get("watch")
        if isinstance(watch, dict):
            for key in ("interval", "quiet_seconds", "min_gap_seconds"):
                if key in watch:
                    try:
                        cfg["watch"][key] = float(watch[key])
                    except (TypeError, ValueError):
                        pass
        if isinstance(user.get("ignore"), list):
            cfg["ignore"] = [str(p) for p in user["ignore"]]
        return cfg

    def save_config(self, cfg: dict) -> None:
        self.meta.mkdir(parents=True, exist_ok=True)
        tmp = self.config_path.with_name(self.config_path.name + f".tmp-{os.getpid()}")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.config_path)

    def ignore_patterns(self) -> list:
        cfg = self.load_config()
        patterns = list(DEFAULT_IGNORES) + [str(p) for p in cfg.get("ignore", [])]
        ignore_file = self.root / IGNORE_FILE
        try:
            lines = ignore_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#"):
                patterns.append(line)
        return patterns

    def max_file_bytes(self) -> int:
        cfg = self.load_config()
        try:
            return int(float(cfg.get("max_file_size_mb", 50)) * 1024 * 1024)
        except (TypeError, ValueError):
            return 50 * 1024 * 1024

    # -- workspace walking -------------------------------------------------

    def iter_workspace(self, patterns=None):
        """Yield ``(rel_posix_path, full_path, lstat)`` for tracked candidates."""
        if patterns is None:
            patterns = self.ignore_patterns()
        negations = has_negations(patterns)
        root = str(self.root)
        for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
            rel_dir = os.path.relpath(dirpath, root)
            rel_dir = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")
            kept = []
            for d in sorted(dirnames):
                if not rel_dir and d == REPO_DIRNAME:
                    continue
                rel = f"{rel_dir}/{d}" if rel_dir else d
                if not negations and is_ignored(rel, True, patterns):
                    continue
                kept.append(d)
            dirnames[:] = kept
            for fn in sorted(filenames):
                if not rel_dir and fn == REPO_DIRNAME:
                    continue
                rel = f"{rel_dir}/{fn}" if rel_dir else fn
                if is_ignored(rel, False, patterns):
                    continue
                full = os.path.join(dirpath, fn)
                try:
                    st = os.lstat(full)
                except OSError:
                    continue
                if stat_mod.S_ISLNK(st.st_mode) or not stat_mod.S_ISREG(st.st_mode):
                    continue
                yield rel, full, st

    # -- object store ------------------------------------------------------

    def object_path(self, digest: str) -> Path:
        return self.objects_dir / digest[:2] / digest[2:]

    def store_object(self, conn, digest: str, data: bytes) -> int:
        """Store ``data`` (deduplicated). Returns the on-disk blob size."""
        path = self.object_path(digest)
        if path.is_file():
            row = conn.execute("SELECT stored_size FROM objects WHERE hash=?", (digest,)).fetchone()
            if row is not None:
                return int(row["stored_size"])
            size = path.stat().st_size
            conn.execute(
                "INSERT OR REPLACE INTO objects(hash, size, stored_size, created_at) VALUES (?,?,?,?)",
                (digest, len(data), size, time.time()),
            )
            return size
        compressed = zlib.compress(data, 6)
        blob = b"Z" + compressed if len(compressed) < len(data) else b"R" + data
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{secrets.token_hex(3)}")
        with open(tmp, "wb") as fh:
            fh.write(blob)
        os.replace(tmp, path)
        conn.execute(
            "INSERT OR REPLACE INTO objects(hash, size, stored_size, created_at) VALUES (?,?,?,?)",
            (digest, len(data), len(blob), time.time()),
        )
        return len(blob)

    def read_object(self, digest: str) -> bytes:
        path = self.object_path(digest)
        try:
            blob = path.read_bytes()
        except OSError:
            raise FoldertimeError(f"Missing data object {digest[:12]}… — the repository may be damaged.")
        if not blob:
            raise FoldertimeError(f"Empty data object {digest[:12]}… — the repository may be damaged.")
        tag, body = blob[:1], blob[1:]
        if tag == b"Z":
            try:
                return zlib.decompress(body)
            except zlib.error:
                raise FoldertimeError(f"Corrupt data object {digest[:12]}…")
        return body

    # -- snapshots ---------------------------------------------------------

    @staticmethod
    def _latest(conn):
        return conn.execute(
            "SELECT rowid AS seq, * FROM snapshots ORDER BY created_at DESC, seq DESC LIMIT 1"
        ).fetchone()

    def list_snapshots(self, limit=None) -> list:
        with self._db() as conn:
            sql = "SELECT rowid AS seq, * FROM snapshots ORDER BY created_at DESC, seq DESC"
            if limit:
                return [dict(r) for r in conn.execute(sql + " LIMIT ?", (int(limit),)).fetchall()]
            return [dict(r) for r in conn.execute(sql).fetchall()]

    def latest_snapshot(self):
        with self._db() as conn:
            row = self._latest(conn)
        return dict(row) if row else None

    def resolve_snapshot_row(self, ref):
        ref = (ref or "").strip()
        with self._db() as conn:
            if ref.lower() in ("", "latest", "head", "@"):
                row = self._latest(conn)
                if row is None:
                    raise SnapshotNotFound("No snapshots yet. Run `foldertime snap` first.")
                return dict(row)
            row = conn.execute(
                "SELECT rowid AS seq, * FROM snapshots WHERE id=?", (ref,)
            ).fetchone()
            if row is not None:
                return dict(row)
            rows = conn.execute(
                "SELECT rowid AS seq, * FROM snapshots WHERE id LIKE ? ORDER BY created_at DESC, seq DESC",
                (ref + "%",),
            ).fetchall()
            if len(rows) == 1:
                return dict(rows[0])
            if not rows:
                raise SnapshotNotFound(f"Snapshot not found: {ref}")
            raise SnapshotNotFound(f"Ambiguous snapshot id '{ref}' — it matches {len(rows)} snapshots. Use more characters.")

    def previous_snapshot(self, row):
        with self._db() as conn:
            prev = conn.execute(
                "SELECT rowid AS seq, * FROM snapshots "
                "WHERE (created_at < ?) OR (created_at = ? AND rowid < ?) "
                "ORDER BY created_at DESC, seq DESC LIMIT 1",
                (row["created_at"], row["created_at"], row["seq"]),
            ).fetchone()
        return dict(prev) if prev else None

    def snapshot_map(self, snapshot_id: str) -> dict:
        with self._db() as conn:
            rows = conn.execute(
                "SELECT path, hash, size, mtime_ns, mode FROM files WHERE snapshot_id=? ORDER BY path",
                (snapshot_id,),
            ).fetchall()
        return {
            r["path"]: {
                "hash": r["hash"],
                "size": int(r["size"]),
                "mtime_ns": int(r["mtime_ns"]),
                "mode": int(r["mode"]),
            }
            for r in rows
        }

    @staticmethod
    def _new_snapshot_id(conn, created_at: float) -> str:
        base = datetime.fromtimestamp(created_at).strftime("%Y%m%d-%H%M%S")
        for _ in range(50):
            sid = f"{base}-{secrets.token_hex(2)}"
            if conn.execute("SELECT 1 FROM snapshots WHERE id=?", (sid,)).fetchone() is None:
                return sid
        raise FoldertimeError("Could not allocate a snapshot id")

    def snapshot(self, message="", kind="manual", allow_empty=False, force_hash=False, created_at=None) -> dict:
        with self.lock():
            return self._snapshot_locked(
                message=message,
                kind=kind,
                allow_empty=allow_empty,
                force_hash=force_hash,
                created_at=created_at,
            )

    def _snapshot_locked(self, message="", kind="manual", allow_empty=False, force_hash=False, created_at=None) -> dict:
        t0 = time.time()
        max_bytes = self.max_file_bytes()
        patterns = self.ignore_patterns()
        with self._db() as conn:
            prev = self._latest(conn)
            prev_files = {}
            if prev is not None:
                prev_files = {
                    r["path"]: r
                    for r in conn.execute("SELECT * FROM files WHERE snapshot_id=?", (prev["id"],)).fetchall()
                }
            rows = []
            added = modified = unchanged = changed_paths = skipped_large = skipped_links = 0
            bytes_added = 0
            for rel, full, st in self.iter_workspace(patterns):
                if st.st_size > max_bytes:
                    skipped_large += 1
                    continue
                old = prev_files.get(rel)
                if old is not None and not force_hash and int(old["size"]) == st.st_size and int(old["mtime_ns"]) == st.st_mtime_ns:
                    digest = old["hash"]
                    unchanged += 1
                else:
                    try:
                        with open(full, "rb") as fh:
                            data = fh.read()
                    except OSError:
                        continue
                    digest = hashlib.sha256(data).hexdigest()
                    if old is not None and old["hash"] == digest:
                        unchanged += 1
                    else:
                        self.store_object(conn, digest, data)
                        bytes_added += len(data)
                        changed_paths += 1
                        if old is not None:
                            modified += 1
                        else:
                            added += 1
                rows.append((rel, digest, int(st.st_size), int(st.st_mtime_ns), stat_mod.S_IMODE(st.st_mode)))
            current_paths = {r[0] for r in rows}
            deleted = sum(1 for p in prev_files if p not in current_paths)
        total_size = sum(r[2] for r in rows)

        if prev is not None and added == 0 and modified == 0 and deleted == 0 and not allow_empty:
            return {
                "changed": False,
                "snapshot_id": prev["id"],
                "created_at": float(prev["created_at"]),
                "message": prev["message"],
                "kind": prev["kind"],
                "added": 0,
                "modified": 0,
                "deleted": 0,
                "unchanged": unchanged,
                "file_count": len(rows),
                "total_size": total_size,
                "bytes_added": 0,
                "skipped_large": skipped_large,
                "skipped_links": skipped_links,
                "duration_ms": int((time.time() - t0) * 1000),
            }

        created = float(created_at) if created_at is not None else time.time()
        with self._db() as conn:
            sid = self._new_snapshot_id(conn, created)
            duration_ms = int((time.time() - t0) * 1000)
            if not message:
                message = "auto snapshot" if kind == "auto" else ("before restore" if kind == "pre-restore" else "manual snapshot")
            conn.execute(
                "INSERT INTO snapshots(id, created_at, message, parent_id, kind, file_count, total_size, "
                "added, modified, deleted, bytes_added, skipped_large, duration_ms) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    sid,
                    created,
                    message,
                    prev["id"] if prev is not None else None,
                    kind,
                    len(rows),
                    total_size,
                    added,
                    modified,
                    deleted,
                    bytes_added,
                    skipped_large,
                    duration_ms,
                ),
            )
            conn.executemany(
                "INSERT INTO files(snapshot_id, path, hash, size, mtime_ns, mode) VALUES (?,?,?,?,?,?)",
                [(sid, *r) for r in rows],
            )
        return {
            "changed": True,
            "snapshot_id": sid,
            "created_at": created,
            "message": message,
            "kind": kind,
            "parent_id": prev["id"] if prev is not None else None,
            "added": added,
            "modified": modified,
            "deleted": deleted,
            "unchanged": unchanged,
            "file_count": len(rows),
            "total_size": total_size,
            "bytes_added": bytes_added,
            "skipped_large": skipped_large,
            "skipped_links": skipped_links,
            "duration_ms": duration_ms,
        }

    # -- working folder ----------------------------------------------------

    def current_file_map(self) -> dict:
        """Hash the working folder, reusing hashes from the latest snapshot when stat matches."""
        patterns = self.ignore_patterns()
        max_bytes = self.max_file_bytes()
        with self._db() as conn:
            latest = self._latest(conn)
            base = {}
            if latest is not None:
                base = {
                    r["path"]: r
                    for r in conn.execute(
                        "SELECT path, hash, size, mtime_ns FROM files WHERE snapshot_id=?", (latest["id"],)
                    ).fetchall()
                }
        out = {}
        for rel, full, st in self.iter_workspace(patterns):
            if st.st_size > max_bytes:
                continue
            old = base.get(rel)
            if old is not None and int(old["size"]) == st.st_size and int(old["mtime_ns"]) == st.st_mtime_ns:
                digest = old["hash"]
            else:
                try:
                    digest = sha256_file(Path(full))
                except OSError:
                    continue
            out[rel] = {
                "hash": digest,
                "size": int(st.st_size),
                "mtime_ns": int(st.st_mtime_ns),
                "mode": stat_mod.S_IMODE(st.st_mode),
            }
        return out

    def workdir_changes(self) -> dict:
        with self._db() as conn:
            latest = self._latest(conn)
        base = self.snapshot_map(latest["id"]) if latest is not None else {}
        cur = self.current_file_map()
        changes = diff_maps(base, cur)
        return {
            "latest": latest["id"] if latest is not None else None,
            "latest_created_at": float(latest["created_at"]) if latest is not None else None,
            "changes": changes,
            "counts": count_statuses(changes),
        }

    # -- reading history ---------------------------------------------------

    def file_map_for(self, ref: str) -> dict:
        if ref == WORKDIR:
            return self.current_file_map()
        row = self.resolve_snapshot_row(ref)
        return self.snapshot_map(row["id"])

    def read_ref_bytes(self, ref: str, rel: str):
        """Bytes of ``rel`` at ``ref`` (snapshot id or ``workdir``), or None when absent."""
        rel = normalize_rel_path(rel)
        if ref == WORKDIR:
            full = self.root.joinpath(*rel.split("/"))
            if full.is_symlink() or not full.is_file():
                return None
            try:
                return full.read_bytes()
            except OSError:
                return None
        row = self.resolve_snapshot_row(ref)
        with self._db() as conn:
            f = conn.execute(
                "SELECT hash FROM files WHERE snapshot_id=? AND path=?", (row["id"], rel)
            ).fetchone()
        if f is None:
            return None
        return self.read_object(f["hash"])

    def diff_file(self, from_ref: str, to_ref: str, rel: str, context: int = 3) -> dict:
        rel = normalize_rel_path(rel)
        a = self.read_ref_bytes(from_ref, rel)
        b = self.read_ref_bytes(to_ref, rel)
        if a is None and b is None:
            raise FoldertimeError(f"'{rel}' does not exist in either side of the comparison")
        if a is None:
            status = "added"
        elif b is None:
            status = "deleted"
        elif a == b:
            status = "unchanged"
        else:
            status = "modified"
        result = {
            "path": rel,
            "status": status,
            "old_size": len(a) if a is not None else 0,
            "new_size": len(b) if b is not None else 0,
            "binary": False,
            "too_large": False,
            "truncated": False,
            "diff": "",
            "additions": 0,
            "deletions": 0,
        }
        if status == "unchanged":
            return result
        if (a is not None and b"\x00" in a[:8192]) or (b is not None and b"\x00" in b[:8192]):
            result["binary"] = True
            return result
        if (a is not None and len(a) > TEXT_DIFF_LIMIT) or (b is not None and len(b) > TEXT_DIFF_LIMIT):
            result["too_large"] = True
            return result
        try:
            a_text = a.decode("utf-8") if a is not None else ""
            b_text = b.decode("utf-8") if b is not None else ""
        except UnicodeDecodeError:
            result["binary"] = True
            return result
        lines = list(
            difflib.unified_diff(
                a_text.splitlines(),
                b_text.splitlines(),
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
                lineterm="",
                n=context,
            )
        )
        additions = sum(1 for ln in lines if ln.startswith("+") and not ln.startswith("+++"))
        deletions = sum(1 for ln in lines if ln.startswith("-") and not ln.startswith("---"))
        result["additions"] = additions
        result["deletions"] = deletions
        if len(lines) > MAX_DIFF_LINES:
            result["truncated"] = True
            lines = lines[:MAX_DIFF_LINES] + ["… diff truncated …"]
        result["diff"] = "\n".join(lines)
        return result

    def diff_refs(self, from_ref: str, to_ref: str) -> dict:
        from_norm = WORKDIR if from_ref == WORKDIR else self.resolve_snapshot_row(from_ref)["id"]
        to_norm = WORKDIR if to_ref == WORKDIR else self.resolve_snapshot_row(to_ref)["id"]
        a = self.file_map_for(from_norm)
        b = self.file_map_for(to_norm)
        return {"from": from_norm, "to": to_norm, "files": diff_maps(a, b)}

    def file_timeline(self, rel: str) -> list:
        """Versions of ``rel`` across snapshots, newest first, marking changed ones."""
        rel = normalize_rel_path(rel)
        with self._db() as conn:
            rows = conn.execute(
                "SELECT f.snapshot_id, f.hash, f.size, s.created_at, s.message, s.kind "
                "FROM files f JOIN snapshots s ON s.id = f.snapshot_id "
                "WHERE f.path=? ORDER BY s.created_at ASC, s.rowid ASC",
                (rel,),
            ).fetchall()
        versions = []
        prev_hash = None
        for r in rows:
            changed = r["hash"] != prev_hash
            versions.append(
                {
                    "snapshot_id": r["snapshot_id"],
                    "created_at": float(r["created_at"]),
                    "message": r["message"],
                    "kind": r["kind"],
                    "hash": r["hash"],
                    "size": int(r["size"]),
                    "status": "added" if prev_hash is None else ("modified" if changed else "same"),
                }
            )
            prev_hash = r["hash"]
        versions.reverse()
        return versions

    # -- restore -----------------------------------------------------------

    def _atomic_write(self, rel: str, data: bytes, mode: int, mtime_ns: int) -> None:
        full = self.root.joinpath(*rel.split("/"))
        if full.is_dir() and not full.is_symlink():
            raise FoldertimeError(f"Cannot restore '{rel}': a folder with that name exists.")
        full.parent.mkdir(parents=True, exist_ok=True)
        tmp = full.with_name(f".{full.name}.foldertime-tmp-{secrets.token_hex(4)}")
        with open(tmp, "wb") as fh:
            fh.write(data)
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
        os.replace(tmp, full)
        try:
            os.utime(full, ns=(mtime_ns, mtime_ns))
        except OSError:
            pass

    def _prune_empty_parents(self, rel: str) -> None:
        """Remove empty folders left behind after a file was deleted."""
        parts = rel.split("/")[:-1]
        while parts:
            p = self.root.joinpath(*parts)
            try:
                if any(p.iterdir()):
                    break
                p.rmdir()
            except OSError:
                break
            parts.pop()

    def restore(self, target_ref: str, path=None, dry_run: bool = False) -> dict:
        """Restore ``path`` (single file) or the whole folder to ``target_ref``."""
        with self.lock():
            target = self.resolve_snapshot_row(target_ref)
            target_files = self.snapshot_map(target["id"])
            if path is not None:
                rel = normalize_rel_path(path)
                if rel not in target_files:
                    raise FoldertimeError(f"'{rel}' is not in snapshot {target['id']}")
                info = target_files[rel]
                current = self.read_ref_bytes(WORKDIR, rel)
                if current is not None and hashlib.sha256(current).hexdigest() == info["hash"]:
                    return {
                        "changed": False,
                        "snapshot": target["id"],
                        "pre_snapshot": None,
                        "path": rel,
                        "restored": 0,
                        "deleted": 0,
                        "dry_run": dry_run,
                    }
                if dry_run:
                    return {
                        "changed": True,
                        "snapshot": target["id"],
                        "pre_snapshot": None,
                        "path": rel,
                        "restored": 1,
                        "deleted": 0,
                        "dry_run": True,
                    }
                pre = self._snapshot_locked(
                    message=f"Before restoring {rel} from {target['id']}", kind="pre-restore"
                )
                self._atomic_write(rel, self.read_object(info["hash"]), info["mode"], info["mtime_ns"])
                return {
                    "changed": True,
                    "snapshot": target["id"],
                    "pre_snapshot": pre["snapshot_id"] if pre["changed"] else None,
                    "path": rel,
                    "restored": 1,
                    "deleted": 0,
                    "dry_run": False,
                }

            current_map = self.current_file_map()
            to_write = [
                p for p, info in sorted(target_files.items())
                if p not in current_map or current_map[p]["hash"] != info["hash"]
            ]
            to_delete = sorted(p for p in current_map if p not in target_files)
            if not to_write and not to_delete:
                return {
                    "changed": False,
                    "snapshot": target["id"],
                    "pre_snapshot": None,
                    "path": None,
                    "restored": 0,
                    "deleted": 0,
                    "dry_run": dry_run,
                }
            if dry_run:
                return {
                    "changed": True,
                    "snapshot": target["id"],
                    "pre_snapshot": None,
                    "path": None,
                    "restored": len(to_write),
                    "deleted": len(to_delete),
                    "dry_run": True,
                    "files": [{"path": p, "action": "restore"} for p in to_write]
                    + [{"path": p, "action": "delete"} for p in to_delete],
                }

            pre = self._snapshot_locked(message=f"Before restoring folder to {target['id']}", kind="pre-restore")
            for rel in to_delete:
                full = self.root.joinpath(*rel.split("/"))
                removed = False
                try:
                    if full.is_file() or full.is_symlink():
                        full.unlink()
                        removed = True
                except OSError:
                    pass
                if removed:
                    self._prune_empty_parents(rel)
            for rel in to_write:
                info = target_files[rel]
                data = self.read_object(info["hash"])
                self._atomic_write(rel, data, info["mode"], info["mtime_ns"])
            return {
                "changed": True,
                "snapshot": target["id"],
                "pre_snapshot": pre["snapshot_id"] if pre["changed"] else None,
                "path": None,
                "restored": len(to_write),
                "deleted": len(to_delete),
                "dry_run": False,
            }

    # -- maintenance -------------------------------------------------------

    def gc(self, keep_last: int = 50, keep_days: float = 30, dry_run: bool = False) -> dict:
        keep_last = max(1, int(keep_last))
        with self.lock():
            with self._db() as conn:
                snaps = conn.execute(
                    "SELECT rowid AS seq, * FROM snapshots ORDER BY created_at DESC, seq DESC"
                ).fetchall()
                keep = {s["id"] for s in snaps[:keep_last]}
                if keep_days and keep_days > 0:
                    cutoff = time.time() - float(keep_days) * 86400
                    seen_days = set()
                    for s in snaps:
                        if float(s["created_at"]) < cutoff:
                            continue
                        day = datetime.fromtimestamp(float(s["created_at"])).date()
                        if day not in seen_days:
                            seen_days.add(day)
                            keep.add(s["id"])
                doomed = [s for s in snaps if s["id"] not in keep]
                doomed_ids = [s["id"] for s in doomed]
                referenced = {
                    r["hash"] for r in conn.execute("SELECT DISTINCT hash FROM files").fetchall()
                }
                if doomed_ids:
                    placeholders = ",".join("?" for _ in doomed_ids)
                    surviving_hashes = {
                        r["hash"]
                        for r in conn.execute(
                            f"SELECT DISTINCT hash FROM files WHERE snapshot_id NOT IN ({placeholders})",
                            doomed_ids,
                        ).fetchall()
                    }
                    doomed_objects = [
                        r for r in conn.execute("SELECT hash, stored_size FROM objects").fetchall()
                        if r["hash"] not in surviving_hashes
                    ]
                else:
                    surviving_hashes = referenced
                    doomed_objects = []
                orphan_files = []
                if self.objects_dir.is_dir():
                    for p in self.objects_dir.glob("*/*"):
                        if not p.is_file():
                            continue
                        name = p.name
                        if ".tmp-" in name:
                            orphan_files.append((p, p.stat().st_size))
                            continue
                        digest = p.parent.name + name
                        if len(digest) == 64 and all(ch in "0123456789abcdef" for ch in digest):
                            if digest not in surviving_hashes:
                                orphan_files.append((p, p.stat().st_size))
                freed_bytes = sum(int(o["stored_size"]) for o in doomed_objects) + sum(sz for _, sz in orphan_files)
                result = {
                    "dry_run": bool(dry_run),
                    "snapshots_before": len(snaps),
                    "snapshots_removed": len(doomed),
                    "removed_ids": doomed_ids,
                    "objects_removed": len(doomed_objects) + len(orphan_files),
                    "freed_bytes": freed_bytes,
                    "kept": len(keep),
                }
                if dry_run:
                    return result
                if doomed_ids:
                    placeholders = ",".join("?" for _ in doomed_ids)
                    conn.execute(f"DELETE FROM files WHERE snapshot_id IN ({placeholders})", doomed_ids)
                    conn.execute(f"DELETE FROM snapshots WHERE id IN ({placeholders})", doomed_ids)
                for o in doomed_objects:
                    conn.execute("DELETE FROM objects WHERE hash=?", (o["hash"],))
                # also drop object rows that no snapshot references any more
                conn.execute("DELETE FROM objects WHERE hash NOT IN (SELECT DISTINCT hash FROM files)")
            for o in doomed_objects:
                try:
                    self.object_path(o["hash"]).unlink()
                except OSError:
                    pass
            for p, _ in orphan_files:
                try:
                    p.unlink()
                except OSError:
                    pass
            try:
                with self._db() as conn:
                    conn.execute("VACUUM")
            except sqlite3.Error:
                pass
            return result

    def info(self) -> dict:
        with self._db() as conn:
            n_snapshots = conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
            first = conn.execute(
                "SELECT created_at FROM snapshots ORDER BY created_at ASC, rowid ASC LIMIT 1"
            ).fetchone()
            latest = self._latest(conn)
            n_objects = conn.execute("SELECT COUNT(*) FROM objects").fetchone()[0]
            unique_bytes = 0
            logical_bytes = 0
            tracked_files = 0
            if latest is not None:
                logical_bytes = int(latest["total_size"])
                tracked_files = int(latest["file_count"])
                row = conn.execute(
                    "SELECT COALESCE(SUM(o.size), 0) AS s FROM objects o "
                    "WHERE o.hash IN (SELECT DISTINCT hash FROM files WHERE snapshot_id=?)",
                    (latest["id"],),
                ).fetchone()
                unique_bytes = int(row["s"])
        disk_bytes = 0
        if self.meta.is_dir():
            for p in self.meta.rglob("*"):
                if p.is_file():
                    try:
                        disk_bytes += p.stat().st_size
                    except OSError:
                        pass
        return {
            "root": str(self.root),
            "name": self.root.name,
            "repo_dir": str(self.meta),
            "snapshots": int(n_snapshots),
            "first_snapshot_at": float(first["created_at"]) if first is not None else None,
            "last_snapshot": dict(latest) if latest is not None else None,
            "tracked_files": tracked_files,
            "logical_bytes": logical_bytes,
            "unique_bytes": unique_bytes,
            "objects": int(n_objects),
            "disk_bytes": int(disk_bytes),
        }
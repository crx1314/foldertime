"""Local-only HTTP API + single-page UI for Foldertime.

The server binds to 127.0.0.1, serves one embedded HTML file and a small
JSON API.  Mutating endpoints require the ``X-Foldertime: 1`` header so a
random web page in your browser cannot trigger them (CSRF protection).
"""

from __future__ import annotations

import json
import mimetypes
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import __version__
from .core import (
    PREVIEW_LIMIT,
    WORKDIR,
    FoldertimeError,
    Repo,
    normalize_rel_path,
)
from .util import is_probably_text

UI_FILE = Path(__file__).with_name("ui.html")

# ``mimetypes.guess_type`` consults the Windows registry, which maps e.g. .csv
# to ``application/vnd.ms-excel``.  Pin the common text types so downloads get
# the same Content-Type on every platform.
_MIME_OVERRIDES = {
    ".csv": "text/csv",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".json": "application/json",
    ".jsonl": "application/jsonl",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
    ".toml": "text/plain",
    ".ini": "text/plain",
    ".cfg": "text/plain",
    ".conf": "text/plain",
    ".log": "text/plain",
    ".py": "text/x-python",
    ".js": "text/javascript",
    ".ts": "text/plain",
    ".tsx": "text/plain",
    ".jsx": "text/plain",
    ".sql": "text/plain",
    ".webp": "image/webp",
}


def guess_mime(path: str) -> str:
    """Return a platform-independent MIME type for a file path."""
    ext = Path(path).suffix.lower()
    if ext in _MIME_OVERRIDES:
        return _MIME_OVERRIDES[ext]
    return mimetypes.guess_type(path)[0] or "application/octet-stream"


class NotFound(FoldertimeError):
    """404."""


class BadRequest(FoldertimeError):
    """400."""


def _snapshot_json(row: dict) -> dict:
    return {
        "id": row["id"],
        "created_at": float(row["created_at"]),
        "message": row["message"],
        "kind": row["kind"],
        "parent_id": row.get("parent_id"),
        "file_count": int(row["file_count"]),
        "total_size": int(row["total_size"]),
        "added": int(row["added"]),
        "modified": int(row["modified"]),
        "deleted": int(row["deleted"]),
        "bytes_added": int(row["bytes_added"]),
        "skipped_large": int(row["skipped_large"]),
        "duration_ms": int(row["duration_ms"]),
    }


def _display_root(root: str) -> str:
    """Abbreviate the home directory to ``~`` so the UI header stays tidy."""
    try:
        home = str(Path.home())
    except Exception:  # pragma: no cover - defensive
        return root
    if root == home:
        return "~"
    if root.startswith(home + "/") or root.startswith(home + "\\"):
        return "~" + root[len(home):].replace("\\", "/")
    return root


def build_overview(repo: Repo) -> dict:
    info = repo.info()
    return {
        "name": info["name"],
        "root": info["root"],
        "root_display": _display_root(info["root"]),
        "version": __version__,
        "stats": {
            "snapshots": info["snapshots"],
            "tracked_files": info["tracked_files"],
            "logical_bytes": info["logical_bytes"],
            "unique_bytes": info["unique_bytes"],
            "objects": info["objects"],
            "disk_bytes": info["disk_bytes"],
            "first_snapshot_at": info["first_snapshot_at"],
        },
        "snapshots": [_snapshot_json(s) for s in repo.list_snapshots()],
        "workdir": repo.workdir_changes(),
    }


def build_snapshot_detail(repo: Repo, ref: str) -> dict:
    row = repo.resolve_snapshot_row(ref)
    files_map = repo.snapshot_map(row["id"])
    prev = repo.previous_snapshot(row)
    prev_map = repo.snapshot_map(prev["id"]) if prev is not None else {}
    files = []
    for path, info in files_map.items():
        if prev is None:
            status = "unchanged"
        elif path not in prev_map:
            status = "added"
        elif prev_map[path]["hash"] != info["hash"]:
            status = "modified"
        else:
            status = "unchanged"
        files.append(
            {
                "path": path,
                "size": info["size"],
                "hash": info["hash"],
                "mtime_ns": info["mtime_ns"],
                "status": status,
            }
        )
    deleted = [
        {"path": p, "size": prev_map[p]["size"]}
        for p in sorted(prev_map)
        if p not in files_map
    ]
    return {
        "snapshot": _snapshot_json(row),
        "files": files,
        "deleted": deleted,
        "prev": prev["id"] if prev is not None else None,
    }


def build_file(repo: Repo, ref: str, path: str):
    """Returns (json_dict, None) for previews or (None, (bytes, filename)) for raw downloads."""
    row = repo.resolve_snapshot_row(ref)
    files_map = repo.snapshot_map(row["id"])
    rel = normalize_rel_path(path)
    if rel not in files_map:
        raise NotFound(f"'{rel}' is not in snapshot {row['id']}")
    data = repo.read_object(files_map[rel]["hash"])
    return rel, files_map[rel], data


def build_diff(repo: Repo, from_ref: str, to_ref: str, path=None) -> dict:
    res = repo.diff_refs(from_ref, to_ref)
    out = {"from": res["from"], "to": res["to"], "files": res["files"]}
    if path:
        out["detail"] = repo.diff_file(res["from"], res["to"], path)
    return out


def make_handler(repo: Repo):
    ui_bytes = UI_FILE.read_bytes()

    class Handler(BaseHTTPRequestHandler):
        server_version = f"Foldertime/{__version__}"
        protocol_version = "HTTP/1.1"

        # -- plumbing ------------------------------------------------------

        def log_message(self, fmt, *args):  # keep the terminal quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if extra:
                for k, v in extra.items():
                    self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _error(self, message: str, code: int):
            self._json({"error": message}, code)

        def _post_is_allowed(self) -> bool:
            if self.headers.get("X-Foldertime") != "1":
                return False
            origin = self.headers.get("Origin")
            if origin:
                host = self.headers.get("Host", "")
                if origin not in (f"http://{host}", f"https://{host}"):
                    return False
            return True

        # -- GET -----------------------------------------------------------

        def do_GET(self):
            try:
                self._handle_get()
            except NotFound as exc:
                self._error(str(exc), 404)
            except (FoldertimeError, ValueError) as exc:
                self._error(str(exc), 400)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:  # pragma: no cover - defensive
                self._error(f"Internal error: {exc}", 500)

        def do_HEAD(self):
            try:
                self._handle_get()
            except FoldertimeError as exc:
                self._error(str(exc), 404)

        def _handle_get(self):
            url = urlparse(self.path)
            qs = parse_qs(url.query)
            path = url.path

            if path in ("/", "/index.html"):
                return self._send(200, ui_bytes, "text/html; charset=utf-8")
            if path == "/favicon.ico":
                return self._send(204, b"", "image/x-icon")
            if path == "/api/overview":
                return self._json(build_overview(repo))
            if path == "/api/snapshot":
                sid = (qs.get("id") or [""])[0]
                return self._json(build_snapshot_detail(repo, sid))
            if path.startswith("/api/snapshot/"):
                sid = unquote(path[len("/api/snapshot/"):])
                return self._json(build_snapshot_detail(repo, sid))
            if path == "/api/file":
                sid = (qs.get("id") or [""])[0]
                rel = (qs.get("path") or [""])[0]
                raw = (qs.get("raw") or ["0"])[0] in ("1", "true")
                rel_n, info, data = build_file(repo, sid, rel)
                if raw:
                    ctype = guess_mime(rel_n)
                    ascii_name = "".join(ch if ch.isprintable() and ch not in '"\\;' and ord(ch) < 128 else "_" for ch in Path(rel_n).name)
                    cd = f"attachment; filename=\"{ascii_name or 'file'}\"; filename*=UTF-8''{quote(Path(rel_n).name)}"
                    return self._send(200, data, ctype, {"Content-Disposition": cd})
                if len(data) > PREVIEW_LIMIT:
                    return self._json({"path": rel_n, "size": info["size"], "binary": False, "too_large": True, "text": None})
                if not is_probably_text(data):
                    return self._json({"path": rel_n, "size": info["size"], "binary": True, "too_large": False, "text": None})
                text = data.decode("utf-8")
                return self._json(
                    {
                        "path": rel_n,
                        "size": info["size"],
                        "binary": False,
                        "too_large": False,
                        "text": text,
                        "lines": text.count("\n") + (0 if text.endswith("\n") or text == "" else 1),
                    }
                )
            if path == "/api/diff":
                from_ref = (qs.get("from") or [WORKDIR])[0]
                to_ref = (qs.get("to") or [WORKDIR])[0]
                rel = (qs.get("path") or [None])[0]
                return self._json(build_diff(repo, from_ref, to_ref, rel))
            if path == "/api/timeline":
                rel = (qs.get("path") or [""])[0]
                rel_n = normalize_rel_path(rel)
                return self._json({"path": rel_n, "versions": repo.file_timeline(rel_n)})
            raise NotFound("Not found")

        # -- POST ----------------------------------------------------------

        def do_POST(self):
            try:
                self._handle_post()
            except NotFound as exc:
                self._error(str(exc), 404)
            except (FoldertimeError, ValueError, KeyError) as exc:
                self._error(str(exc), 400)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:  # pragma: no cover - defensive
                self._error(f"Internal error: {exc}", 500)

        def _handle_post(self):
            if not self._post_is_allowed():
                return self._error("Forbidden: missing X-Foldertime header", 403)
            path = urlparse(self.path).path
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length > 1024 * 1024:
                return self._error("Request body too large", 413)
            raw = self.rfile.read(length) if length else b""
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except (ValueError, UnicodeDecodeError):
                return self._error("Invalid JSON body", 400)
            if not isinstance(body, dict):
                return self._error("JSON body must be an object", 400)

            if path == "/api/snapshot":
                message = str(body.get("message") or "manual snapshot")[:200]
                res = repo.snapshot(message=message, kind="manual", allow_empty=bool(body.get("allow_empty")))
                return self._json({"ok": True, "result": res})
            if path == "/api/restore":
                snapshot = body.get("snapshot")
                if not snapshot:
                    raise BadRequest("'snapshot' is required")
                res = repo.restore(str(snapshot), path=body.get("path"), dry_run=bool(body.get("dry_run")))
                return self._json({"ok": True, "result": res})
            raise NotFound("Not found")

    return Handler


class FoldertimeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second socket bind a port that is already
    # being listened on.  Disable it there so a busy port fails loudly instead
    # of silently sharing the port.
    allow_reuse_address = os.name != "nt"


def _make_server(repo: Repo, port: int) -> FoldertimeHTTPServer:
    server = FoldertimeHTTPServer(("127.0.0.1", port), make_handler(repo))
    server.daemon_threads = True
    return server


def create_server(repo: Repo, port=None):
    """Create a local server. If ``port`` is None, pick the first free port from 8765."""
    if port is not None:
        port = int(port)
        if not (0 <= port < 65536):
            raise FoldertimeError(f"Invalid port: {port}")
        try:
            return _make_server(repo, port)
        except OSError:
            raise FoldertimeError(f"Port {port} is already in use. Try another one, e.g. --port {port + 1}")
    last_exc = None
    for candidate in range(8765, 8786):
        try:
            return _make_server(repo, candidate)
        except OSError as exc:
            last_exc = exc
    raise FoldertimeError(f"Could not find a free port (8765–8785): {last_exc}")


def serve(repo: Repo, port=None, open_browser: bool = True) -> None:
    server = create_server(repo, port)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    print(f"Foldertime UI running at {url}")
    print(f"Folder: {repo.root}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        try:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
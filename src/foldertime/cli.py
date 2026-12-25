"""Command line interface for Foldertime."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime

from . import __version__
from .core import (
    REPO_DIRNAME,
    WORKDIR,
    FoldertimeError,
    NotARepository,
    Repo,
    count_statuses,
    normalize_rel_path,
)
from .util import fmt_local, fmt_local_seconds, human_age, human_size, plural


class Style:
    def __init__(self, enabled: bool):
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.enabled else text

    def bold(self, text):
        return self._wrap("1", text)

    def dim(self, text):
        return self._wrap("2", text)

    def green(self, text):
        return self._wrap("32", text)

    def red(self, text):
        return self._wrap("31", text)

    def yellow(self, text):
        return self._wrap("33", text)

    def cyan(self, text):
        return self._wrap("36", text)

    def magenta(self, text):
        return self._wrap("35", text)


STYLE = Style(False)


def _p(*args, **kwargs):
    print(*args, **kwargs)


def _open_repo(args) -> Repo:
    return Repo.find(getattr(args, "dir", "."))


def _status_label(status: str) -> str:
    if status == "added":
        return STYLE.green("added")
    if status == "modified":
        return STYLE.yellow("modified")
    if status == "deleted":
        return STYLE.red("deleted")
    return STYLE.dim(status)


def _change_summary(res: dict) -> str:
    parts = []
    if res.get("added"):
        parts.append(STYLE.green(f"+{res['added']}"))
    if res.get("modified"):
        parts.append(STYLE.yellow(f"~{res['modified']}"))
    if res.get("deleted"):
        parts.append(STYLE.red(f"-{res['deleted']}"))
    return " ".join(parts) if parts else STYLE.dim("no changes")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_init(args) -> int:
    repo = Repo.init(args.path, max_file_size_mb=args.max_file_size)
    _p(STYLE.green("Initialized Foldertime folder:"), repo.root)
    _p(f"  repository  {repo.meta}")
    if (repo.root / ".git").exists():
        _p()
        _p(STYLE.yellow("Note:"), "this folder is a Git repository. Add `.foldertime/` to .gitignore")
        _p("      so snapshots are not committed to Git.")
    _p()
    _p("Next steps:")
    _p(f"  foldertime snap -C {json.dumps(str(repo.root))} -m \"first snapshot\"")
    _p(f"  foldertime ui   -C {json.dumps(str(repo.root))}")
    return 0


def _print_snapshot_result(res: dict, quiet_unchanged: bool = False) -> None:
    if not res.get("changed"):
        if not quiet_unchanged:
            _p(f"{STYLE.dim('No changes')} since snapshot {STYLE.cyan(res['snapshot_id'])}. Nothing to save.")
            if res.get("skipped_large"):
                _p(STYLE.yellow(f"Skipped {plural(res['skipped_large'], 'file')} larger than the size limit."))
        return
    _p(f"{STYLE.green('Snapshot saved')}  {STYLE.cyan(STYLE.bold(res['snapshot_id']))}")
    _p(f"  message  {res['message']}")
    _p(
        "  changes  "
        + _change_summary(res)
        + f"  ({human_size(res['bytes_added'])} new, {res['duration_ms']} ms)"
    )
    _p(
        f"  folder   {plural(res['file_count'], 'file')} tracked, "
        f"{human_size(res['total_size'])} total"
    )
    if res.get("skipped_large"):
        _p(STYLE.yellow(f"  skipped  {plural(res['skipped_large'], 'file')} larger than the size limit"))


def cmd_snap(args) -> int:
    repo = _open_repo(args)
    res = repo.snapshot(message=args.message or "", kind="manual", allow_empty=args.allow_empty, force_hash=args.rehash)
    _print_snapshot_result(res)
    return 0


def cmd_log(args) -> int:
    repo = _open_repo(args)
    snaps = repo.list_snapshots(limit=args.limit if args.limit and args.limit > 0 else None)
    total = repo.info()["snapshots"]
    if args.json:
        _p(json.dumps(snaps, ensure_ascii=False, indent=2))
        return 0
    if not snaps:
        _p("No snapshots yet. Run `foldertime snap` to save the first one.")
        return 0
    _p(STYLE.dim(f"Snapshots in {repo.root}  ({total} total, newest first)"))
    _p()
    for s in snaps:
        when = fmt_local(s["created_at"], "%Y-%m-%d %H:%M")
        stats = f"+{s['added']} ~{s['modified']} -{s['deleted']}"
        kind_label = f"[{s['kind']}]"
        message = s["message"].replace("\n", " ")
        _p(
            f"{STYLE.cyan(s['id'])}  {STYLE.dim(when)}  {stats:<12}  "
            f"{STYLE.dim(f'{kind_label:<11}')} {message}"
        )
    if args.limit and total > len(snaps):
        _p()
        _p(STYLE.dim(f"Showing {len(snaps)} of {total}. Use -n 0 to show all."))
    return 0


def cmd_status(args) -> int:
    repo = _open_repo(args)
    info = repo.info()
    wd = repo.workdir_changes()
    if args.json:
        _p(json.dumps({"latest": wd["latest"], "counts": wd["counts"], "changes": wd["changes"]}, ensure_ascii=False, indent=2))
        return 0
    _p(f"{STYLE.bold('Folder')}         {repo.root}")
    if wd["latest"] is None:
        _p(f"{STYLE.bold('Last snapshot')} {STYLE.yellow('none yet')}")
        _p()
        _p("Run `foldertime snap` to save the first snapshot.")
        return 0
    last = info["last_snapshot"]
    _p(
        f"{STYLE.bold('Last snapshot')} {STYLE.cyan(last['id'])}  "
        f"{STYLE.dim(fmt_local(last['created_at']) + ' (' + human_age(last['created_at']) + ')')}"
    )
    quoted_message = '"' + last["message"] + '"'
    _p(f"               {STYLE.dim(quoted_message)}")
    _p(f"{STYLE.bold('Tracked')}       {plural(wd_counts_files(last), 'file')}, {human_size(last['total_size'])}")
    changes = wd["changes"]
    if not changes:
        _p()
        _p(STYLE.green("Working folder matches the last snapshot. Nothing to save."))
        return 0
    _p()
    _p(f"{STYLE.bold('Changes since last snapshot')}  ({len(changes)})")
    for c in changes:
        _p("  " + _status_label(c["status"]) + " " * max(1, 11 - len(c["status"])) + c["path"])
    _p()
    _p("Run `foldertime snap` to save a snapshot, or `foldertime diff` to see the details.")
    return 0


def wd_counts_files(last_row: dict) -> int:
    return int(last_row.get("file_count") or 0)


def _colorize_diff_line(line: str, enabled: bool) -> str:
    if not enabled:
        return line
    if line.startswith(("+++", "---")):
        return STYLE.bold(line)
    if line.startswith("@@"):
        return STYLE.cyan(line)
    if line.startswith("+"):
        return STYLE.green(line)
    if line.startswith("-"):
        return STYLE.red(line)
    return line


def _ref_label(ref: str) -> str:
    return "working folder" if ref == WORKDIR else ref


def cmd_diff(args) -> int:
    repo = _open_repo(args)
    to_ref = args.to_ref or WORKDIR
    if args.from_ref:
        from_ref = args.from_ref
    elif to_ref == WORKDIR:
        from_ref = "latest"
    else:
        row = repo.resolve_snapshot_row(to_ref)
        prev = repo.previous_snapshot(row)
        if prev is None:
            raise FoldertimeError(f"Snapshot {row['id']} is the first snapshot — nothing earlier to compare with.")
        from_ref = prev["id"]
    res = repo.diff_refs(from_ref, to_ref)
    files = res["files"]
    if args.file:
        wanted = normalize_rel_path(args.file)
        files = [c for c in files if c["path"] == wanted]
    if not files:
        scope = f" in {args.file}" if args.file else ""
        _p(f"No differences{scope} between {_ref_label(res['from'])} and {_ref_label(res['to'])}.")
        return 0
    if args.name_only:
        for c in files:
            letter = {"added": "A", "modified": "M", "deleted": "D"}[c["status"]]
            _p(f"{letter}  {c['path']}")
        return 0
    _p(STYLE.dim(f"Diff: {_ref_label(res['from'])} -> {_ref_label(res['to'])}"))
    for c in files:
        detail = repo.diff_file(res["from"], res["to"], c["path"])
        counts = ""
        if detail["status"] == "modified" or detail["status"] == "added" or detail["status"] == "deleted":
            if not detail["binary"] and not detail["too_large"] and detail["status"] != "unchanged":
                counts = STYLE.dim(f"  (+{detail['additions']} -{detail['deletions']})")
        _p()
        _p(f"{_status_label(c['status'])}  {STYLE.bold(c['path'])}{counts}")
        if detail["binary"]:
            _p(STYLE.dim("  binary file differs"))
        elif detail["too_large"]:
            _p(STYLE.dim(f"  file is too large to diff ({human_size(detail['new_size'] or detail['old_size'])})"))
        elif detail["diff"]:
            colored = args.no_color or not STYLE.enabled
            for line in detail["diff"].split("\n"):
                _p(_colorize_diff_line(line, not colored))
    return 0


def cmd_restore(args) -> int:
    repo = _open_repo(args)
    target = repo.resolve_snapshot_row(args.snapshot)
    res = repo.restore(target["id"], path=args.file, dry_run=args.dry_run)
    if not res["changed"]:
        _p(f"Already identical to snapshot {STYLE.cyan(target['id'])}. Nothing to restore.")
        return 0
    if args.dry_run:
        if res.get("path"):
            _p(f"Dry run: would restore {STYLE.bold(res['path'])} from snapshot {STYLE.cyan(target['id'])}. Nothing changed.")
        else:
            _p(
                f"Dry run: would restore {plural(res['restored'], 'file')} and remove "
                f"{plural(res['deleted'], 'file')} to match snapshot {STYLE.cyan(target['id'])}. Nothing changed."
            )
            for f in res.get("files", []):
                _p(f"  {'restore' if f['action'] == 'restore' else 'delete '}  {f['path']}")
        return 0
    if res.get("path"):
        _p(f"Restored {STYLE.bold(res['path'])} from snapshot {STYLE.cyan(target['id'])}.")
    else:
        _p(
            f"Restored folder to snapshot {STYLE.cyan(target['id'])}: "
            f"{plural(res['restored'], 'file')} restored, {plural(res['deleted'], 'file')} removed."
        )
    if res.get("pre_snapshot"):
        _p(
            STYLE.dim(
                f"Safety snapshot of the previous state: {res['pre_snapshot']}  "
                f"(restore it to undo this operation)"
            )
        )
    else:
        latest = repo.latest_snapshot()
        if latest is not None:
            _p(STYLE.dim(f"The previous state was already saved as snapshot {latest['id']} (restore it to undo)."))
    return 0


def _watch_state(repo: Repo) -> dict:
    return {
        rel: (int(st.st_size), int(st.st_mtime_ns))
        for rel, _full, st in repo.iter_workspace()
    }


def _print_auto(res: dict) -> None:
    now = datetime.now().strftime("%H:%M:%S")
    _p(
        f"[{now}] snapshot {STYLE.cyan(res['snapshot_id'])} saved  "
        f"{_change_summary(res)}  ({human_size(res['bytes_added'])})"
    )


def _snapshot_or_explain(repo: Repo) -> dict:
    res = repo.snapshot(kind="auto")
    if res["changed"]:
        _print_auto(res)
    return res


def cmd_watch(args) -> int:
    repo = _open_repo(args)
    cfg = repo.load_config()["watch"]
    interval = float(args.interval if args.interval is not None else cfg.get("interval", 15))
    quiet = float(args.quiet if args.quiet is not None else cfg.get("quiet_seconds", 3))
    min_gap = float(args.min_gap if args.min_gap is not None else cfg.get("min_gap_seconds", 60))
    interval = max(0.1, interval)
    quiet = max(0.0, quiet)
    min_gap = max(0.0, min_gap)
    if args.once:
        res = repo.snapshot(kind="auto")
        if res["changed"]:
            _print_auto(res)
        else:
            _p("No changes since the last snapshot.")
        return 0
    _p(f"Watching {repo.root}")
    _p(STYLE.dim(f"  check every {interval:g}s · quiet period {quiet:g}s · minimum gap {min_gap:g}s"))
    _p("Snapshots are saved automatically when files change. Press Ctrl+C to stop.")
    baseline = _watch_state(repo)
    res = repo.snapshot(kind="auto")
    if res["changed"]:
        _print_auto(res)
        baseline = _watch_state(repo)
    last_snap_row = repo.latest_snapshot()
    last_snap = float(last_snap_row["created_at"]) if last_snap_row else 0.0
    try:
        while True:
            time.sleep(interval)
            cur = _watch_state(repo)
            if cur == baseline:
                continue
            if quiet > 0:
                time.sleep(quiet)
                cur = _watch_state(repo)
                if cur == baseline:
                    continue
            wait = min_gap - (time.time() - last_snap)
            if wait > 0:
                time.sleep(wait)
                cur = _watch_state(repo)
            res = repo.snapshot(kind="auto")
            baseline = cur
            if res["changed"]:
                _print_auto(res)
                last_snap = time.time()
    except KeyboardInterrupt:
        _p("\nStopped watching.")
    return 0


def cmd_ui(args) -> int:
    from .web import serve

    repo = _open_repo(args)
    serve(repo, port=args.port, open_browser=not args.no_open)
    return 0


def cmd_gc(args) -> int:
    repo = _open_repo(args)
    res = repo.gc(keep_last=args.keep_last, keep_days=args.keep_days, dry_run=args.dry_run)
    if args.dry_run:
        _p(
            f"Dry run: would remove {plural(res['snapshots_removed'], 'old snapshot')} and "
            f"{plural(res['objects_removed'], 'unused object')}, freeing about {human_size(res['freed_bytes'])} "
            f"(keeping {res['kept']})."
        )
        return 0
    _p(
        f"Removed {plural(res['snapshots_removed'], 'old snapshot')} and "
        f"{plural(res['objects_removed'], 'unused object')}, freed {human_size(res['freed_bytes'])}."
    )
    _p(STYLE.dim(f"Kept {res['kept']} snapshot(s) using: last {args.keep_last} + one per day for {args.keep_days:g} days."))
    return 0


def cmd_info(args) -> int:
    repo = _open_repo(args)
    info = repo.info()
    if args.json:
        _p(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    _p(f"{STYLE.bold('Folder')}       {info['root']}")
    _p(f"{STYLE.bold('Repository')}   {info['repo_dir']}  ({human_size(info['disk_bytes'])} on disk)")
    if info["last_snapshot"] is None:
        _p(f"{STYLE.bold('Snapshots')}    0 — run `foldertime snap` to create the first one")
        return 0
    last = info["last_snapshot"]
    _p(
        f"{STYLE.bold('Snapshots')}    {info['snapshots']}  "
        f"{STYLE.dim('(first ' + fmt_local(info['first_snapshot_at']) + ', last ' + human_age(last['created_at']) + ')')}"
    )
    _p(
        f"{STYLE.bold('Tracked')}      {plural(info['tracked_files'], 'file')}, {human_size(info['logical_bytes'])} logical, "
        f"{human_size(info['unique_bytes'])} of unique content"
    )
    _p(f"{STYLE.bold('Objects')}      {info['objects']} stored (deduplicated & compressed)")
    dedup = info["logical_bytes"] - info["unique_bytes"]
    if dedup > 0:
        _p(STYLE.dim(f"             {human_size(dedup)} avoided by deduplication across files"))
    return 0


def cmd_demo(args) -> int:
    from .demo import build_demo

    path = build_demo(args.path)
    _p(f"{STYLE.green('Demo folder ready:')} {path}")
    _p(STYLE.dim("  5 snapshots and a few unsaved changes."))
    _p()
    _p("Try it:")
    _p(f"  foldertime ui      -C {json.dumps(str(path))}   # visual timeline in your browser")
    _p(f"  foldertime diff    -C {json.dumps(str(path))}   # unsaved changes vs the last snapshot")
    _p(f"  foldertime log     -C {json.dumps(str(path))}")
    _p(f"  foldertime restore -C {json.dumps(str(path))} latest --dry-run")
    return 0


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def _add_dir(p):
    p.add_argument("-C", "--dir", default=".", metavar="DIR", help="tracked folder (default: current folder)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="foldertime",
        description="A free, local Time Machine for any folder. Snapshot, browse, diff and restore file history.",
        epilog="Run `foldertime <command> --help` for details. Example: foldertime snap -m \"before refactor\"",
    )
    parser.add_argument("--version", action="version", version=f"foldertime {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")
    sub.required = True

    p = sub.add_parser("init", help="start tracking a folder")
    p.add_argument("path", nargs="?", default=".", help="folder to track (default: current folder)")
    p.add_argument("--max-file-size", type=float, default=None, metavar="MB", help="skip files larger than this (default: 50 MB)")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("snap", help="save a snapshot of the folder")
    _add_dir(p)
    p.add_argument("-m", "--message", default="", help="short description of what changed")
    p.add_argument("--allow-empty", action="store_true", help="create a snapshot even when nothing changed")
    p.add_argument("--rehash", action="store_true", help="re-read every file instead of trusting size + mtime")
    p.set_defaults(func=cmd_snap)

    p = sub.add_parser("log", help="list snapshots, newest first")
    _add_dir(p)
    p.add_argument("-n", "--limit", type=int, default=20, metavar="N", help="number of snapshots to show; 0 = all (default: 20)")
    p.add_argument("--json", action="store_true", help="machine-readable JSON output")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("status", help="show what changed in the working folder since the last snapshot")
    _add_dir(p)
    p.add_argument("--json", action="store_true", help="machine-readable JSON output")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("diff", help="show differences between snapshots / the working folder")
    _add_dir(p)
    p.add_argument("--from", dest="from_ref", default=None, metavar="SNAP", help="source snapshot (default: latest snapshot, or the snapshot before --to)")
    p.add_argument("--to", dest="to_ref", default=None, metavar="SNAP", help="target snapshot, or 'workdir' (default: working folder)")
    p.add_argument("--file", default=None, metavar="PATH", help="only this file")
    p.add_argument("--name-only", action="store_true", help="list changed files only")
    p.add_argument("--no-color", action="store_true", help="disable colored output")
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("restore", help="restore a file or the whole folder to a snapshot")
    _add_dir(p)
    p.add_argument("snapshot", help="snapshot id (or a unique prefix, or 'latest')")
    p.add_argument("--file", default=None, metavar="PATH", help="restore only this file")
    p.add_argument("--dry-run", action="store_true", help="show what would happen, change nothing")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("watch", help="watch the folder and snapshot automatically when files change")
    _add_dir(p)
    p.add_argument("--interval", type=float, default=None, metavar="SECONDS", help="how often to check for changes (default: 15)")
    p.add_argument("--quiet", type=float, default=None, metavar="SECONDS", help="wait until changes settle (default: 3)")
    p.add_argument("--min-gap", type=float, default=None, metavar="SECONDS", help="minimum time between automatic snapshots (default: 60)")
    p.add_argument("--once", action="store_true", help="check once and exit (for cron / Task Scheduler)")
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("ui", help="open the local timeline UI in your browser")
    _add_dir(p)
    p.add_argument("--port", type=int, default=None, help="port to listen on (default: first free port from 8765)")
    p.add_argument("--no-open", action="store_true", help="do not open a browser automatically")
    p.set_defaults(func=cmd_ui)

    p = sub.add_parser("gc", help="delete old snapshots and unused data")
    _add_dir(p)
    p.add_argument("--keep-last", type=int, default=50, metavar="N", help="always keep the N newest snapshots (default: 50)")
    p.add_argument("--keep-days", type=float, default=30, metavar="DAYS", help="keep one snapshot per day for the last DAYS days (default: 30)")
    p.add_argument("--dry-run", action="store_true", help="show what would be freed, change nothing")
    p.set_defaults(func=cmd_gc)

    p = sub.add_parser("info", help="show repository statistics")
    _add_dir(p)
    p.add_argument("--json", action="store_true", help="machine-readable JSON output")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("demo", help="create a sample folder with history to explore")
    p.add_argument("path", nargs="?", default="foldertime-demo", help="where to create the demo (default: ./foldertime-demo)")
    p.set_defaults(func=cmd_demo)

    return parser


def main(argv=None) -> int:
    global STYLE
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    STYLE = Style(bool(sys.stdout.isatty()) and not os.environ.get("NO_COLOR"))
    globals()["STYLE"] = STYLE
    try:
        return int(args.func(args) or 0)
    except NotARepository as exc:
        _p(STYLE.red("Error:") + f" {exc}")
        return 1
    except FoldertimeError as exc:
        _p(STYLE.red("Error:") + f" {exc}")
        return 1
    except ValueError as exc:
        _p(STYLE.red("Error:") + f" {exc}")
        return 1
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        _p("\nInterrupted.")
        return 130
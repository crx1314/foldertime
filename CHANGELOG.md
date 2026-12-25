# Changelog

All notable changes to Foldertime are documented in this file.
The format is loosely based on [Keep a Changelog](https://keepachangelog.com/), and the project follows
[Semantic Versioning](https://semver.org/).

## [0.1.0] — 2026-12-25

The first public release. Foldertime is a free, local "Time Machine" for any folder.

### Added

- **Snapshots** — `foldertime snap` saves the state of a folder (or just the files that changed since the
  last snapshot).
- **Content-addressed storage** — files are stored once by SHA-256, compressed with zlib, and deduplicated
  across files and snapshots inside `.foldertime/`. Only a small SQLite index is kept on the side.
- **History CLI** — `log`, `status`, `diff` (between any two snapshots or against the working folder,
  with `--file`, `--name-only`, `--no-color` and `--json` where it makes sense) and `info`.
- **Restore** — restore a single file or the whole folder to any snapshot (`latest`, full id or unique
  prefix). Supports `--dry-run`. Before changing anything, Foldertime saves a `pre-restore` safety
  snapshot when the folder differs from the latest snapshot, so every restore can itself be undone.
- **Local web UI** — `foldertime ui` serves a single-file, offline, zero-dependency timeline UI on
  `127.0.0.1`: snapshot history, file preview (text with line numbers, images, binary placeholder),
  diff vs. the previous snapshot, compare any two points in time (including the live working folder),
  one-click restore, download, and snapshot-now.
- **Automatic snapshots** — `foldertime watch` polls a folder and snapshots after changes settle
  (`--interval`, `--quiet`, `--min-gap`, `--once` for cron / Task Scheduler).
- **Ignore rules** — sensible defaults (`.git`, `node_modules`, `__pycache__`, …) plus an optional
  `.foldertimeignore` file supporting `!` negation and `dir/` patterns.
- **Cleanup** — `foldertime gc` keeps the newest N snapshots plus one per day for D days and removes
  unused objects; `--dry-run` shows what would be freed.
- **Demo** — `foldertime demo` builds a sample project with realistic history to explore the CLI and UI.
- **Safety** — the web server binds to loopback only, has no external assets, rejects unsafe paths, and
  requires the `X-Foldertime: 1` header plus same-origin for state-changing requests.
- **Zero dependencies** — Python 3.9+ standard library only, on Linux, macOS and Windows.
- **Tests and CI** — 83 `unittest` tests (core engine, CLI, HTTP API) and a GitHub Actions workflow
  running on Linux, macOS and Windows.
# Foldertime

**English** · [简体中文](./README.zh-CN.md)

**A free, local Time Machine for any folder.**

Snapshot any folder in one command, browse its history in your browser, see exactly what changed, and
restore a file — or the whole folder — with one click. No Git, no cloud, no account, no subscription,
no dependencies.

> **中文简介** —— Foldertime 是任意文件夹的免费本地「时间机器」：`foldertime snap` 一条命令拍快照，`foldertime ui` 在浏览器里看时间线、对比任意两个版本、一键还原某个文件或整个文件夹。数据只存在文件夹旁的 `.foldertime/` 里，纯 Python 标准库、零第三方依赖、不联网、不要账号、不要订阅，MIT 开源。完整中文说明见 [README.zh-CN.md](./README.zh-CN.md)。

[![License: MIT](https://img.shields.io/badge/license-MIT-dd5a2e)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-1c1b18)
![Dependencies: 0](https://img.shields.io/badge/dependencies-0-2f7d4f)
![Platforms: Linux · macOS · Windows](https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-54514b)

![Foldertime — snapshot timeline and file list](docs/images/timeline.png)

```bash
foldertime init          # start tracking a folder
foldertime snap -m "before refactor"
foldertime ui            # open the local timeline in your browser
```

---

## Why another backup tool?

You edited a file last week, and today you want the version from before the bad edit. Or you deleted a
draft you now need. Without version history, it is gone.

The existing options all ask for something:

- **macOS Time Machine** protects the whole Mac onto an external drive — great for disasters, awkward
  when you only want yesterday's version of one folder, and not available anywhere else.
- **Windows File History** covers whole user folders, needs an extra drive, and is rarely what people
  reach for when a single file goes wrong.
- **Dropbox / OneDrive version history** is convenient — inside the paid cloud folder, on their
  servers, for as long as your plan says so.
- **Git** is excellent if you already use it, but `init`, staging, commits, `.gitignore` files and
  merge conflicts are a lot of ceremony for a notes folder, a design export or a data dump — and
  binary files make it unhappy.
- **restic / borg / Timeshift / rsync-time-backup** are serious backup engines, aimed at whole-system
  or whole-disk backups into a repository you configure first. They do not give you a picture of one
  folder's history that you can click through.

Foldertime takes the opposite approach: **one folder, zero setup, a visual timeline in your browser**.

- Pick *any* folder — a writing project, an Obsidian vault, a research folder, a client deliverable, a
  Lightroom export, a config directory, your thesis, a quick script folder.
- `foldertime snap` is one command, or let `foldertime watch` do it automatically.
- `foldertime ui` opens a local, offline page where every snapshot is on a timeline: preview files,
  read the diff of any version, compare any two moments, restore with one click.
- Everything lives in a hidden `.foldertime/` folder next to your files. It never leaves your machine.
- **Zero third-party dependencies.** Python 3.9+ standard library only. Linux, macOS, Windows.

---

## Who is it for

- **Writers, students and researchers** — theses, drafts, reading notes, research folders: roll back to
  yesterday's version instead of juggling `final_v3_really_final.docx`.
- **Designers, editors and photographers** — PSDs, project files and Lightroom exports change every day;
  Foldertime stores each version once by content hash and only adds what actually changed.
- **Anyone who lives in Office documents** — decks, spreadsheets, contracts and proposals get a per-folder
  safety net, so "can we go back to the previous version?" is one click instead of a redo.
- **Developers and sysadmins** — `foldertime snap` before a refactor or a config change, restore in one
  click if it goes wrong; a much lighter fit than Git for binaries and big folders.
- **Privacy-minded people and air-gapped / intranet machines** — everything stays in the local
  `.foldertime/` folder: no network, no account, no third-party dependencies.
- **People who don't want a CLI** — `foldertime ui` opens a browser timeline: browse snapshots, read
  diffs, restore with a click.

**Not for**: whole-disk disaster recovery (use Time Machine, restic or borg), cross-device sync, or
multi-user collaboration — Foldertime only cares about the history of *one folder*.

---

## Quick start

Foldertime is not on PyPI yet (v0.1.0); install it from a checkout:

```bash
git clone <this-repo-url> foldertime
cd foldertime
pipx install .            # or: pip install .
```

Then, in any folder you care about:

```bash
cd ~/my-important-folder
foldertime init
foldertime snap -m "first snapshot"
# edit some files...
foldertime snap -m "rewrite the intro"
foldertime ui             # opens http://127.0.0.1:8765/
```

Want to look around first? Build the sample folder used in the screenshots:

```bash
foldertime demo ~/product-launch
foldertime ui -C ~/product-launch
```

Or, without installing anything, straight from the checkout:

```bash
python -m foldertime demo /tmp/demo && python -m foldertime ui -C /tmp/demo
# (run it with PYTHONPATH=src from the repository root)
```

---

## A five-minute tour (CLI)

```console
$ foldertime log -C ~/product-launch
Snapshots in /home/me/product-launch  (5 total, newest first)

20261225-231048-a156  2026-12-25 23:10  +2 ~2 -0      [manual]    Add landing page draft and update waitlist
20261225-185048-736d  2026-12-25 18:50  +0 ~1 -0      [manual]    Fix typos in proposal
20261223-222048-0090  2026-12-23 22:20  +1 ~2 -1      [manual]    Update budget after vendor quotes
20261223-015048-6814  2026-12-23 01:50  +1 ~1 -0      [manual]    Draft launch plan and checklist
20261222-005048-0ca7  2026-12-22 00:50  +7 ~0 -0      [initial]   Initial import

$ foldertime status -C ~/product-launch
Folder         /home/me/product-launch
Last snapshot 20261225-231048-a156  2026-12-25 23:10 (40 min ago)
               "Add landing page draft and update waitlist"
Tracked       10 files, 4.28 KB

Changes since last snapshot  (3)
  modified   budget.csv
  added      notes/todo.md
  deleted    src/app.py

$ foldertime diff -C ~/product-launch --name-only
M  budget.csv
A  notes/todo.md
D  src/app.py

$ foldertime diff -C ~/product-launch --file budget.csv
Diff: 20261225-231048-a156 -> working folder

modified  budget.csv  (+1 -0)
--- a/budget.csv
+++ b/budget.csv
@@ -5,3 +5,4 @@
 Photography,Ana,1200,950,Studio day March 2
 Packaging,Ana,2400,0,Recycled cardboard
 Certification consulting,Jon,2400,0,EU and UK
+Launch event,Jon,2500,0,Not approved yet
```

Restoring is just as direct:

```bash
foldertime restore latest --file budget.csv            # undo a single file
foldertime restore 20261223-222048-0090                # put the whole folder back to that moment
foldertime restore 20261223-222048-0090 --dry-run      # see what would change first
```

Snapshots can be referenced by full id, by any unique prefix, or as `latest`. Before touching your
files, Foldertime saves a `pre-restore` snapshot of the folder's current state (when it differs from
the latest snapshot), so **every restore can itself be undone** by restoring that snapshot.

---

## The timeline UI

`foldertime ui` starts a tiny local web server (bound to `127.0.0.1` only) and opens a single-page app
that is embedded in the package — no CDN, no fonts, no network requests, works offline.

**Every snapshot, on one timeline.** The sidebar groups snapshots by day; the main area shows the
selected snapshot's files with `A` / `M` / `D` badges against the previous snapshot, plus the files
removed in that snapshot. `Restore this folder` puts everything back to that moment.

**Preview and per-file history.** Click any file to slide open a drawer with a text preview (line
numbers, images, or a "binary file" notice) and a **Changes vs previous** tab with a colored diff.
From there you can download the version or restore just that file.

![File drawer showing a colored diff for budget.csv](docs/images/file-changes.png)

**Compare any two moments.** Pick any two snapshots — or a snapshot and the live *Working folder* —
swap the sides, and inspect the list of changed files. Click a file in the list to see its diff.

![Compare two snapshots](docs/images/compare.png)

**Unsaved changes at a glance.** The `Unsaved changes` tab shows exactly what the working folder
changed since the last snapshot, with a `Snap these changes` button when you like what you see.

![Unsaved changes tab](docs/images/changes.png)

A few more UI details that make it pleasant to live in:

- Everything is keyboard-friendly: `Esc` closes the drawer or dialog.
- Snapshot ids copy to your clipboard with one click (handy for `foldertime restore` in a terminal).
- Restores ask for confirmation first, and warn that files added since the snapshot will be removed (ignored
  files are never touched).
- All content is HTML-escaped before rendering; the page never loads anything from the network.

---

## Commands

| Command | What it does |
| --- | --- |
| `foldertime init [path]` | Start tracking a folder (creates `.foldertime/`). `--max-file-size MB` sets the per-file limit (default 50). |
| `foldertime snap [-m MSG]` | Save a snapshot. `--allow-empty` snapshots even when nothing changed; `--rehash` re-reads every file instead of trusting size + mtime. |
| `foldertime log [-n N] [--json]` | List snapshots, newest first (`-n 0` shows all). |
| `foldertime status [--json]` | Show what changed in the working folder since the last snapshot. |
| `foldertime diff [--from A] [--to B] [--file P] [--name-only] [--no-color]` | Compare snapshots and/or the working folder. With only `--to <snapshot>`, compares it against the snapshot before it. |
| `foldertime restore <snapshot> [--file P] [--dry-run]` | Restore one file or the whole folder. `<snapshot>` may be an id, a unique prefix, or `latest`. |
| `foldertime watch [--interval S] [--quiet S] [--min-gap S] [--once]` | Snapshot automatically when files change (defaults: check every 15 s, 3 s quiet period, at least 60 s between automatic snapshots). `--once` checks a single time and exits. |
| `foldertime ui [--port N] [--no-open]` | Open the local timeline UI (default: first free port from 8765). |
| `foldertime gc [--keep-last N] [--keep-days D] [--dry-run]` | Delete old snapshots and unused objects (defaults: keep the newest 50 plus one snapshot per day for 30 days). |
| `foldertime info [--json]` | Repository statistics: snapshots, tracked files, logical vs. unique bytes. |
| `foldertime demo [path]` | Create a sample project with realistic history to explore (default `./foldertime-demo`). |

Every command except `init` and `demo` accepts `-C DIR` / `--dir DIR` to point at a tracked folder
instead of the current directory. Exit codes: `0` success, `1` error, `130` interrupted.

### Automatic snapshots

`foldertime watch` is the "set it and forget it" mode:

```bash
foldertime watch -C ~/notes
# Watching /home/me/notes
#   check every 15s · quiet period 3s · minimum gap 60s
# Snapshots are saved automatically when files change. Press Ctrl+C to stop.
# [09:41:07] snapshot 20261225-094107-3fa1 saved  ~2  (1.2 KB)
```

It saves a snapshot right away if there are unsaved changes, then polls the folder, waits for writes
to settle, and records an `auto snapshot` at most once per `--min-gap` seconds. Run it under your OS's
service manager so it survives reboots:

**Linux (systemd user unit)** — save as `~/.config/systemd/user/foldertime-watch.service`:

```ini
[Unit]
Description=Foldertime automatic snapshots

[Service]
ExecStart=%h/.local/bin/foldertime watch -C %h/notes
Restart=on-failure

[Install]
WantedBy=default.target
```

```bash
systemctl --user enable --now foldertime-watch
```

**cron (Linux / macOS)** — or `launchd` on macOS, or Task Scheduler on Windows — just call the
one-shot mode:

```cron
*/10 * * * * /home/me/.local/bin/foldertime watch -C /home/me/notes --once
```

```powershell
schtasks /Create /SC MINUTE /MO 10 /TN "Foldertime notes" /TR "foldertime watch -C C:\Users\me\notes --once"
```

---

## What gets saved (and what does not)

Inside the tracked folder, Foldertime keeps a hidden `.foldertime/` directory:

- `objects/` — file contents, addressed by their SHA-256, compressed with zlib. **Identical content is
  stored once**, across files and across snapshots: unchanged files are not copied again, renamed files
  cost nothing extra, and a typical snapshot after editing three files adds roughly those three files'
  bytes.
- `index.db` — a SQLite index of snapshots, file paths, sizes, mtimes and hashes.
- `config.json`, `lock` — settings and a lock file that prevents two writers from stepping on each
  other.

Notable rules:

- **Ignored by default:** `.git`, `node_modules`, `__pycache__`, `.venv`, `venv`, `.mypy_cache`,
  `.pytest_cache`, `.ruff_cache`, `.DS_Store`, `Thumbs.db`, `*.pyc`, and `.foldertime` itself. This is
  what makes "just snapshot this folder" practical — you do not pay for dependencies you can
  reinstall.
- **`.foldertimeignore`** — optional, one pattern per line: `*` and `?` wildcards, trailing `/` for
  directories only, a leading `!` to re-include something, and patterns containing `/` are matched
  from the folder root (just like a `.gitignore`). The ignore file itself is tracked like any other
  file.
- **Not tracked:** empty folders, symlinks and other special files, and files larger than the size
  limit (default 50 MB, set with `foldertime init --max-file-size`). A snapshot reports how many large
  files were skipped.
- **Restore fidelity:** restores file contents, POSIX permission bits, and modification times.
  Restoring a whole folder removes files that were added after the snapshot, recreates deleted ones,
  prunes folders left empty, and never touches ignored files. On Windows, POSIX mode bits are a no-op.
- **Cleanup:** `foldertime gc --dry-run` tells you what would go; without `--dry-run` it keeps the
  newest `--keep-last` snapshots plus one snapshot per day for `--keep-days` days, then removes the
  rest and any objects no snapshot references.

---

## Safety and privacy

- **100% local.** No telemetry, no accounts, no network calls. The UI loads no external assets.
- **Loopback only.** The web server binds to `127.0.0.1`. State-changing requests (`POST`) must carry
  the `X-Foldertime: 1` header and, when an `Origin` header is present, come from the same host — so a
  random website open in your browser cannot snapshot or restore anything.
- **No path escapes.** File paths coming from the API are normalized and validated; anything that
  tries to leave the tracked folder is rejected.
- **Undoable restores.** A `pre-restore` snapshot is written before any restore that changes files,
  whenever the folder's current state is not already saved as the latest snapshot.
- **Not encrypted at rest.** `.foldertime/` stores your files' contents (compressed, not encrypted).
  Treat it with the same care as the folder itself; full-disk encryption is your friend. An encrypted
  store is on the roadmap.
- **Not a backup by itself.** It keeps history on the same disk. If the disk dies, the history dies
  with it — copy the folder (or `.foldertime/`) to another disk or cloud for real backup.
- **Working folder is the source of truth.** If you edit files outside Foldertime, the next snapshot
  simply captures them.
- **Don't commit `.foldertime/` to Git.** `foldertime init` prints a reminder when it detects a `.git`
  directory. Add `.foldertime/` to `.gitignore`.

---

## How it compares

| | Time Machine | Windows File History | Dropbox / OneDrive history | Git | restic / borg / Timeshift | **Foldertime** |
| --- | --- | --- | --- | --- | --- | --- |
| Scope | Whole Mac | User libraries | Synced cloud folder | Folder in a repo | Whole system / whole disk | **Any single folder** |
| Setup | External drive | Extra drive + settings | Cloud account | `init` + commits + `.gitignore` | Repository + target | **`init`, `snap`** |
| Cost | Free with a Mac | Included | Tied to plan | Free | Free | **Free (MIT)** |
| Visual timeline | ✅ | Partial | ✅ (web) | ✖ (or IDE plugins) | ✖ | **✅ local web UI** |
| One-click restore | ✅ | ✅ | ✅ | ✖ | ✖ | **✅ file or folder** |
| Handles binary files happily | ✅ | ✅ | ✅ | Awkward | ✅ | **✅** |
| Deduplicated storage | ✅ | ✖ | — | ✅ | ✅ | **✅** |
| Platforms | macOS | Windows | All | All | Mostly Linux | **Linux · macOS · Windows** |
| Runtime dependencies | — | — | — | git | Native binaries | **Python stdlib only** |

Time Machine, File History and cloud rewinds are good at what they do — protecting a whole machine or
a synced cloud folder. Foldertime is for the folder you are actively working in right now, with zero
ceremony. If the folder is already a Git repository, think of Foldertime as a complement: Git tracks
the text history you commit, Foldertime tracks the entire folder as it actually is — including
binaries, untracked files and things Git ignores.

---

## FAQ

**Is Foldertime a backup?**
It is version history on the same disk — great for "oops, undo that", not for "my laptop was stolen".
Copy `.foldertime/` (or the folder) elsewhere for real backup.

**How much disk space will it use?**
Only unique file contents are stored, compressed. Snapshots where little changed add little. `foldertime info`
shows logical vs. unique bytes and the size on disk; `foldertime gc` trims old history; the size limit
keeps huge files out.

**I restored the wrong snapshot. Can I go back?**
Yes. Restoring creates a `pre-restore` snapshot of how things were just before (when the folder
differed from the latest snapshot). Select it in the timeline and restore again.

**What happens if I rename a file?**
In that snapshot it appears as one file deleted and one added (Foldertime does not do rename detection),
but because content is deduplicated the file's bytes are not stored twice.

**Does it track folder permissions, empty folders or symlinks?**
No. Contents, POSIX mode bits and mtimes of regular files only.

**Can I use it on a network drive, WSL or a synced cloud folder?**
It is plain file I/O plus SQLite, so it usually works, but file locking and mtimes over network shares
are unreliable — don't point it at a folder that is being rewritten by a sync client while watching.

**One `.foldertime` per folder?**
Yes. There is no global index across folders.

**How do I stop tracking a folder?**
Delete `.foldertime/` inside it. Nothing else is touched.

**Why Python?**
It is preinstalled or one package away on every OS, and "zero dependencies" means the tool still runs
in five years. The whole thing is a small package: core engine, CLI, HTTP server and a single embedded
HTML page.

---

## Roadmap

- Optional encryption at rest for `.foldertime/` (passphrase-based).
- Native filesystem watchers (inotify / FSEvents / ReadDirectoryChangesW) instead of polling.
- Pin snapshots so `gc` never removes them.
- Search file contents across snapshots from the UI.
- Richer `.foldertimeignore` compatibility and per-folder size config command.
- Localized UI strings (English / 简体中文).

Ideas and issues are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Development

The project has no runtime or test dependencies; the test suite uses the standard library's `unittest`.

```bash
git clone <this-repo-url> foldertime
cd foldertime

# 83 tests: storage engine, ignore rules, restore, gc, CLI, HTTP API
python3 -m unittest discover -s tests -v

# play with the CLI without installing
PYTHONPATH=src python3 -m foldertime demo /tmp/demo
PYTHONPATH=src python3 -m foldertime ui -C /tmp/demo --no-open

# regenerate the screenshots in docs/images (needs Playwright + Chromium)
python3 scripts/screenshots.py
```

Project layout:

```
foldertime/
├── pyproject.toml              # packaging metadata (setuptools, zero dependencies)
├── src/foldertime/
│   ├── core.py                 # repository, content-addressed store, snapshots, diff, restore, gc
│   ├── cli.py                  # argparse command line
│   ├── web.py                  # local HTTP API (stdlib http.server)
│   ├── ui.html                 # single-file timeline UI (no external assets)
│   ├── demo.py                 # sample project generator
│   └── util.py                 # small formatting helpers
├── tests/                      # testlib.py, test_core.py, test_cli.py, test_web.py
├── scripts/screenshots.py      # regenerates docs/images (dev tool, needs Playwright)
└── .github/workflows/ci.yml    # tests on Linux, macOS, Windows × Python 3.9–3.13
```

---

## License

[MIT](LICENSE) © Foldertime contributors
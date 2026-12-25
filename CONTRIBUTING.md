# Contributing to Foldertime

Thanks for wanting to make Foldertime better! Bug reports, fixes, docs and ideas are all welcome.

## Ground rules

1. **Zero runtime dependencies.** Everything ships on the Python 3.9+ standard library. Please don't add third-party
   packages to `dependencies`; test and dev tooling should stay optional.
2. **The UI is one self-contained file.** `src/foldertime/ui.html` must not load anything from the network (no CDN
   scripts, fonts, styles, images). Inline SVG icons and system fonts only.
3. **Cross-platform.** Foldertime runs on Linux, macOS and Windows. Use `pathlib`, store relative paths with `/`
   internally, and test anything that touches file modes, locking or timestamps with care.
4. **Tests for behaviour changes.** The suite uses only `unittest` and runs in a few seconds:

   ```bash
   python3 -m unittest discover -s tests -v
   ```

5. **Safety first.** Never weaken the loopback-only binding, the `X-Foldertime` / same-origin checks for `POST`
   requests, or the path-validation helpers in `core.normalize_rel_path`.

## Getting started

```bash
git clone <your-fork-url> foldertime
cd foldertime

python3 -m unittest discover -s tests -v          # all tests
PYTHONPATH=src python3 -m foldertime demo /tmp/demo
PYTHONPATH=src python3 -m foldertime ui -C /tmp/demo --no-open
```

To look at the UI while developing, run the demo above and open `http://127.0.0.1:8765/` (the port is printed when
the server starts).

## Where things live

| Path | What it is |
| --- | --- |
| `src/foldertime/core.py` | Repository format, content-addressed object store, snapshot, diff, restore, gc |
| `src/foldertime/cli.py` | Command line interface (`argparse`) |
| `src/foldertime/web.py` | Local HTTP server and JSON API (stdlib `http.server`) |
| `src/foldertime/ui.html` | The single-file timeline UI |
| `src/foldertime/demo.py` | Generator for the `product-launch` demo folder |
| `tests/test_core.py` | Storage engine, ignore rules, snapshot/diff/restore/gc |
| `tests/test_cli.py` | End-to-end CLI behaviour |
| `tests/test_web.py` | HTTP API: status codes, safety checks, snapshot/restore |
| `scripts/screenshots.py` | Regenerates `docs/images/*` with Playwright (dev-only) |

## Reporting bugs

Please include:

- your OS and Python version (`python3 --version`),
- the Foldertime version (`foldertime --version`),
- what you did, what you expected, what happened instead,
- `foldertime info` output and, if relevant, the smallest folder layout that reproduces the issue.

Never paste the contents of private files — paths and file names are usually enough.

## Pull requests

- Keep pull requests focused; one topic per PR.
- Add or update tests, and make sure the whole suite passes.
- If the change is user-visible, update `README.md` and `CHANGELOG.md` (and `README.zh-CN.md` if you can).
- Code style is deliberately plain: 4 spaces, standard library only, small functions, comments that explain *why*.
  There is no formatter or linter requirement.

## Good first issues

- More `.foldertimeignore` compatibility tests.
- Windows-specific test coverage for locking and mtime round-trips.
- UI polish: empty states, keyboard navigation, small-screen layout.
- Documentation improvements and translations.
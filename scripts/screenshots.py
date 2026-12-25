#!/usr/bin/env python3
"""Regenerate the screenshots in docs/images from the built-in demo folder.

Usage:
    python scripts/screenshots.py [--out docs/images] [--demo-dir DIR]

This is a development helper, not part of the package.  It needs:

    pip install playwright && playwright install chromium

(or set CHROMIUM_PATH to an existing Chromium/Chrome binary).
Foldertime itself has zero dependencies.
"""

from __future__ import annotations

import argparse
import base64
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from foldertime import __version__  # noqa: E402
from foldertime.core import Repo  # noqa: E402
from foldertime.demo import build_demo  # noqa: E402
from foldertime.web import create_server  # noqa: E402

VIEWPORT = {"width": 1440, "height": 900}


def find_chromium() -> str | None:
    candidates = [
        os.environ.get("CHROMIUM_PATH"),
        "/usr/local/bin/chromium",
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("google-chrome"),
        shutil.which("chrome"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    return None


SOCIAL_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><style>
  *{box-sizing:border-box;margin:0;padding:0}
  html,body{width:1280px;height:640px;overflow:hidden;background:#f5f2ea;color:#1c1b18;
    font-family:"Inter","Segoe UI","Helvetica Neue",Arial,sans-serif}
  .wrap{position:relative;width:1280px;height:640px;padding:54px 0 0 64px;display:flex;gap:44px}
  .left{width:436px;flex:none;padding-top:22px}
  .brand{display:flex;align-items:center;gap:12px;font-weight:750;font-size:21px;letter-spacing:-.01em}
  .mark{width:38px;height:38px;border-radius:11px;background:#dd5a2e;color:#fff;display:grid;place-items:center}
  h1{font-size:74px;line-height:1.0;letter-spacing:-.045em;font-weight:800;margin-top:30px}
  h1 span{color:#dd5a2e}
  p.tag{font-size:20px;line-height:1.38;color:#54514b;margin-top:20px;letter-spacing:-.005em}
  .chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:24px}
  .chip{font-size:13.5px;font-weight:600;padding:7px 12px;border-radius:999px;background:#fff;border:1px solid #e2dccf;color:#3f3c36}
  .chip b{color:#dd5a2e;font-weight:700}
  .shot{position:absolute;right:-84px;top:74px;width:836px;border-radius:16px 0 0 16px;overflow:hidden;
    box-shadow:0 30px 70px rgba(40,30,15,.24),0 0 0 1px rgba(40,30,15,.10);transform:rotate(-1.2deg)}
  .shot img{display:block;width:836px}
  .bar{position:absolute;left:0;right:0;bottom:0;height:54px;background:#1c1b18;color:#f5f2ea;display:flex;
    align-items:center;justify-content:space-between;padding:0 64px;font-size:16px;font-weight:600}
  .bar code{font:15px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:rgba(255,255,255,.10);
    padding:6px 11px;border-radius:8px;color:#ffb796}
  .bar .r{opacity:.72;font-weight:500}
</style></head><body>
<div class="wrap">
  <div class="left">
    <div class="brand"><div class="mark">__MARK__</div>Foldertime</div>
    <h1>Undo for<br>any <span>folder.</span></h1>
    <p class="tag">A free, local Time Machine for the folders you actually work in — no Git, no cloud, no subscription.</p>
    <div class="chips">
      <div class="chip"><b>0</b> dependencies</div>
      <div class="chip"><b>100%</b> local</div>
      <div class="chip">Linux · macOS · Windows</div>
      <div class="chip">MIT</div>
    </div>
  </div>
  <div class="shot"><img src="data:image/png;base64,__SHOT__" alt=""></div>
</div>
<div class="bar"><code>pipx install foldertime</code><span class="r">foldertime snap · foldertime ui · foldertime restore</span></div>
</body></html>
"""

MARK_SVG = (
    '<svg width="22" height="22" viewBox="0 0 24 24" fill="none">'
    '<path d="M12 5a7 7 0 1 1-6.6 4.7" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/>'
    '<path d="M4.2 4.6v4.8h4.8" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M12 8.6V12l2.4 1.5" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    "</svg>"
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", default=str(ROOT / "docs" / "images"))
    parser.add_argument("--demo-dir", default=None, help="where to build the demo folder (default: a temp dir)")
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("This script needs Playwright: pip install playwright && playwright install chromium", file=sys.stderr)
        return 2

    tmp = None
    if args.demo_dir:
        demo_root = Path(args.demo_dir)
    else:
        tmp = tempfile.TemporaryDirectory(prefix="foldertime-shots-")
        demo_root = Path(tmp.name) / "product-launch"
    if demo_root.exists():
        shutil.rmtree(demo_root)
    build_demo(demo_root)
    repo = Repo.find(demo_root)
    by_msg = {s["message"]: s["id"] for s in repo.list_snapshots()}
    budget_snap = next(v for k, v in by_msg.items() if k.startswith("Update budget"))

    server = create_server(repo, 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}/"

    chromium = find_chromium()
    errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=chromium,
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            ctx = browser.new_context(viewport=VIEWPORT, device_scale_factor=2)
            page = ctx.new_page()
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(str(e)))

            page.goto(url, wait_until="networkidle")
            page.wait_for_selector(".tl-item")
            page.wait_for_selector(".file-row")
            page.wait_for_timeout(500)
            page.screenshot(path=str(out / "timeline.png"))
            print("wrote", out / "timeline.png")

            # --- drawer with a real diff: budget.csv in "Update budget..." --------
            page.click(f'.tl-item[data-id="{budget_snap}"]')
            page.wait_for_selector('.file-row[data-path="budget.csv"]')
            page.wait_for_timeout(350)
            page.click('.file-row[data-path="budget.csv"]')
            page.wait_for_selector("#drawer.open .drawer-name")
            page.wait_for_selector("#drawer .drawer-body .code-line, #drawer .drawer-body .diff-view")
            page.wait_for_timeout(350)
            page.screenshot(path=str(out / "file-preview.png"))
            print("wrote", out / "file-preview.png")

            page.click('#drawer [data-action="drawer-tab"][data-tab="diff"]')
            page.wait_for_selector("#drawer .diff-view .dl")
            page.wait_for_timeout(350)
            page.screenshot(path=str(out / "file-changes.png"))
            print("wrote", out / "file-changes.png")

            page.keyboard.press("Escape")
            page.wait_for_timeout(300)

            # --- compare two snapshots -------------------------------------------
            page.click('[data-action="tab"][data-tab="compare"]')
            page.wait_for_selector(".cmp-field")
            page.wait_for_selector(".file-card .file-row")
            page.wait_for_timeout(450)
            page.screenshot(path=str(out / "compare.png"))
            print("wrote", out / "compare.png")

            # --- unsaved changes vs working folder --------------------------------
            page.click('[data-action="tab"][data-tab="changes"]')
            page.wait_for_timeout(550)
            page.screenshot(path=str(out / "changes.png"))
            print("wrote", out / "changes.png")

            if errors:
                print("Browser console errors:", file=sys.stderr)
                for e in errors:
                    print("  -", e, file=sys.stderr)
                return 1

            # --- social preview (1280x640) ----------------------------------------
            shot_b64 = base64.b64encode((out / "timeline.png").read_bytes()).decode("ascii")
            html = SOCIAL_HTML.replace("__MARK__", MARK_SVG).replace("__SHOT__", shot_b64)
            sctx = browser.new_context(viewport={"width": 1280, "height": 640}, device_scale_factor=1)
            spage = sctx.new_page()
            spage.set_content(html, wait_until="load")
            spage.wait_for_timeout(300)
            spage.screenshot(path=str(out / "social-preview.png"))
            print("wrote", out / "social-preview.png")
            sctx.close()
            ctx.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        if tmp is not None:
            tmp.cleanup()
    print(f"Done. Screenshots from Foldertime {__version__}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
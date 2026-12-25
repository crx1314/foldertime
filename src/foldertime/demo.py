"""Build a small, realistic sample folder so people can try Foldertime in seconds."""

from __future__ import annotations

import struct
import time
import zlib
from pathlib import Path

from .core import FoldertimeError, Repo


def _png(width: int, height: int) -> bytes:
    """A tiny valid PNG: warm background with a soft sun disc (no dependencies)."""
    rows = []
    cx, cy, r2 = width * 0.62, height * 0.38, (width * 0.22) ** 2
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            dx, dy = x - cx, y - cy
            if dx * dx + dy * dy <= r2:
                row += bytes((224, 82, 45))
            else:
                row += bytes((244, 239, 228))
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(rows)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


PROPOSAL_V1 = """# Lumen - Product Launch Proposal

**Owner:** Maya Chen
**Target:** March 18, 2027
**Status:** Draft

## Summary

Lumen is a small, local-first desk lamp controller that helps people keep a
healthy work rhythm without installing another phone app. It talks to a tiny
base station over Bluetooth and everything stays on the desk.

## Goals

- Ship the first batch of 500 units
- Reach 1,000 pre-orders before launch day
- Keep the companion app free, offline and open source

## Open questions

- Should the pre-order page go live in March or April?
- Do we need a certification consultant for the EU market?
"""

PROPOSAL_V2 = PROPOSAL_V1.replace(
    "## Open questions",
    """## Launch plan

1. **February** - finalise the industrial design and order samples
2. **March 2** - photo shoot and landing page copy
3. **March 18** - launch day, pre-orders open

Customers who pre-order recieve a two-year warranty and a free spare bulb.
The whole team will work from the same launch checklist in `notes/kickoff.md`.

## Budget outline

| Item | Planned |
| --- | --- |
| Industrial design | $6,000 |
| Website | $1,800 |
| Photography | $1,200 |

## Open questions""",
)

PROPOSAL_V3 = PROPOSAL_V2.replace("recieve", "receive").replace(
    "The whole team will work from the same launch checklist",
    "The whole team works from the same launch checklist",
)

BUDGET_V1 = """item,owner,planned_usd,actual_usd,notes
Industrial design,Maya,6000,6000,Deposit paid
Base station tooling,Jon,9500,0,Waiting for quotes
Website,Jon,1800,0,Theme and copy
Photography,Ana,1200,0,To schedule
Packaging,Ana,2400,0,Recycled cardboard
"""

BUDGET_V2 = """item,owner,planned_usd,actual_usd,notes
Industrial design,Maya,6000,6400,Final CAD files delivered
Base station tooling,Jon,10400,0,Northstar quote accepted
Website,Jon,1800,1800,Theme and copy
Photography,Ana,1200,950,Studio day March 2
Packaging,Ana,2400,0,Recycled cardboard
Certification consulting,Jon,2400,0,EU and UK
"""

BUDGET_V3 = BUDGET_V2 + "Launch event,Jon,2500,0,Not approved yet\n"

MEETING_V1 = """# Kickoff notes - Jan 12

Present: Maya, Jon, Ana

- Agreed on a March 18 launch date
- Maya to finish the industrial design by Feb 6
- Jon to compare three base-station suppliers
- Ana to source recycled packaging
"""

MEETING_V2 = MEETING_V1 + """
## Follow-up - Feb 20

- Jon: base-station tooling quote is $10,400 (up from $9,500)
- Ana: photo shoot booked for March 2
- Maya: the pre-order page still needs final copy
"""

KICKOFF_V1 = """# Launch checklist

- [x] Pick a launch date
- [x] Draft the proposal
- [ ] Freeze the budget
- [ ] Sign off packaging
- [ ] Publish the pre-order page
"""

KICKOFF_V2 = """# Launch checklist

- [x] Pick a launch date
- [x] Draft the proposal
- [x] Freeze the budget
- [ ] Sign off packaging
- [x] Publish the pre-order page (draft is live)
"""

VENDOR_QUOTES = """# Base station vendor quotes

| Vendor | Tooling quote | Lead time | Notes |
| --- | --- | --- | --- |
| Northstar Plastics | $10,400 | 5 weeks | Local, accepts small batches |
| BrightMold | $13,200 | 4 weeks | Cheaper unit price at 2k+ |
| Shenzhen K&L | $8,900 | 8 weeks | Shipping and duties not included |

Recommendation: **Northstar Plastics** - the best balance of lead time and risk.
"""

OLD_OUTLINE = """# Old outline (do not use)

This was the first brain dump before the kickoff meeting. Superseded by
`proposal.md` and `notes/kickoff.md`.
"""

APP_PY = '''"""Tiny prototype that talks to the Lumen base station."""


def brightness_for_hour(hour: int) -> int:
    """Warm, dim light in the evening; bright during the day."""
    if 9 <= hour < 18:
        return 90
    if 18 <= hour < 22:
        return 55
    return 15


if __name__ == "__main__":
    print("Brightness now:", brightness_for_hour(21), "%")
'''

WAITLIST_V1 = """week,visitors,preorders
2027-W05,412,18
2027-W06,655,31
2027-W07,980,57
2027-W08,1204,78
"""

WAITLIST_V2 = """week,visitors,preorders
2027-W05,412,18
2027-W06,655,31
2027-W07,980,57
2027-W08,1204,78
2027-W09,1876,142
2027-W10,2410,203
2027-W11,3015,286
"""

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Lumen - a calmer desk lamp</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <main>
    <p class="eyebrow">Coming March 18</p>
    <h1>A calmer desk lamp.</h1>
    <p class="lede">Lumen keeps your work rhythm healthy without another app on your phone.</p>
    <button>Notify me at launch</button>
  </main>
</body>
</html>
"""

STYLE_CSS = """body {
  margin: 0;
  min-height: 100vh;
  display: grid;
  place-items: center;
  background: #f4efe4;
  color: #1c1b18;
  font-family: system-ui, sans-serif;
}

main {
  max-width: 32rem;
  padding: 2rem;
}

.eyebrow {
  color: #e0522d;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

h1 {
  font-size: 3rem;
  line-height: 1.05;
  margin: 0.25rem 0 1rem;
}

.lede {
  font-size: 1.2rem;
  color: #6f6a60;
}

button {
  padding: 0.8rem 1.4rem;
  border: 0;
  border-radius: 999px;
  background: #1c1b18;
  color: #fff;
  font-size: 1rem;
  cursor: pointer;
}
"""

TODO_MD = """# This week

- Send the updated budget to Maya
- Review landing page copy before the photo shoot
- Ask Northstar for the tooling contract
"""


def _write(root: Path, rel: str, content) -> None:
    path = root.joinpath(*rel.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def build_demo(path) -> Path:
    root = Path(path).expanduser().resolve()
    if root.exists():
        if not root.is_dir():
            raise FoldertimeError(f"Not a folder: {root}")
        if any(root.iterdir()):
            raise FoldertimeError(
                f"{root} already exists and is not empty. Pick another name, e.g. `foldertime demo my-demo`."
            )
    root.mkdir(parents=True, exist_ok=True)
    repo = Repo.init(root)
    now = time.time()
    day = 86400

    # --- Snapshot 1: initial import -------------------------------------------------
    _write(
        root,
        "proposal.md",
        PROPOSAL_V1,
    )
    _write(root, "budget.csv", BUDGET_V1)
    _write(root, "notes/meeting.md", MEETING_V1)
    _write(root, "src/app.py", APP_PY)
    _write(root, "data/waitlist.csv", WAITLIST_V1)
    _write(root, "assets/logo.png", _png(160, 160))
    _write(root, "old-outline.md", OLD_OUTLINE)
    repo.snapshot(message="Initial import", kind="initial", created_at=now - 4 * day + 3600)

    # --- Snapshot 2: draft launch plan ---------------------------------------------
    _write(root, "proposal.md", PROPOSAL_V2)
    _write(root, "notes/kickoff.md", KICKOFF_V1)
    repo.snapshot(message="Draft launch plan and checklist", kind="manual", created_at=now - 3 * day + 7200)

    # --- Snapshot 3: vendor quotes & budget ----------------------------------------
    _write(root, "budget.csv", BUDGET_V2)
    _write(root, "notes/meeting.md", MEETING_V2)
    _write(root, "notes/vendor-quotes.md", VENDOR_QUOTES)
    (root / "old-outline.md").unlink()
    repo.snapshot(message="Update budget after vendor quotes", kind="manual", created_at=now - 2 * day - 5400)

    # --- Snapshot 4: typo fix -------------------------------------------------------
    _write(root, "proposal.md", PROPOSAL_V3)
    repo.snapshot(message="Fix typos in proposal", kind="manual", created_at=now - 5 * 3600)

    # --- Snapshot 5: landing page ---------------------------------------------------
    _write(root, "site/index.html", INDEX_HTML)
    _write(root, "site/style.css", STYLE_CSS)
    _write(root, "data/waitlist.csv", WAITLIST_V2)
    _write(root, "notes/kickoff.md", KICKOFF_V2)
    repo.snapshot(message="Add landing page draft and update waitlist", kind="manual", created_at=now - 40 * 60)

    # --- Leave a few unsaved changes for the UI to show ------------------------------
    _write(root, "budget.csv", BUDGET_V3)
    _write(root, "notes/todo.md", TODO_MD)
    (root / "src/app.py").unlink()
    try:
        (root / "src").rmdir()
    except OSError:
        pass
    return root
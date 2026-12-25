"""Small formatting and decoding helpers shared by the CLI and the web UI."""

from __future__ import annotations

import math
import time
from datetime import datetime


def human_size(num_bytes) -> str:
    """Format a byte count for humans: 0 B, 964 B, 12.3 KB, 4.2 MB ..."""
    try:
        n = float(num_bytes)
    except (TypeError, ValueError):
        return "0 B"
    if n < 0:
        n = 0.0
    units = ["B", "KB", "MB", "GB", "TB"]
    if n < 1024:
        return f"{int(n)} B"
    idx = min(int(math.floor(math.log(n, 1024))), len(units) - 1)
    value = n / (1024 ** idx)
    if value >= 100:
        return f"{value:.0f} {units[idx]}"
    if value >= 10:
        return f"{value:.1f} {units[idx]}"
    return f"{value:.2f} {units[idx]}"


def human_age(ts, now=None) -> str:
    """'just now', '3 min ago', '2 h ago', '4 d ago' ..."""
    if ts is None:
        return "never"
    now = time.time() if now is None else now
    delta = max(0.0, now - float(ts))
    if delta < 45:
        return "just now"
    if delta < 3600:
        return f"{int(round(delta / 60))} min ago"
    if delta < 86400:
        hours = int(delta // 3600)
        return f"{hours} h ago"
    if delta < 86400 * 30:
        return f"{int(delta // 86400)} d ago"
    if delta < 86400 * 365:
        return f"{int(delta // (86400 * 30))} mo ago"
    return f"{int(delta // (86400 * 365))} y ago"


def fmt_local(ts, fmt: str = "%Y-%m-%d %H:%M") -> str:
    if ts is None:
        return "-"
    return datetime.fromtimestamp(float(ts)).strftime(fmt)


def fmt_local_seconds(ts) -> str:
    return fmt_local(ts, "%Y-%m-%d %H:%M:%S")


def iso_local(ts) -> str:
    if ts is None:
        return None
    return datetime.fromtimestamp(float(ts)).astimezone().isoformat(timespec="seconds")


def plural(n, word: str, suffix: str = "s") -> str:
    return f"{n} {word}{'' if n == 1 else suffix}"


def is_probably_text(data: bytes) -> bool:
    """Heuristic: no NUL bytes in the head and valid UTF-8 all the way through."""
    if data is None:
        return False
    if b"\x00" in data[:8192]:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True
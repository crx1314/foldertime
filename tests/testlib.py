"""Shared helpers for the test-suite (standard library only)."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from foldertime.core import Repo  # noqa: E402

# Deterministic, strictly increasing modification times so tests never depend
# on filesystem timestamp granularity.
_tick = [1_700_000_000_000_000_000]


def next_mtime_ns() -> int:
    _tick[0] += 1_000_000_000
    return _tick[0]


def write(root, rel, data, mtime_ns=None):
    """Write a file with a fresh mtime (unless given) and return its path."""
    path = Path(root).joinpath(*rel.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)
    t = mtime_ns if mtime_ns is not None else next_mtime_ns()
    os.utime(path, ns=(t, t))
    return path


def delete(root, rel):
    Path(root).joinpath(*rel.split("/")).unlink()


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ft-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def make_repo(self, name="ws", **kwargs):
        root = self.tmp / name
        root.mkdir(parents=True, exist_ok=True)
        return Repo.init(root, **kwargs), root
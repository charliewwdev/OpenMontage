#!/usr/bin/env python3
"""Resume-friendly thumb mirror for the reference library."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

import ref_library as refs  # noqa: E402


def main() -> int:
    import os

    projects = Path(os.environ.get("STUDIO_PROJECTS_ROOT") or os.environ.get("PROJECTS_ROOT") or (ROOT / "projects"))
    chunk = int(os.environ.get("REFS_MIRROR_CHUNK") or "100")
    total = 0
    print(f"projects={projects} chunk={chunk}", flush=True)
    while True:
        res = refs.mirror_thumbs(projects, limit=chunk, sleep=0.01, only_missing=True)
        d = int(res.get("downloaded") or 0)
        total += d
        print(f"{res} cum={total}", flush=True)
        if d == 0:
            break
    print(f"DONE total={total}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

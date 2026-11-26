#!/usr/bin/env python3
"""Import PoseWear / AI Gallery metadata (+ optional thumbs) into OpenMontage ref library.

Usage (from repo root or studio/):
  python studio/scripts/import_posewear_refs.py --meta-only
  python studio/scripts/import_posewear_refs.py --thumbs --kinds pose,costume,portrait --limit 200
  python studio/scripts/import_posewear_refs.py --thumbs --kinds portrait  # CC0 faces

Images marked regeneratable may be replaced later via Studio image providers.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server"
sys.path.insert(0, str(SERVER))

import ref_library as refs  # noqa: E402

UA = {"User-Agent": "OpenMontageRefImport/1.0"}


def projects_root() -> Path:
    env = Path(__file__).resolve().parents[2]  # repo
    # Prefer studio/projects if present, else env STUDIO_PROJECTS_ROOT
    import os

    raw = (os.environ.get("STUDIO_PROJECTS_ROOT") or os.environ.get("PROJECTS_ROOT") or "").strip()
    if raw:
        return Path(raw)
    candidate = ROOT / "projects"
    candidate.mkdir(parents=True, exist_ok=True)
    return candidate


def http_get(url: str, timeout: float = 120) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def load_json(path: str) -> list:
    url = refs.remote_url(path)
    data = json.loads(http_get(url).decode("utf-8"))
    if not isinstance(data, list):
        raise RuntimeError(f"expected list from {url}")
    return data


def guess_ctype(name: str) -> str:
    lower = name.lower()
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith(".jpg") or lower.endswith(".jpeg"):
        return "image/jpeg"
    if lower.endswith(".webp"):
        return "image/webp"
    return "image/webp"


def import_kind(
    projects: Path,
    kind: str,
    *,
    thumbs: bool,
    limit: int | None,
    sleep: float,
) -> tuple[int, int]:
    path = refs.POSEWEAR_JSON.get(kind)
    if not path:
        raise SystemExit(f"unknown kind: {kind}")
    rows = load_json(path)
    if limit is not None:
        rows = rows[: max(0, limit)]
    normalizers = {
        "pose": refs.normalize_posewear_pose,
        "costume": refs.normalize_posewear_costume,
        "portrait": refs.normalize_posewear_portrait,
    }
    normalize = normalizers[kind]
    items: list[dict] = []
    downloaded = 0
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        item = normalize(row)
        item = refs.with_remote_urls(item)
        if thumbs:
            rel = item.get("thumb") or item.get("image") or ""
            if rel:
                try:
                    data = http_get(refs.remote_url(rel), timeout=60)
                    fname = Path(str(rel)).name or f"{item['sourceId']}.webp"
                    stored = refs.store_media_file(
                        projects,
                        kind=kind,
                        item_id=str(item.get("sourceId") or item["id"]),
                        filename=fname,
                        data=data,
                        content_type=guess_ctype(fname),
                    )
                    item["localThumb"] = fname
                    item["thumbUrl"] = stored["url"]
                    if stored.get("publicUrl"):
                        item["publicThumb"] = stored["publicUrl"]
                    downloaded += 1
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    print(f"  ! thumb fail {item.get('id')}: {exc}", file=sys.stderr)
                if sleep:
                    time.sleep(sleep)
        items.append(item)
        if (i + 1) % 200 == 0:
            print(f"  … {kind} prepared {i + 1}/{len(rows)}")
    refs.upsert_items(projects, items, source="posewear.pages.dev")
    return len(items), downloaded


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kinds", default="pose,costume,portrait", help="comma list")
    ap.add_argument("--meta-only", action="store_true", help="catalog only, no image download")
    ap.add_argument("--thumbs", action="store_true", help="download thumbnail images")
    ap.add_argument("--limit", type=int, default=None, help="max items per kind")
    ap.add_argument("--sleep", type=float, default=0.02, help="pause between downloads")
    ap.add_argument("--projects-root", default="", help="override STUDIO_PROJECTS_ROOT")
    args = ap.parse_args()
    if args.projects_root:
        import os

        os.environ["STUDIO_PROJECTS_ROOT"] = args.projects_root
    projects = projects_root()
    thumbs = bool(args.thumbs) and not args.meta_only
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    print(f"projects_root={projects}")
    print(f"kinds={kinds} thumbs={thumbs} limit={args.limit}")
    total_items = 0
    total_dl = 0
    for kind in kinds:
        print(f"→ importing {kind}…")
        n, d = import_kind(projects, kind, thumbs=thumbs, limit=args.limit, sleep=args.sleep)
        print(f"  ok items={n} thumbs={d}")
        total_items += n
        total_dl += d
    cat = refs.load_catalog(projects)
    print(f"done total_items={total_items} thumbs={total_dl} stats={cat.get('stats')}")
    print(f"catalog={refs.catalog_path(projects)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

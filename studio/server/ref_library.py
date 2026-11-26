"""Official reference library (poses / costumes / portraits) for Drama Studio.

Catalog lives under ``PROJECTS_ROOT/_refs/catalog.json``.
Binary thumbs/fulls under ``PROJECTS_ROOT/_refs/media/{kind}/{id}/…``
and optionally mirrored to MinIO ``{prefix}/refs/…``.

Source metadata can be imported from PoseWear-style JSON; images may be
mirrored or later regenerated with Studio providers.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("studio.ref_library")
_seed_lock = threading.Lock()
_seed_attempted = False

KINDS = ("pose", "costume", "portrait")
KIND_LABELS = {
    "pose": "姿势",
    "costume": "服装",
    "portrait": "人像",
}


def refs_root(projects_root: Path) -> Path:
    root = Path(projects_root) / "_refs"
    (root / "media").mkdir(parents=True, exist_ok=True)
    return root


def catalog_path(projects_root: Path) -> Path:
    return refs_root(projects_root) / "catalog.json"


def media_dir(projects_root: Path, kind: str, item_id: str) -> Path:
    safe_kind = _safe_seg(kind)
    safe_id = _safe_seg(item_id)
    d = refs_root(projects_root) / "media" / safe_kind / safe_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_seg(value: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "").strip())[:120]
    return s or "x"


def empty_catalog() -> dict[str, Any]:
    return {
        "version": 1,
        "updatedAt": "",
        "source": "",
        "items": [],
        "stats": {k: 0 for k in KINDS},
    }


def load_catalog(projects_root: Path) -> dict[str, Any]:
    path = catalog_path(projects_root)
    if not path.is_file():
        return empty_catalog()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("ref catalog read failed: %s", exc)
        return empty_catalog()
    if not isinstance(data, dict):
        return empty_catalog()
    items = data.get("items")
    if not isinstance(items, list):
        data["items"] = []
    return data


def save_catalog(projects_root: Path, catalog: dict[str, Any]) -> Path:
    path = catalog_path(projects_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    items = catalog.get("items") if isinstance(catalog.get("items"), list) else []
    stats = {k: 0 for k in KINDS}
    for it in items:
        kind = str((it or {}).get("kind") or "")
        if kind in stats:
            stats[kind] += 1
    catalog = dict(catalog)
    catalog["items"] = items
    catalog["stats"] = stats
    catalog["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    # Best-effort MinIO catalog mirror
    try:
        import object_store as oss

        if oss.enabled():
            key = oss._key("refs", "catalog.json")  # noqa: SLF001
            oss.put_bytes(key, path.read_bytes(), "application/json")
    except Exception as exc:  # noqa: BLE001
        logger.debug("ref catalog minio mirror skipped: %s", exc)
    return path


def upsert_items(projects_root: Path, new_items: list[dict[str, Any]], *, source: str = "") -> dict[str, Any]:
    cat = load_catalog(projects_root)
    by_id: dict[str, dict[str, Any]] = {}
    for it in cat.get("items") or []:
        if isinstance(it, dict) and it.get("id"):
            by_id[str(it["id"])] = it
    for it in new_items:
        if not isinstance(it, dict) or not it.get("id"):
            continue
        iid = str(it["id"])
        prev = by_id.get(iid) or {}
        merged = {**prev, **it}
        by_id[iid] = merged
    items = sorted(by_id.values(), key=lambda x: (str(x.get("kind") or ""), str(x.get("id") or "")))
    cat["items"] = items
    if source:
        cat["source"] = source
    save_catalog(projects_root, cat)
    return cat


def filter_items(
    items: list[dict[str, Any]],
    *,
    kind: str = "all",
    category: str = "all",
    q: str = "",
    nsfw: str = "hide",
    sort: str = "default",
) -> list[dict[str, Any]]:
    view = [x for x in items if isinstance(x, dict)]
    k = (kind or "all").strip().lower()
    if k and k not in ("all", "全部", "*"):
        view = [x for x in view if str(x.get("kind") or "") == k]
    cat = (category or "all").strip()
    if cat and cat not in ("all", "全部", "全部分类", "*"):
        view = [
            x
            for x in view
            if cat == str(x.get("category") or "")
            or cat in (x.get("tags") or [])
            or cat == str(x.get("line") or "")
        ]
    mode = (nsfw or "hide").strip().lower()
    if mode in ("hide", "sfw", "0", "false"):
        view = [x for x in view if not x.get("nsfw")]
    elif mode in ("only", "nsfw"):
        view = [x for x in view if x.get("nsfw")]
    query = (q or "").strip().lower()
    if query:
        view = [
            x
            for x in view
            if query in str(x.get("title") or "").lower()
            or query in str(x.get("titleEn") or "").lower()
            or query in str(x.get("prompt") or "").lower()
            or query in str(x.get("promptZh") or "").lower()
            or query in str(x.get("category") or "").lower()
            or query in str(x.get("id") or "").lower()
            or any(query in str(t).lower() for t in (x.get("tags") or []))
        ]
    sort_key = (sort or "default").strip().lower()
    if sort_key in ("id", "编号"):
        view.sort(key=lambda x: str(x.get("id") or ""))
    elif sort_key in ("title", "名称"):
        view.sort(key=lambda x: str(x.get("title") or x.get("titleEn") or ""))
    else:
        view.sort(key=lambda x: (str(x.get("kind") or ""), str(x.get("id") or "")))
    return view


def categories_for(items: list[dict[str, Any]], kind: str) -> list[dict[str, str]]:
    counts: dict[str, int] = {}
    for it in items:
        if kind not in ("all", "", "*") and str(it.get("kind") or "") != kind:
            continue
        c = str(it.get("category") or "").strip()
        if not c:
            continue
        counts[c] = counts.get(c, 0) + 1
    return [{"id": k, "label": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def get_item(projects_root: Path, item_id: str) -> dict[str, Any] | None:
    want = str(item_id or "").strip()
    if not want:
        return None
    for it in load_catalog(projects_root).get("items") or []:
        if str((it or {}).get("id") or "") == want:
            return it
    return None


def local_media_path(projects_root: Path, kind: str, item_id: str, name: str) -> Path | None:
    base = media_dir(projects_root, kind, item_id)
    safe = Path(name).name
    path = base / safe
    return path if path.is_file() else None


def store_media_file(
    projects_root: Path,
    *,
    kind: str,
    item_id: str,
    filename: str,
    data: bytes,
    content_type: str = "image/webp",
) -> dict[str, str]:
    path = media_dir(projects_root, kind, item_id) / Path(filename).name
    path.write_bytes(data)
    rel = f"{_safe_seg(kind)}/{_safe_seg(item_id)}/{path.name}"
    public = ""
    try:
        import object_store as oss

        if oss.enabled():
            key = oss._key("refs", rel)  # noqa: SLF001
            public = oss.put_bytes(key, data, content_type) or ""
    except Exception as exc:  # noqa: BLE001
        logger.debug("ref media minio put skipped: %s", exc)
    return {
        "rel": rel,
        "path": str(path),
        "url": f"/api/platform/refs/media/{rel}",
        "publicUrl": public,
    }


def normalize_posewear_pose(row: dict[str, Any]) -> dict[str, Any]:
    angles = []
    for a in row.get("angles") or []:
        if not isinstance(a, dict):
            continue
        angles.append(
            {
                "zh": a.get("zh") or "",
                "en": a.get("en") or "",
                # /t/ retired on PoseWear — keep image (i) as primary.
                "thumb": a.get("i") or a.get("t") or "",
                "image": a.get("i") or a.get("t") or "",
                "original": a.get("o") or "",
            }
        )
    nsfw = "性感" in str(row.get("line") or "") or "双人" in str(row.get("line") or "")
    front = next((a for a in angles if "正面" in str(a.get("zh") or "")), angles[0] if angles else None)
    return {
        "id": f"pose:{row.get('id') or row.get('no')}",
        "sourceId": row.get("id") or row.get("no"),
        "kind": "pose",
        "title": row.get("zh") or row.get("en") or row.get("id"),
        "titleEn": row.get("en") or "",
        "titleJa": row.get("ja") or "",
        "prompt": row.get("en") or "",
        "promptZh": row.get("zh") or "",
        "category": row.get("cat") or "",
        "line": row.get("line") or "",
        "lineEn": row.get("lineEn") or "",
        "tags": [x for x in [row.get("cat"), row.get("line")] if x],
        "nsfw": bool(nsfw),
        "angles": angles,
        "thumb": (front or {}).get("image") or (front or {}).get("thumb") or "",
        "image": (front or {}).get("image") or (front or {}).get("thumb") or "",
        "license": "regeneratable",
        "attribution": "Imported structure from PoseWear / AI Pose Gallery; may be regenerated.",
    }


def normalize_posewear_costume(row: dict[str, Any]) -> dict[str, Any]:
    cat = str(row.get("cat") or "")
    nsfw = any(k in cat for k in ("内衣", "性感", "泳装"))
    return {
        "id": f"costume:{row.get('id')}",
        "sourceId": row.get("id"),
        "kind": "costume",
        "title": row.get("ti") or row.get("zh") or row.get("id"),
        "titleEn": row.get("en") or "",
        "prompt": row.get("en") or row.get("kw") or "",
        "promptZh": row.get("zh") or "",
        "category": cat,
        "categoryEn": row.get("catEn") or "",
        "tags": [x for x in [cat, row.get("kw")] if x],
        "nsfw": bool(nsfw),
        # PoseWear /t/ thumbs now 404 — prefer medium/full.
        "thumb": row.get("m") or row.get("i") or row.get("t") or "",
        "image": row.get("i") or row.get("m") or row.get("t") or "",
        "original": row.get("o") or "",
        "license": "regeneratable",
        "attribution": "Imported structure from PoseWear / AI Costume Gallery; may be regenerated.",
    }


def normalize_posewear_portrait(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": f"portrait:{row.get('id')}",
        "sourceId": row.get("id"),
        "kind": "portrait",
        "title": row.get("ti") or row.get("no") or row.get("id"),
        "titleEn": row.get("en") or "",
        "prompt": row.get("en") or "",
        "promptZh": row.get("zh") or "",
        "category": row.get("sec") or "",
        "tags": [x for x in [row.get("sec"), row.get("len"), row.get("st")] if x],
        "nsfw": False,
        # PoseWear /t/ thumbs now 404 — prefer medium.
        "thumb": row.get("m") or row.get("i") or row.get("t") or "",
        "image": row.get("m") or row.get("i") or row.get("t") or "",
        "original": row.get("o") or "",
        "width": row.get("w"),
        "height": row.get("h"),
        "license": "CC0",
        "attribution": "AI Portrait Gallery (@agi_aibusi), CC0 1.0",
    }


def attach_local_urls(item: dict[str, Any]) -> dict[str, Any]:
    """Rewrite thumb/image to Studio media URLs when local files exist (done at import)."""
    out = dict(item)
    kind = str(out.get("kind") or "")
    iid = str(out.get("sourceId") or out.get("id") or "")
    local_thumb = out.get("localThumb")
    local_image = out.get("localImage")
    if local_thumb:
        out["thumbUrl"] = f"/api/platform/refs/media/{kind}/{_safe_seg(iid)}/{Path(str(local_thumb)).name}"
    if local_image:
        out["imageUrl"] = f"/api/platform/refs/media/{kind}/{_safe_seg(iid)}/{Path(str(local_image)).name}"
    # Fallback: still expose remote source for progressive import
    if not out.get("thumbUrl") and out.get("thumb"):
        out["thumbUrl"] = out.get("remoteThumb") or ""
    if not out.get("imageUrl") and out.get("image"):
        out["imageUrl"] = out.get("remoteImage") or out.get("thumbUrl") or ""
    return out


POSEWEAR_BASE = "https://posewear.pages.dev"
POSEWEAR_JSON = {
    "pose": "/assets/poses.2383bf449f.json",
    "costume": "/assets/costumes.2cee954fb7.json",
    "portrait": "/assets/portraits.0b8834f90f.json",
}


def prefer_live_rel(rel: str) -> str:
    """PoseWear retired many ``*/t/`` thumbs (HTTP 404). Prefer still-live paths.

    - poses: ``p/t/…`` → ``p/i/…``
    - portraits: ``r/t/…`` → ``r/m/…``
    - costumes: ``c/t/…`` → ``c/m/…``
    """
    rel = str(rel or "").lstrip("/")
    if not rel or "/t/" not in rel:
        return rel
    if rel.startswith("p/"):
        return rel.replace("/t/", "/i/", 1)
    if rel.startswith("r/"):
        return rel.replace("/t/", "/m/", 1)
    if rel.startswith("c/"):
        return rel.replace("/t/", "/m/", 1)
    return rel.replace("/t/", "/m/", 1)


def remote_url(rel: str, base: str = POSEWEAR_BASE) -> str:
    raw = str(rel or "").strip()
    if not raw:
        return ""
    if raw.startswith("http://") or raw.startswith("https://"):
        # Rewrite absolute PoseWear /t/ URLs that now 404.
        marker = "posewear.pages.dev/"
        if marker in raw and "/t/" in raw:
            path = raw.split(marker, 1)[-1].split("?", 1)[0]
            return remote_url(prefer_live_rel(path), base)
        return raw
    return f"{base.rstrip('/')}/{prefer_live_rel(raw.lstrip('/'))}"


def with_remote_urls(
    item: dict[str, Any],
    base: str = POSEWEAR_BASE,
    *,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    out = dict(item)
    thumb = out.get("thumb") or ""
    image = out.get("image") or thumb
    # Prefer medium/full over retired thumb field when present on the row.
    if not image and out.get("original"):
        image = out.get("original")
    out["remoteThumb"] = remote_url(thumb, base)
    out["remoteImage"] = remote_url(image, base) or out["remoteThumb"]
    fallbacks = [u for u in (out["remoteThumb"], out["remoteImage"]) if u]
    out["thumbFallbacks"] = fallbacks

    kind = str(out.get("kind") or "")
    iid = str(out.get("sourceId") or "")
    local_ok = False
    if out.get("localThumb") and projects_root is not None:
        if local_media_path(projects_root, kind, iid, str(out["localThumb"])) is not None:
            out["thumbUrl"] = (
                f"/api/platform/refs/media/{kind}/{_safe_seg(iid)}/{Path(str(out['localThumb'])).name}"
            )
            local_ok = True
    if not local_ok:
        # Do not advertise missing local paths (404 in the browser).
        out["thumbUrl"] = out["remoteThumb"]

    if out.get("localImage") and projects_root is not None:
        if local_media_path(projects_root, kind, iid, str(out["localImage"])) is not None:
            out["imageUrl"] = (
                f"/api/platform/refs/media/{kind}/{_safe_seg(iid)}/{Path(str(out['localImage'])).name}"
            )
        else:
            out["imageUrl"] = out["remoteImage"] or out["thumbUrl"]
    else:
        out["imageUrl"] = out["remoteImage"] or out["thumbUrl"]

    angles = []
    for a in out.get("angles") or []:
        if not isinstance(a, dict):
            continue
        aa = dict(a)
        aa["thumbUrl"] = remote_url(aa.get("thumb") or aa.get("image") or "", base)
        aa["imageUrl"] = remote_url(aa.get("image") or aa.get("thumb") or "", base)
        aa["thumbFallbacks"] = [u for u in (aa["thumbUrl"], aa["imageUrl"]) if u]
        angles.append(aa)
    if angles:
        out["angles"] = angles
    return out


def public_item(item: dict[str, Any], projects_root: Path | None = None) -> dict[str, Any]:
    return with_remote_urls(dict(item), projects_root=projects_root)


def prompt_for_item(item: dict[str, Any], *, lang: str = "en") -> str:
    if lang.startswith("zh"):
        return str(item.get("promptZh") or item.get("prompt") or item.get("title") or "").strip()
    return str(item.get("prompt") or item.get("promptZh") or item.get("titleEn") or item.get("title") or "").strip()


def bundled_seed_path() -> Path:
    return Path(__file__).resolve().parent / "data" / "refs_catalog.json"


def ensure_catalog_seeded(projects_root: Path, *, force: bool = False) -> dict[str, Any]:
    """Load catalog; if empty, copy bundled seed or leave empty for live seed."""
    cat = load_catalog(projects_root)
    items = cat.get("items") if isinstance(cat.get("items"), list) else []
    if items and not force:
        return cat
    seed = bundled_seed_path()
    if seed.is_file():
        try:
            data = json.loads(seed.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list) and data["items"]:
                save_catalog(projects_root, data)
                return load_catalog(projects_root)
        except Exception as exc:  # noqa: BLE001
            logger.warning("bundled refs seed failed: %s", exc)
    return cat


def fetch_url_bytes(url: str, *, timeout: float = 60) -> bytes:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "OpenMontageRefs/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def seed_from_posewear(
    projects_root: Path,
    *,
    kinds: list[str] | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Pull PoseWear JSON into the local catalog (metadata + remote URLs)."""
    imported = 0
    errors: list[str] = []
    for kind in kinds or list(KINDS):
        path = POSEWEAR_JSON.get(kind)
        if not path:
            continue
        try:
            raw = fetch_url_bytes(remote_url(path), timeout=120)
            rows = json.loads(raw.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{kind}: {exc}")
            continue
        if not isinstance(rows, list):
            errors.append(f"{kind}: not a list")
            continue
        if limit is not None:
            rows = rows[: max(0, int(limit))]
        norm = {
            "pose": normalize_posewear_pose,
            "costume": normalize_posewear_costume,
            "portrait": normalize_posewear_portrait,
        }[kind]
        items = [with_remote_urls(norm(r)) for r in rows if isinstance(r, dict)]
        upsert_items(projects_root, items, source="posewear.pages.dev")
        imported += len(items)
    cat = load_catalog(projects_root)
    return {"imported": imported, "stats": cat.get("stats") or {}, "errors": errors, "catalog": cat}


def auto_seed_if_empty(projects_root: Path) -> dict[str, Any] | None:
    """Best-effort first-boot seed: bundled file, else live PoseWear metadata."""
    global _seed_attempted
    cat = load_catalog(projects_root)
    if cat.get("items"):
        return None
    with _seed_lock:
        if _seed_attempted:
            return None
        _seed_attempted = True
        cat = ensure_catalog_seeded(projects_root)
        if cat.get("items"):
            return {"via": "bundled", "stats": cat.get("stats") or {}}
        try:
            result = seed_from_posewear(projects_root)
            return {"via": "posewear", **{k: result[k] for k in ("imported", "stats", "errors")}}
        except Exception as exc:  # noqa: BLE001
            logger.warning("auto seed posewear failed: %s", exc)
            return {"via": "failed", "error": str(exc)}


def mirror_thumbs(
    projects_root: Path,
    *,
    kinds: list[str] | None = None,
    limit: int | None = None,
    sleep: float = 0.02,
    only_missing: bool = True,
) -> dict[str, Any]:
    """Download remote thumbs into local media + optional MinIO."""
    cat = load_catalog(projects_root)
    items = [x for x in (cat.get("items") or []) if isinstance(x, dict)]
    if kinds:
        want = set(kinds)
        items = [x for x in items if str(x.get("kind") or "") in want]
    downloaded = 0
    skipped = 0
    failed = 0
    touched: list[dict[str, Any]] = []
    for it in items:
        if limit is not None and downloaded >= limit:
            break
        if only_missing and it.get("localThumb"):
            # Skip only when the mirrored file still exists on disk.
            kind0 = str(it.get("kind") or "")
            sid0 = str(it.get("sourceId") or it.get("id") or "")
            if local_media_path(projects_root, kind0, sid0, str(it["localThumb"])) is not None:
                skipped += 1
                continue
        rel = prefer_live_rel(str(it.get("thumb") or it.get("image") or ""))
        url = remote_url(rel) or remote_url(str(it.get("remoteThumb") or ""))
        if not url:
            skipped += 1
            continue
        try:
            data = fetch_url_bytes(url, timeout=60)
            fname = Path(str(rel or url)).name or f"{it.get('sourceId') or 'x'}.webp"
            kind = str(it.get("kind") or "pose")
            sid = str(it.get("sourceId") or it.get("id") or "x")
            ctype = "image/webp"
            if fname.lower().endswith(".png"):
                ctype = "image/png"
            elif fname.lower().endswith((".jpg", ".jpeg")):
                ctype = "image/jpeg"
            stored = store_media_file(
                projects_root,
                kind=kind,
                item_id=sid,
                filename=fname,
                data=data,
                content_type=ctype,
            )
            it["localThumb"] = fname
            it["thumbUrl"] = stored["url"]
            if stored.get("publicUrl"):
                it["publicThumb"] = stored["publicUrl"]
            touched.append(it)
            downloaded += 1
            if sleep:
                time.sleep(sleep)
        except Exception:  # noqa: BLE001
            failed += 1
    if touched:
        upsert_items(projects_root, touched, source=str(cat.get("source") or "posewear.pages.dev"))
    return {
        "downloaded": downloaded,
        "skipped": skipped,
        "failed": failed,
        "stats": load_catalog(projects_root).get("stats") or {},
    }


def regenerate_item(
    projects_root: Path,
    item_id: str,
    *,
    ratio: str = "3:4",
) -> dict[str, Any]:
    """Regenerate a regeneratable ref image via Studio image backend."""
    item = get_item(projects_root, item_id)
    if not item:
        for it in load_catalog(projects_root).get("items") or []:
            if str((it or {}).get("id") or "") == item_id or str((it or {}).get("sourceId") or "") == item_id:
                item = it
                break
    if not item:
        raise FileNotFoundError("ref not found")
    prompt = prompt_for_item(item, lang="en")
    if not prompt:
        raise ValueError("ref has no prompt to regenerate from")
    kind = str(item.get("kind") or "pose")
    sid = str(item.get("sourceId") or item.get("id") or "x")
    out_dir = media_dir(projects_root, kind, sid)
    out_path = out_dir / "regen.png"
    from providers.image_factory import generate_image

    generate_image(prompt=prompt, ratio=ratio, out_path=out_path)
    data = out_path.read_bytes()
    stored = store_media_file(
        projects_root,
        kind=kind,
        item_id=sid,
        filename="regen.png",
        data=data,
        content_type="image/png",
    )
    item = dict(item)
    item["localThumb"] = "regen.png"
    item["localImage"] = "regen.png"
    item["thumbUrl"] = stored["url"]
    item["imageUrl"] = stored["url"]
    item["regeneratedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    item["license"] = "studio-regenerated"
    item["attribution"] = "Regenerated by OpenMontage Studio image backend"
    upsert_items(projects_root, [item], source=str(load_catalog(projects_root).get("source") or ""))
    return public_item(get_item(projects_root, str(item["id"])) or item)

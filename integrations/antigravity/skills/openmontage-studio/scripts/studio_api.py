#!/usr/bin/env python3
"""Small stdlib client for a self-hosted OpenMontage Drama Studio HTTP API.

Config (environment):
  OPENMONTAGE_STUDIO_URL    base URL of YOUR Studio instance (default http://127.0.0.1:8787)
  OPENMONTAGE_STUDIO_TOKEN  optional Bearer token (needed when STUDIO_AUTH_REQUIRED is on)

Commands that start generation call paid image/video APIs configured in that Studio
(e.g. Seedream / Seedance via Volcengine Ark, or fal). They refuse to run without --yes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def base_url() -> str:
    return (os.environ.get("OPENMONTAGE_STUDIO_URL") or "http://127.0.0.1:8787").rstrip("/")


def _headers(extra: dict | None = None) -> dict:
    h = {"Accept": "application/json"}
    token = (os.environ.get("OPENMONTAGE_STUDIO_TOKEN") or "").strip()
    if token:
        h["Authorization"] = f"Bearer {token}"
    h.update(extra or {})
    return h


def call(method: str, path: str, body: dict | None = None, timeout: int = 60) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = _headers({"Content-Type": "application/json"} if data is not None else None)
    req = urllib.request.Request(base_url() + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8") or "{}"
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:800]
        hint = ""
        if exc.code == 401:
            hint = " (login required: set OPENMONTAGE_STUDIO_TOKEN, or run Studio with STUDIO_AUTH_REQUIRED=false on a private machine)"
        sys.exit(f"HTTP {exc.code} {method} {path}: {detail}{hint}")
    except urllib.error.URLError as exc:
        sys.exit(f"Cannot reach {base_url()}: {exc.reason}. Is your Studio running?")
    return json.loads(raw)


def _q(value: str) -> str:
    return urllib.parse.quote(str(value), safe="")


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _need_yes(args) -> None:
    if not args.yes:
        sys.exit(
            "Refusing to start generation without --yes. This uses the paid image/video APIs "
            "configured in your Studio. Confirm with the user first, then re-run with --yes."
        )


def _job_summary(payload: dict) -> dict:
    job = payload.get("job") or {}
    bundle = payload.get("bundle") or {}
    shots = [s for s in (bundle.get("shots") or []) if not s.get("deletedAt")]
    export = job.get("exportPath") or job.get("seriesPath") or ""
    pid = payload.get("projectId") or (bundle.get("project") or {}).get("id")
    return {
        "projectId": pid,
        "status": job.get("status"),
        "step": job.get("step"),
        "steps": [f"{s.get('id')}: {s.get('status')}" for s in job.get("steps") or []],
        "error": job.get("error"),
        "shots": {
            "total": len(shots),
            "success": sum(1 for s in shots if s.get("status") == "success"),
            "generating": sum(1 for s in shots if s.get("status") == "generating"),
            "failed": sum(1 for s in shots if s.get("status") == "failed"),
        },
        "export": export,
        "exportUrl": f"{base_url()}/api/media/{pid}/{export}" if export and pid else "",
    }


def cmd_health(_args) -> None:
    _print(call("GET", "/api/health"))


def cmd_config(_args) -> None:
    cfg = call("GET", "/api/config")
    _print({"capabilities": cfg.get("capabilities") or {}, "defaults": cfg.get("defaults") or {}})


def cmd_projects(_args) -> None:
    items = call("GET", "/api/projects").get("projects") or []
    _print([{"id": p.get("id"), "title": p.get("title"), "updatedAt": p.get("updatedAt")} for p in items])


def cmd_produce(args) -> None:
    _need_yes(args)
    body = {
        "brief": args.brief,
        "title": args.title or "",
        "ratio": args.ratio,
        "episodeCount": args.episodes,
        "maxShots": args.max_shots,
        "resolution": args.resolution,
    }
    if args.model:
        body["model"] = args.model
    if args.genre:
        body["genre"] = args.genre
    _print(_job_summary(call("POST", "/api/auto-produce", body)))


def cmd_status(args) -> None:
    _print(_job_summary(call("GET", f"/api/projects/{_q(args.project)}/auto-produce")))


def cmd_pause(args) -> None:
    _print(_job_summary(call("POST", f"/api/projects/{_q(args.project)}/auto-produce", {"action": "pause"})))


def cmd_resume(args) -> None:
    _need_yes(args)
    _print(_job_summary(call("POST", f"/api/projects/{_q(args.project)}/auto-produce", {"resume": True})))


def cmd_shots(args) -> None:
    bundle = call("GET", f"/api/projects/{_q(args.project)}")
    shots = [s for s in (bundle.get("shots") or []) if not s.get("deletedAt")]
    _print(
        [
            {
                "id": s.get("id"),
                "episodeId": s.get("episodeId"),
                "order": s.get("shotOrder"),
                "status": s.get("status"),
                "error": s.get("error"),
                "takes": len(s.get("videos") or []),
                "prompt": (s.get("prompt") or "")[:160],
            }
            for s in shots
        ]
    )


def cmd_rerender(args) -> None:
    _need_yes(args)
    body = {"action": "video", "shotId": args.shot, "resolution": args.resolution}
    if args.model:
        body["model"] = args.model
    out = call("POST", f"/api/projects/{_q(args.project)}/storyboard", body)
    shot = out.get("shot") or {}
    _print({"shotId": shot.get("id"), "status": shot.get("status"), "error": shot.get("error")})


def cmd_download(args) -> None:
    rel = args.path.lstrip("/")
    url = f"{base_url()}/api/media/{_q(args.project)}/{urllib.parse.quote(rel)}"
    req = urllib.request.Request(url, headers=_headers())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            out.write_bytes(resp.read())
    except urllib.error.HTTPError as exc:
        sys.exit(f"HTTP {exc.code} downloading {rel}")
    print(f"saved {out} ({out.stat().st_size} bytes)")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("health").set_defaults(fn=cmd_health)
    sub.add_parser("config").set_defaults(fn=cmd_config)
    sub.add_parser("projects").set_defaults(fn=cmd_projects)

    pr = sub.add_parser("produce", help="one line or pasted script -> full short drama (paid)")
    pr.add_argument("--brief", required=True)
    pr.add_argument("--title")
    pr.add_argument("--ratio", default="9:16")
    pr.add_argument("--genre")
    pr.add_argument("--episodes", type=int, default=1)
    pr.add_argument("--max-shots", type=int, default=12)
    pr.add_argument("--resolution", default="720p")
    pr.add_argument("--model", help="video model id, e.g. seedance:<id> or fal:seedance-2.0")
    pr.add_argument("--yes", action="store_true", help="user confirmed paid generation")
    pr.set_defaults(fn=cmd_produce)

    for name, fn in (("status", cmd_status), ("pause", cmd_pause), ("shots", cmd_shots)):
        sp = sub.add_parser(name)
        sp.add_argument("project")
        sp.set_defaults(fn=fn)

    rs = sub.add_parser("resume", help="resume a paused/failed auto-produce job (paid)")
    rs.add_argument("project")
    rs.add_argument("--yes", action="store_true")
    rs.set_defaults(fn=cmd_resume)

    rr = sub.add_parser("rerender", help="re-render one shot as a new take (paid)")
    rr.add_argument("project")
    rr.add_argument("shot")
    rr.add_argument("--resolution", default="720p")
    rr.add_argument("--model")
    rr.add_argument("--yes", action="store_true")
    rr.set_defaults(fn=cmd_rerender)

    dl = sub.add_parser("download", help="download a media file, e.g. the exported mp4")
    dl.add_argument("project")
    dl.add_argument("path", help="relative media path, e.g. media/exports/<file>.mp4")
    dl.add_argument("out")
    dl.set_defaults(fn=cmd_download)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()

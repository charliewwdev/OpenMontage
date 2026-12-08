"""Per-visitor daily generation quota for hosted Studio.

Replaces the old "star the repo before you can generate" gate. A visitor is
identified by their signed-in user id; when the id is missing or is the shared
local Demo id, the client IP is used instead.

Only image and video generation are counted. Text (LLM) and TTS calls are not.

Enabled when either of these is set:
  * ``STUDIO_VISITOR_DAILY_QUOTA`` (explicit), or
  * the legacy ``STUDIO_REQUIRE_GITHUB_STAR`` flag (so an instance that used the
    star gate gets the quota instead, with no config change).
Self-hosted instances that set neither are not limited.

Optional env (all have safe defaults):
  * ``STUDIO_VISITOR_DAILY_QUOTA``        images + videos per visitor per UTC day (default 20, 0 = unlimited)
  * ``STUDIO_VISITOR_DAILY_VIDEO_QUOTA``  of which video shots (default 5, 0 = unlimited)

Counters live in Redis when ``REDIS_URL`` / ``STUDIO_REDIS_URL`` is configured
(shared by the API and the media worker), otherwise in process memory.
"""

from __future__ import annotations

import os
import threading
import time
from contextvars import ContextVar
from typing import Any

_client_ip: ContextVar[str] = ContextVar("om_client_ip", default="")
_mem: dict[str, int] = {}
_mem_lock = threading.Lock()
_SHARED_USER_IDS = {"", "demo"}
_TRUTHY_OFF = {"0", "false", "off", "no", ""}


def _env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        return default


def enabled() -> bool:
    if (os.environ.get("STUDIO_VISITOR_DAILY_QUOTA") or "").strip():
        return True
    legacy = (os.environ.get("STUDIO_REQUIRE_GITHUB_STAR") or "0").strip().lower()
    return legacy not in _TRUTHY_OFF


def limits() -> dict[str, int]:
    return {
        "total": _env_int("STUDIO_VISITOR_DAILY_QUOTA", 20),
        "video": _env_int("STUDIO_VISITOR_DAILY_VIDEO_QUOTA", 5),
    }


def set_client_ip(ip: str) -> None:
    _client_ip.set((ip or "").strip())


def client_ip_from_headers(headers: Any, fallback: str = "") -> str:
    """X-Real-IP (set by the reverse proxy) → right-most X-Forwarded-For → socket peer."""
    real = (headers.get("x-real-ip") or "").strip()
    if real:
        return real
    fwd = (headers.get("x-forwarded-for") or "").strip()
    if fwd:
        parts = [p.strip() for p in fwd.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return (fallback or "").strip()


def visitor_key() -> str:
    try:
        from auth_context import current_user_id

        uid = current_user_id()
    except Exception:
        uid = ""
    if uid and uid not in _SHARED_USER_IDS:
        return f"u:{uid}"
    ip = _client_ip.get()
    if ip:
        return f"ip:{ip}"
    if uid:
        return f"u:{uid}"
    return "anon"


def _day() -> str:
    return time.strftime("%Y%m%d", time.gmtime())


def _redis():
    try:
        import job_queue

        if job_queue.redis_enabled():
            return job_queue.get_redis()
    except Exception:
        return None
    return None


def _incr(key: str) -> int:
    r = _redis()
    if r is not None:
        try:
            n = int(r.incr(key))
            if n == 1:
                r.expire(key, 2 * 86400)
            return n
        except Exception:
            pass
    with _mem_lock:
        _mem[key] = _mem.get(key, 0) + 1
        return _mem[key]


def _decr(key: str) -> None:
    r = _redis()
    if r is not None:
        try:
            r.decr(key)
            return
        except Exception:
            pass
    with _mem_lock:
        _mem[key] = max(0, _mem.get(key, 0) - 1)


def consume(kind: str) -> None:
    """Count one image/video generation; raise when the visitor is over today's quota."""
    if kind not in {"image", "video"} or not enabled():
        return
    lim = limits()
    who = visitor_key()
    base = f"om:studio:quota:{_day()}:{who}"
    taken: list[str] = []

    def take(key: str, cap: int) -> bool:
        if cap <= 0:
            return True
        n = _incr(key)
        taken.append(key)
        return n <= cap

    ok = take(f"{base}:total", lim["total"])
    if ok and kind == "video":
        ok = take(f"{base}:video", lim["video"])
    if not ok:
        for key in taken:
            _decr(key)
        from github_star import GitHubStarError

        cap = lim["video"] if kind == "video" and lim["total"] else lim["total"]
        what = "视频镜头" if kind == "video" else "图片 / 视频"
        raise GitHubStarError(
            f"今天的{what}生成次数已用完（每位访客每天 {cap} 次，按 UTC 日重置）。自部署可以不受此限制。"
            f" / Daily limit reached: {cap} {'video shots' if kind == 'video' else 'image/video generations'}"
            " per visitor per UTC day. Self-hosted instances are not limited.",
            code="daily_quota_exceeded",
        )


def _reset_for_tests() -> None:
    with _mem_lock:
        _mem.clear()

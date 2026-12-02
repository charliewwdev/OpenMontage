"""Legacy GitHub Star gate helpers.

The "star before you can generate" gate is retired: ``required()`` always returns
False and ``assert_github_star_or_raise()`` now applies the per-visitor daily
generation quota from ``visitor_quota`` instead. The function name is kept so the
existing call sites do not change.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

_lock = threading.Lock()
_LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")


class GitHubStarError(RuntimeError):
    def __init__(self, message: str, *, code: str = "star_required"):
        super().__init__(message)
        self.code = code


def required() -> bool:
    # Star gate retired; STUDIO_REQUIRE_GITHUB_STAR now only switches on visitor_quota.
    return False


def star_repo() -> str:
    return (os.environ.get("GITHUB_STAR_REPO") or "charliewwdev/OpenMontage").strip().strip("/")


def star_url() -> str:
    return f"https://github.com/{star_repo()}"


def _projects_root() -> Path | None:
    try:
        import credits_store as cs

        root = getattr(cs, "_projects_root", None)
        return Path(root) if root else None
    except Exception:
        return None


def _pg_enabled() -> bool:
    try:
        import pg_backend as _pg

        return bool(_pg.enabled())
    except Exception:
        return False


def _normalize_login(login: str) -> str:
    text = (login or "").strip().lstrip("@")
    if not text or not _LOGIN_RE.match(text):
        raise GitHubStarError("GitHub 用户名无效", code="invalid_login")
    return text


def _binds_path(root: Path) -> Path:
    return Path(root) / ".github_star_binds.json"


def _load_binds(root: Path) -> dict[str, str]:
    if _pg_enabled():
        try:
            import pg_backend as _pg

            hit = _pg.load_kv("github_star_binds")
            if isinstance(hit, dict):
                return {
                    str(k).lower(): str(v)
                    for k, v in hit.items()
                    if isinstance(k, str) and isinstance(v, str) and k and v
                }
        except Exception:
            pass
    path = _binds_path(root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(k).lower(): str(v)
        for k, v in data.items()
        if isinstance(k, str) and isinstance(v, str) and k and v
    }


def _save_binds(root: Path, binds: dict[str, str]) -> None:
    if _pg_enabled():
        import pg_backend as _pg

        _pg.upsert_kv("github_star_binds", binds)
        return
    path = _binds_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(binds, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _user_star_record() -> dict[str, Any]:
    try:
        from credits_store import load_credits

        data = load_credits()
        raw = data.get("githubStar")
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_user_star(record: dict[str, Any]) -> dict[str, Any]:
    from credits_store import _save, load_credits

    data = load_credits()
    data["githubStar"] = record
    return _save(data)


def _check_starred(login: str) -> bool:
    owner_repo = star_repo()
    if "/" not in owner_repo:
        raise GitHubStarError("GITHUB_STAR_REPO 配置无效", code="misconfigured")
    owner, repo = owner_repo.split("/", 1)
    url = f"https://api.github.com/users/{login}/starred/{owner}/{repo}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "OpenMontage-DramaStudio/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, method="GET", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return int(resp.status) == 204 or 200 <= int(resp.status) < 300
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        if exc.code == 403:
            raise GitHubStarError("GitHub API 限额，请稍后重试或配置 GITHUB_TOKEN", code="github_rate_limit") from exc
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        raise GitHubStarError(f"GitHub API {exc.code}: {detail}", code="github_api_error") from exc
    except urllib.error.URLError as exc:
        raise GitHubStarError(f"无法连接 GitHub: {exc.reason}", code="github_unreachable") from exc


def status_for_current_user() -> dict[str, Any]:
    from auth_context import current_user_id

    uid = current_user_id()
    record = _user_star_record() if uid else {}
    login = str(record.get("login") or "").strip()
    repo = str(record.get("repo") or star_repo())
    verified = bool(login) and repo == star_repo() and bool(record.get("verifiedAt"))
    return {
        "required": required(),
        "verified": verified if required() else True,
        "login": login if verified else "",
        "repo": star_repo(),
        "starUrl": star_url(),
        "verifiedAt": int(record.get("verifiedAt") or 0) if verified else 0,
        "userId": uid or "",
    }


def is_verified() -> bool:
    if not required():
        return True
    return bool(status_for_current_user().get("verified"))


def verify_and_bind(login: str) -> dict[str, Any]:
    from auth_context import current_user_id

    uid = current_user_id()
    if not uid:
        raise GitHubStarError("请先登录后再验证 Star", code="login_required")
    norm = _normalize_login(login)
    root = _projects_root()
    if root is None:
        raise GitHubStarError("密钥存储未初始化", code="misconfigured")

    if not _check_starred(norm):
        raise GitHubStarError(
            f"未检测到 @{norm} 对 {star_repo()} 的 Star。请先打开仓库点 Star，再重试验证。",
            code="not_starred",
        )

    with _lock:
        binds = _load_binds(root)
        key = norm.lower()
        owner = binds.get(key) or ""
        if owner and owner != uid:
            raise GitHubStarError(
                f"GitHub 用户 @{norm} 已绑定其他账号，请使用你自己的 GitHub 用户名。",
                code="login_taken",
            )
        # Drop previous bind for this studio user if they re-verify under a new login
        for existing_login, existing_uid in list(binds.items()):
            if existing_uid == uid and existing_login != key:
                binds.pop(existing_login, None)
        binds[key] = uid
        _save_binds(root, binds)

    record = {
        "login": norm,
        "repo": star_repo(),
        "verifiedAt": int(time.time()),
    }
    _save_user_star(record)
    return status_for_current_user()


def _caller_kind(depth: int = 2) -> str:
    import sys

    try:
        mod = str(sys._getframe(depth).f_globals.get("__name__") or "")
    except Exception:
        return ""
    if mod.endswith("image_factory"):
        return "image"
    if mod.endswith("video_factory"):
        return "video"
    return ""


def assert_github_star_or_raise(kind: str | None = None) -> None:
    """Hosted generation check (name kept for existing call sites).

    No star is required any more. Image and video calls count toward the
    per-visitor daily quota; text and TTS calls pass through.
    """
    import visitor_quota

    visitor_quota.consume(kind or _caller_kind())


def attach_star_status(status: dict[str, Any]) -> dict[str, Any]:
    """Attach githubStar gate status; keys remain visible so users can BYOK before starring."""
    status = dict(status)
    status["githubStar"] = status_for_current_user()
    return status


def redact_keys_status(status: dict[str, Any]) -> dict[str, Any]:
    """Backward-compatible alias — no longer strips provider secrets."""
    return attach_star_status(status)


def list_public_starrers(*, limit: int = 200) -> dict[str, Any]:
    """Public roster of verified GitHub logins (no studio user ids / emails)."""
    root = _projects_root()
    binds = _load_binds(root) if root is not None else {}
    logins = sorted({str(k).strip() for k in binds.keys() if str(k).strip()}, key=str.lower)
    cap = max(1, min(int(limit or 200), 500))
    users = [
        {
            "login": login,
            "profileUrl": f"https://github.com/{login}",
            "avatarUrl": f"https://github.com/{login}.png?size=96",
        }
        for login in logins[:cap]
    ]
    return {
        "repo": star_repo(),
        "starUrl": star_url(),
        "total": len(logins),
        "users": users,
    }

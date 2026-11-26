"""Share assembled video to X via browser UI automation (no X Post / Tweet API).

Flow:
  1) One-time login → save Playwright storage_state under PROJECTS_ROOT
  2) Click share → open x.com/compose/post, attach mp4, fill text, click Post

Requires optional dependency: playwright (+ `playwright install chromium`).
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

_SESSION_NAME = ".x_browser_storage.json"
_LOCK = threading.Lock()
_login_proc: dict[str, Any] = {"running": False, "error": ""}


def session_path(projects_root: Path) -> Path:
    return Path(projects_root).resolve() / _SESSION_NAME


def playwright_available() -> bool:
    try:
        import playwright  # noqa: F401

        return True
    except Exception:
        return False


def status(projects_root: Path) -> dict[str, Any]:
    path = session_path(projects_root)
    ready = path.is_file() and path.stat().st_size > 50
    return {
        "playwright": playwright_available(),
        "sessionReady": ready,
        "sessionPath": str(path) if ready else "",
        "loginRunning": bool(_login_proc.get("running")),
        "loginError": str(_login_proc.get("error") or ""),
        "mode": "browser-ui",  # never uses X Post API
    }


def save_session_json(projects_root: Path, payload: dict[str, Any] | str) -> dict[str, Any]:
    """Persist a Playwright storage_state JSON (cookies + origins)."""
    if isinstance(payload, str):
        data = json.loads(payload)
    else:
        data = payload
    if not isinstance(data, dict) or not (data.get("cookies") or data.get("origins")):
        raise ValueError("无效的 X 会话文件（需要 Playwright storage_state JSON）")
    path = session_path(projects_root)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return status(projects_root)


def clear_session(projects_root: Path) -> dict[str, Any]:
    path = session_path(projects_root)
    if path.is_file():
        path.unlink()
    return status(projects_root)


def interactive_login(projects_root: Path, timeout_sec: int = 600) -> dict[str, Any]:
    """Open a headed Chromium window; user logs into X; session is saved.

    Only works where a display is available (local Mac/Linux desktop).
    On headless Coolify hosts, export storage_state locally and upload via API.
    """
    if not playwright_available():
        raise RuntimeError("未安装 playwright。请在 server 环境执行: pip install playwright && playwright install chromium")

    path = session_path(projects_root)
    with _LOCK:
        if _login_proc.get("running"):
            raise RuntimeError("已有登录窗口在进行中")
        _login_proc["running"] = True
        _login_proc["error"] = ""

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False, channel=None)
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()
            page.goto("https://x.com/i/flow/login", wait_until="domcontentloaded", timeout=60_000)
            deadline = time.time() + max(60, int(timeout_sec))
            while time.time() < deadline:
                time.sleep(1.5)
                url = page.url or ""
                # Logged-in home / compose / profile — not still on login flow.
                if "login" not in url and ("x.com" in url or "twitter.com" in url):
                    # Confirm cookie presence
                    cookies = context.cookies()
                    auth = [c for c in cookies if c.get("name") in {"auth_token", "ct0"}]
                    if auth:
                        break
            else:
                browser.close()
                raise RuntimeError("登录超时：请在打开的窗口完成 X 登录后重试")

            context.storage_state(path=str(path))
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            browser.close()
        return status(projects_root)
    except Exception as exc:
        _login_proc["error"] = str(exc)[:400]
        raise
    finally:
        _login_proc["running"] = False


def _fill_compose_text(page: Any, text: str) -> None:
    selectors = [
        '[data-testid="tweetTextarea_0"]',
        '[data-testid="tweetTextarea_1"]',
        'div[role="textbox"][contenteditable="true"]',
    ]
    box = None
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if loc.count() and loc.is_visible(timeout=2000):
                box = loc
                break
        except Exception:
            continue
    if box is None:
        raise RuntimeError("找不到 X 发帖输入框（页面结构可能已变）")
    box.click()
    box.fill("")
    box.type(text, delay=8)


def _attach_video(page: Any, video_path: Path) -> None:
    # Prefer hidden file input used by X compose.
    inputs = page.locator('input[type="file"]')
    n = inputs.count()
    if n == 0:
        # Click media button then retry
        for sel in (
            '[data-testid="fileInput"]',
            '[aria-label="Add photos or video"]',
            '[aria-label="添加照片或视频"]',
            'button[aria-label*="media" i]',
        ):
            try:
                btn = page.locator(sel).first
                if btn.count():
                    btn.click(timeout=2000)
                    break
            except Exception:
                continue
        inputs = page.locator('input[type="file"]')
        n = inputs.count()
    if n == 0:
        raise RuntimeError("找不到媒体上传入口")
    # Attach to the first file input that accepts video
    attached = False
    for i in range(n):
        inp = inputs.nth(i)
        try:
            accept = (inp.get_attribute("accept") or "").lower()
            if accept and "video" not in accept and "image" not in accept and "*/*" not in accept:
                continue
            inp.set_input_files(str(video_path))
            attached = True
            break
        except Exception:
            continue
    if not attached:
        inputs.first.set_input_files(str(video_path))

    # Wait until X finishes processing enough to enable Post (thumbnail / progress gone).
    page.wait_for_timeout(2500)
    for _ in range(90):  # up to ~3 min for long videos
        try:
            # Processing spinner / progress
            busy = page.locator('[role="progressbar"], [data-testid="videoComponent"] [aria-busy="true"]')
            if busy.count() == 0 or not busy.first.is_visible():
                # Media preview present
                preview = page.locator(
                    '[data-testid="attachments"], [data-testid="videoPlayer"], video, [data-testid="tweetPhoto"]'
                )
                if preview.count():
                    break
        except Exception:
            pass
        page.wait_for_timeout(2000)


def _click_post(page: Any) -> None:
    selectors = [
        '[data-testid="tweetButton"]',
        '[data-testid="tweetButtonInline"]',
        'button[data-testid="tweetButton"]:not([disabled])',
    ]
    btn = None
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if loc.count() and loc.is_enabled(timeout=3000):
                btn = loc
                break
        except Exception:
            continue
    if btn is None:
        # Fallback: button with Post / 发帖 text
        for label in ("Post", "发帖", "Post all"):
            loc = page.get_by_role("button", name=label)
            try:
                if loc.count() and loc.first.is_enabled(timeout=1000):
                    btn = loc.first
                    break
            except Exception:
                continue
    if btn is None:
        raise RuntimeError("找不到可点击的发帖按钮（视频可能仍在处理）")
    btn.click()


def post_video(
    projects_root: Path,
    *,
    video_path: Path,
    text: str,
    headless: bool = True,
    timeout_sec: int = 240,
) -> dict[str, Any]:
    """Post one video via x.com compose UI. Does not call X Post API."""
    if not playwright_available():
        raise RuntimeError("未安装 playwright。pip install playwright && playwright install chromium")
    state = session_path(projects_root)
    if not state.is_file():
        raise RuntimeError("尚未连接 X 账号：请在「模型配置」上传会话，或本机运行登录")
    video = Path(video_path).resolve()
    if not video.is_file():
        raise FileNotFoundError(f"成片不存在: {video}")
    body = (text or "").strip()
    if not body:
        raise ValueError("文案不能为空")
    if len(body) > 280:
        body = body[:277] + "…"

    from playwright.sync_api import sync_playwright

    with _LOCK:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=headless,
                args=["--disable-blink-features=AutomationControlled"],
            )
            context = browser.new_context(
                storage_state=str(state),
                viewport={"width": 1280, "height": 900},
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
                ),
            )
            page = context.new_page()
            page.set_default_timeout(max(30_000, int(timeout_sec) * 1000 // 4))
            try:
                page.goto("https://x.com/compose/post", wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
                if "login" in (page.url or "").lower():
                    raise RuntimeError("X 会话已失效，请重新登录并上传会话文件")
                _fill_compose_text(page, body)
                _attach_video(page, video)
                _click_post(page)
                # Wait for compose to close / toast / navigation
                page.wait_for_timeout(4000)
                final_url = page.url or ""
                # Refresh storage (cookies may rotate)
                try:
                    context.storage_state(path=str(state))
                except Exception:
                    pass
                return {
                    "ok": True,
                    "mode": "browser-ui",
                    "url": final_url,
                    "message": "已通过浏览器发帖页发布（未使用 X Post API）",
                }
            finally:
                browser.close()


def resolve_project_video(store: Any, project_id: str, output_url: str = "", output_path: str = "") -> Path:
    """Map API media URL / relative path → absolute file on disk."""
    pid = str(project_id or "").strip()
    if not pid:
        raise ValueError("缺少 projectId")
    rel = str(output_path or "").strip().lstrip("/")
    url = str(output_url or "").strip()
    if not rel and url:
        marker = f"/api/media/{pid}/"
        if marker in url:
            rel = url.split(marker, 1)[1].split("?", 1)[0]
        elif url.startswith("/api/media/"):
            # /api/media/{pid}/...
            parts = url.split("/api/media/", 1)[1].split("/", 1)
            if len(parts) == 2:
                rel = parts[1].split("?", 1)[0]
    if not rel:
        raise ValueError("缺少成片路径 outputPath / outputUrl")
    from urllib.parse import unquote

    rel = unquote(rel)
    if ".." in Path(rel).parts:
        raise ValueError("非法路径")
    path = store.ensure_media(pid, rel)
    if not path or not Path(path).is_file():
        raise FileNotFoundError("成片文件不存在，请先完成合片")
    return Path(path).resolve()


if __name__ == "__main__":
    import sys

    root = Path(os.environ.get("PROJECTS_ROOT") or Path(__file__).resolve().parents[1] / "projects")
    root.mkdir(parents=True, exist_ok=True)
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "login").strip()
    if cmd == "login":
        print("Opening X login… complete sign-in in the browser window.")
        print(interactive_login(root))
    elif cmd == "status":
        print(json.dumps(status(root), indent=2))
    else:
        print("Usage: python -m x_share_browser [login|status]")
        sys.exit(2)

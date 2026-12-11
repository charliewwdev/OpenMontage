"""fal.ai image + video provider for Drama Studio (paid, pay-as-you-go API).

One ``FAL_KEY`` unlocks Seedream (stills), Seedance and Kling (clips) through
fal's queue API (``https://queue.fal.run/<endpoint>``):

    POST   queue.fal.run/<endpoint>      -> {request_id, status_url, response_url}
    GET    <status_url>                  -> {status: IN_QUEUE | IN_PROGRESS | COMPLETED}
    GET    <response_url>                -> model output ({images: [...]} / {video: {...}})

Endpoint ids were checked against fal's model pages (``fal.ai/models/<id>/llms.txt``)
on 2026-12-03. A paid submission is never retried automatically: the job handle is
stored on the shot so a worker restart resumes polling instead of re-submitting.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

QUEUE_BASE = "https://queue.fal.run"
_QUEUE_HOST = "queue.fal.run"

# Stills. ``generate`` = text-to-image, ``edit`` = reference-guided (image_urls).
IMAGE_MODELS: dict[str, dict[str, Any]] = {
    "seedream-v5-pro": {
        "label": "Seedream 5.0 Pro · fal",
        "generate": "bytedance/seedream/v5/pro/text-to-image",
        "edit": "bytedance/seedream/v5/pro/edit",
        "maxRefs": 10,
    },
}
DEFAULT_IMAGE_MODEL = "seedream-v5-pro"

# Clips. ``family`` decides which request fields the endpoint accepts.
VIDEO_MODELS: dict[str, dict[str, Any]] = {
    "seedance-2.0": {
        "label": "Seedance 2.0 · fal",
        "family": "seedance",
        "text_to_video": "bytedance/seedance-2.0/text-to-video",
        "image_to_video": "bytedance/seedance-2.0/image-to-video",
        "reference_to_video": "bytedance/seedance-2.0/reference-to-video",
        "minDuration": 4,
        "maxDuration": 15,
        "resolutions": ["480p", "720p", "1080p"],
        "ratios": ["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"],
        "maxRefs": 9,
    },
    "kling-v3-standard": {
        "label": "Kling 3.0 Standard · fal",
        "family": "kling",
        "text_to_video": "fal-ai/kling-video/v3/standard/text-to-video",
        "image_to_video": "fal-ai/kling-video/v3/standard/image-to-video",
        "minDuration": 3,
        "maxDuration": 15,
        "resolutions": [],  # Kling v3 on fal has no resolution field
        "ratios": ["16:9", "9:16", "1:1"],
        "maxRefs": 1,
    },
}
DEFAULT_VIDEO_MODEL = "seedance-2.0"

# Same pixel budgets as the Ark Seedream path; all fit fal's 921,600–4,624,220 px window.
IMAGE_SIZES = {
    "16:9": (2848, 1600),
    "9:16": (1600, 2848),
    "4:3": (2304, 1728),
    "3:4": (1728, 2304),
    "1:1": (2048, 2048),
}

_FINAL_OK = {"completed", "succeeded", "success", "ok"}
_FINAL_BAD = {"failed", "error", "cancelled", "canceled"}


class FalError(RuntimeError):
    pass


def _secret(name: str, default: str = "") -> str:
    try:
        from settings_store import get_secret

        return (get_secret(name, default) or default or "").strip()
    except Exception:
        return (os.environ.get(name) or default or "").strip()


def fal_key() -> str:
    return _secret("FAL_KEY") or _secret("FAL_AI_API_KEY")


def configured() -> bool:
    return bool(fal_key())


def image_model_id() -> str:
    mid = _secret("FAL_IMAGE_MODEL") or DEFAULT_IMAGE_MODEL
    return mid if mid in IMAGE_MODELS else DEFAULT_IMAGE_MODEL


def video_model_id(requested: str = "") -> str:
    req = (requested or "").strip()
    if req.lower().startswith("fal:"):
        req = req.split(":", 1)[1]
    if req in VIDEO_MODELS:
        return req
    mid = _secret("FAL_VIDEO_MODEL") or DEFAULT_VIDEO_MODEL
    return mid if mid in VIDEO_MODELS else DEFAULT_VIDEO_MODEL


# ---------------------------------------------------------------- HTTP helpers


def _record(model: str, kind: str, ok: bool, t0: float, *, status: int = 200, error: str = "") -> None:
    try:
        from usage_store import record_usage

        record_usage(
            provider="fal",
            model=model,
            kind=kind,
            ok=ok,
            status=status,
            latency_ms=int((time.time() - t0) * 1000),
            error=error,
        )
    except Exception:
        pass


def _request(method: str, url: str, *, key: str, body: dict | None = None, timeout: int = 60) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Key {key}", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8") or "{}"
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise FalError(f"fal API 错误 ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise FalError(f"fal 网络错误: {exc.reason}") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise FalError(f"fal 返回了非 JSON 内容: {raw[:200]}") from exc


def _check_queue_url(url: str) -> str:
    parsed = urlparse(str(url or ""))
    if parsed.scheme != "https" or parsed.netloc != _QUEUE_HOST:
        raise FalError(f"fal 返回了异常的任务地址: {url!r}")
    return url


def submit(endpoint: str, payload: dict, *, key: str | None = None) -> dict:
    """Submit once. Returns a resumable job handle; never retried automatically."""
    key = key or fal_key()
    if not key:
        raise FalError("未配置 FAL_KEY（fal.ai/dashboard/keys）")
    raw = _request("POST", f"{QUEUE_BASE}/{endpoint}", key=key, body=payload)
    request_id = raw.get("request_id")
    if not request_id:
        raise FalError(f"fal 未返回 request_id: {str(raw)[:300]}")
    base = f"{QUEUE_BASE}/{endpoint}/requests/{request_id}"
    return {
        "endpoint": endpoint,
        "request_id": str(request_id),
        "status_url": _check_queue_url(raw.get("status_url") or f"{base}/status"),
        "response_url": _check_queue_url(raw.get("response_url") or base),
    }


def status(job: dict, *, key: str | None = None) -> dict:
    key = key or fal_key()
    return _request("GET", _check_queue_url(job["status_url"]), key=key)


def result(job: dict, *, key: str | None = None) -> dict:
    key = key or fal_key()
    return _request("GET", _check_queue_url(job["response_url"]), key=key, timeout=120)


def wait(
    job: dict,
    *,
    timeout: float = 900,
    interval: float = 5,
    key: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] | None = None,
) -> dict:
    """Poll ``status_url`` until COMPLETED, then return the model output."""
    key = key or fal_key()
    deadline = time.monotonic() + timeout
    while True:
        if should_stop is not None and should_stop():
            raise FalError("任务已取消")
        st = status(job, key=key)
        state = str(st.get("status") or "").lower()
        if state in _FINAL_OK:
            if st.get("error"):
                raise FalError(f"fal 任务失败: {st.get('error')}")
            return result(job, key=key)
        if state in _FINAL_BAD:
            raise FalError(f"fal 任务失败: {st.get('error') or state}")
        if time.monotonic() >= deadline:
            raise FalError(f"fal 任务仍在排队/生成（request_id={job.get('request_id')}），请稍后重试查询，勿重复提交")
        sleep(interval)


def _download(url: str, dest: Path, *, kind: str) -> Path:
    from media_qa import assert_media_ok

    parsed = urlparse(str(url or ""))
    dest.parent.mkdir(parents=True, exist_ok=True)
    if str(url).startswith("data:"):
        import base64

        head, body = str(url).split(",", 1)
        if ";base64" not in head:
            raise FalError("fal 返回的 data URI 不是 base64")
        dest.write_bytes(base64.b64decode(body))
    elif parsed.scheme == "https":
        with urllib.request.urlopen(url, timeout=300) as resp:
            dest.write_bytes(resp.read())
    else:
        raise FalError(f"fal 返回了非 HTTPS 媒体地址: {url!r}")
    assert_media_ok(dest, kind=kind, unlink_on_fail=True)
    return dest


def data_uri(path: Path) -> str:
    """fal accepts base64 data URIs for every *_url input."""
    import base64
    import mimetypes

    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(Path(path).read_bytes()).decode('ascii')}"


# --------------------------------------------------------------------- images


def build_image_request(
    *, prompt: str, ratio: str, model: str | None = None, reference_urls: list[str] | None = None
) -> tuple[str, dict]:
    spec = IMAGE_MODELS.get(model or image_model_id()) or IMAGE_MODELS[DEFAULT_IMAGE_MODEL]
    width, height = IMAGE_SIZES.get(ratio) or IMAGE_SIZES["9:16"]
    payload: dict[str, Any] = {
        "prompt": prompt,
        "image_size": {"width": width, "height": height},
        "num_images": 1,
        "output_format": "png",
    }
    refs = [u for u in (reference_urls or []) if u][: int(spec.get("maxRefs") or 1)]
    if refs:
        payload["image_urls"] = refs
        return spec["edit"], payload
    return spec["generate"], payload


def generate_image(
    *,
    prompt: str,
    ratio: str,
    out_path: Path,
    reference_path: Path | None = None,
    timeout: float = 600,
    sleep: Callable[[float], None] = time.sleep,
) -> Path:
    key = fal_key()
    if not key:
        raise FalError("未配置 FAL_KEY（fal.ai/dashboard/keys）")
    model = image_model_id()
    refs = [data_uri(reference_path)] if reference_path and Path(reference_path).is_file() else []
    endpoint, payload = build_image_request(prompt=prompt, ratio=ratio, model=model, reference_urls=refs)
    t0 = time.time()
    try:
        job = submit(endpoint, payload, key=key)
        out = wait(job, timeout=timeout, interval=2, key=key, sleep=sleep)
        images = out.get("images") or []
        first = next((x for x in images if isinstance(x, dict) and x.get("url")), None)
        if not first:
            raise FalError("fal 未返回图片")
        _download(first["url"], out_path, kind="image")
    except Exception as exc:
        _record(endpoint, "image", False, t0, error=str(exc)[:500])
        if isinstance(exc, FalError):
            raise
        raise FalError(f"fal 出图失败：{exc}") from exc
    _record(endpoint, "image", True, t0)
    return out_path


# --------------------------------------------------------------------- videos


def normalize_duration(model: str, duration: float | int) -> int:
    spec = VIDEO_MODELS.get(model) or VIDEO_MODELS[DEFAULT_VIDEO_MODEL]
    return max(int(spec["minDuration"]), min(int(spec["maxDuration"]), int(round(float(duration or 5)))))


def _video_ratio(spec: dict, ratio: str) -> str:
    ratios = spec.get("ratios") or []
    if ratio in ratios:
        return ratio
    try:
        w, h = (float(x) for x in str(ratio).split(":", 1))
        portrait = h > w
    except Exception:
        portrait = True
    return "9:16" if portrait else "16:9"


def refs_from_content(content: list[dict] | None) -> dict[str, list[str]]:
    """Split Studio's Ark-style ``content`` list into frame / reference image URLs."""
    out: dict[str, list[str]] = {"first_frame": [], "last_frame": [], "reference_image": []}
    for item in content or []:
        if not isinstance(item, dict) or item.get("type") != "image_url":
            continue
        url = ((item.get("image_url") or {}).get("url") or "").strip()
        if not url:
            continue
        role = str(item.get("role") or "reference_image")
        out.setdefault(role, []).append(url)
    return out


def build_video_request(
    *,
    model: str,
    prompt: str,
    ratio: str,
    resolution: str,
    duration: float | int,
    first_frame: str | None = None,
    last_frame: str | None = None,
    reference_urls: list[str] | None = None,
) -> tuple[str, dict]:
    """Map a Studio shot onto the matching fal endpoint + payload.

    - first (and optional last) frame -> image-to-video
    - entity reference stills -> Seedance reference-to-video (up to 9), or Kling
      image-to-video using the first still as the start frame (Studio's ComfyUI I2V rule)
    - nothing -> text-to-video
    """
    spec = VIDEO_MODELS.get(model)
    if not spec:
        raise FalError(f"未知的 fal 视频模型: {model}")
    family = spec["family"]
    refs = [u for u in (reference_urls or []) if u]
    payload: dict[str, Any] = {
        "prompt": prompt,
        "duration": str(normalize_duration(model, duration)),
    }
    if spec.get("resolutions"):
        res = resolution if resolution in spec["resolutions"] else "720p"
        payload["resolution"] = res
    payload["generate_audio"] = True

    start = first_frame or (refs[0] if refs and family == "kling" else None)
    if start:
        endpoint = spec["image_to_video"]
        payload["start_image_url" if family == "kling" else "image_url"] = start
        if last_frame:
            payload["end_image_url"] = last_frame
        if family == "seedance":
            payload["aspect_ratio"] = _video_ratio(spec, ratio)
        return endpoint, payload
    if refs and spec.get("reference_to_video"):
        payload["image_urls"] = refs[: int(spec.get("maxRefs") or 9)]
        payload["aspect_ratio"] = _video_ratio(spec, ratio)
        return spec["reference_to_video"], payload
    payload["aspect_ratio"] = _video_ratio(spec, ratio)
    return spec["text_to_video"], payload


def submit_video(
    *,
    model: str,
    prompt: str,
    ratio: str,
    resolution: str,
    duration: float | int,
    content: list[dict] | None = None,
) -> dict:
    key = fal_key()
    if not key:
        raise FalError("未配置 FAL_KEY（fal.ai/dashboard/keys）")
    mid = video_model_id(model)
    roles = refs_from_content(content)
    endpoint, payload = build_video_request(
        model=mid,
        prompt=prompt,
        ratio=ratio,
        resolution=resolution,
        duration=duration,
        first_frame=(roles.get("first_frame") or [None])[0],
        last_frame=(roles.get("last_frame") or [None])[0],
        reference_urls=roles.get("reference_image") or [],
    )
    t0 = time.time()
    try:
        job = submit(endpoint, payload, key=key)
    except Exception as exc:
        _record(endpoint, "video", False, t0, error=str(exc)[:500])
        raise
    _record(endpoint, "video", True, t0)
    job.update(model=mid, duration=payload["duration"], resolution=payload.get("resolution") or resolution)
    return job


def video_url(output: dict) -> str:
    video = output.get("video") or {}
    url = video.get("url") if isinstance(video, dict) else None
    if not url:
        raise FalError("fal 未返回视频")
    return str(url)


def download_video(url: str, dest: Path) -> Path:
    return _download(url, dest, kind="video")

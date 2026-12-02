"""fal.ai Studio provider: request mapping + queue flow with mocked HTTP (no paid calls)."""

from __future__ import annotations

import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STUDIO_SERVER = ROOT / "studio" / "server"
if str(STUDIO_SERVER) not in sys.path:
    sys.path.insert(0, str(STUDIO_SERVER))

from providers import fal  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 600
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2000


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in ("FAL_KEY", "FAL_AI_API_KEY", "FAL_IMAGE_MODEL", "FAL_VIDEO_MODEL", "STUDIO_IMAGE_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    # Read secrets from env only (no secrets store on disk in tests).
    monkeypatch.setattr(fal, "_secret", lambda name, default="": (__import__("os").environ.get(name) or default).strip())
    monkeypatch.setattr(fal, "_record", lambda *a, **k: None)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeFal:
    """Stands in for urllib.request.urlopen; records every request."""

    def __init__(self, *, output: dict, statuses: list[str] | None = None, media: bytes = PNG):
        self.calls: list[tuple[str, str, dict | None, dict]] = []
        self.output = output
        self.statuses = list(statuses or ["IN_QUEUE", "IN_PROGRESS", "COMPLETED"])
        self.media = media

    def __call__(self, req, timeout=None):
        url = req if isinstance(req, str) else req.full_url
        method = "GET" if isinstance(req, str) else req.get_method()
        headers = {} if isinstance(req, str) else dict(req.header_items())
        body = json.loads(req.data.decode()) if not isinstance(req, str) and req.data else None
        self.calls.append((method, url, body, headers))
        if url.startswith("https://queue.fal.run/") and method == "POST":
            endpoint = url[len("https://queue.fal.run/"):]
            base = f"https://queue.fal.run/{endpoint}/requests/req-123"
            return _Resp(json.dumps({"request_id": "req-123", "status_url": f"{base}/status", "response_url": base}).encode())
        if url.endswith("/status"):
            state = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
            return _Resp(json.dumps({"status": state}).encode())
        if "/requests/req-123" in url:
            return _Resp(json.dumps(self.output).encode())
        if url.startswith("https://v3b.fal.media/"):
            return _Resp(self.media)
        raise AssertionError(f"unexpected URL {url}")

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]


# ------------------------------------------------------------ request mapping


def test_image_request_text_to_image_uses_ratio_size():
    endpoint, payload = fal.build_image_request(prompt="雨夜街头", ratio="9:16")
    assert endpoint == "bytedance/seedream/v5/pro/text-to-image"
    assert payload["image_size"] == {"width": 1600, "height": 2848}
    assert "image_urls" not in payload
    w, h = payload["image_size"]["width"], payload["image_size"]["height"]
    assert 921_600 <= w * h <= 4_624_220


def test_image_request_with_reference_switches_to_edit():
    endpoint, payload = fal.build_image_request(prompt="p", ratio="16:9", reference_urls=["data:image/png;base64,AA"])
    assert endpoint == "bytedance/seedream/v5/pro/edit"
    assert payload["image_urls"] == ["data:image/png;base64,AA"]


def test_seedance_text_reference_and_frame_routes():
    ep, p = fal.build_video_request(model="seedance-2.0", prompt="p", ratio="9:16", resolution="720p", duration=20)
    assert ep == "bytedance/seedance-2.0/text-to-video"
    assert p["duration"] == "15" and p["aspect_ratio"] == "9:16" and p["resolution"] == "720p"

    refs = [f"https://x/{i}.png" for i in range(12)]
    ep, p = fal.build_video_request(
        model="seedance-2.0", prompt="p", ratio="9:16", resolution="1080p", duration=2, reference_urls=refs
    )
    assert ep == "bytedance/seedance-2.0/reference-to-video"
    assert len(p["image_urls"]) == 9 and p["duration"] == "4"

    ep, p = fal.build_video_request(
        model="seedance-2.0", prompt="p", ratio="9:16", resolution="720p", duration=5,
        first_frame="https://x/a.png", last_frame="https://x/b.png",
    )
    assert ep == "bytedance/seedance-2.0/image-to-video"
    assert p["image_url"] == "https://x/a.png" and p["end_image_url"] == "https://x/b.png"


def test_kling_uses_start_image_and_supported_ratio():
    ep, p = fal.build_video_request(
        model="kling-v3-standard", prompt="p", ratio="4:3", resolution="720p", duration=5,
        reference_urls=["https://x/hero.png"],
    )
    assert ep == "fal-ai/kling-video/v3/standard/image-to-video"
    assert p["start_image_url"] == "https://x/hero.png"
    assert "resolution" not in p and "image_url" not in p

    ep, p = fal.build_video_request(model="kling-v3-standard", prompt="p", ratio="4:3", resolution="720p", duration=5)
    assert ep == "fal-ai/kling-video/v3/standard/text-to-video"
    assert p["aspect_ratio"] == "16:9"


def test_refs_from_content_splits_roles():
    content = [
        {"type": "text", "text": "p"},
        {"type": "image_url", "image_url": {"url": "data:a"}, "role": "first_frame"},
        {"type": "image_url", "image_url": {"url": "data:b"}, "role": "last_frame"},
        {"type": "image_url", "image_url": {"url": "data:c"}, "role": "reference_image"},
    ]
    roles = fal.refs_from_content(content)
    assert roles["first_frame"] == ["data:a"] and roles["last_frame"] == ["data:b"]
    assert roles["reference_image"] == ["data:c"]


def test_video_model_id_parsing(monkeypatch):
    assert fal.video_model_id("fal:kling-v3-standard") == "kling-v3-standard"
    assert fal.video_model_id("") == "seedance-2.0"
    monkeypatch.setenv("FAL_VIDEO_MODEL", "kling-v3-standard")
    assert fal.video_model_id("unknown") == "kling-v3-standard"


# ------------------------------------------------------------------ queue flow


def test_generate_image_end_to_end(monkeypatch, tmp_path):
    monkeypatch.setenv("FAL_KEY", "test-key")
    fake = FakeFal(output={"images": [{"url": "https://v3b.fal.media/files/out.png"}]})
    monkeypatch.setattr(fal.urllib.request, "urlopen", fake)
    ref = tmp_path / "ref.png"
    ref.write_bytes(PNG)
    out = fal.generate_image(prompt="p", ratio="1:1", out_path=tmp_path / "o.png", reference_path=ref, sleep=lambda s: None)
    assert out.read_bytes() == PNG
    (method, url, body, headers) = fake.posts()[0]
    assert url == "https://queue.fal.run/bytedance/seedream/v5/pro/edit"
    assert headers.get("Authorization") == "Key test-key"
    assert body["image_urls"][0].startswith("data:image/png;base64,")
    assert len(fake.posts()) == 1


def test_generate_image_requires_key(tmp_path):
    with pytest.raises(fal.FalError, match="FAL_KEY"):
        fal.generate_image(prompt="p", ratio="1:1", out_path=tmp_path / "o.png")


def test_failed_job_raises_and_never_resubmits(monkeypatch, tmp_path):
    monkeypatch.setenv("FAL_KEY", "k")
    fake = FakeFal(output={}, statuses=["IN_QUEUE", "FAILED"])
    monkeypatch.setattr(fal.urllib.request, "urlopen", fake)
    with pytest.raises(fal.FalError, match="失败"):
        fal.generate_image(prompt="p", ratio="1:1", out_path=tmp_path / "o.png", sleep=lambda s: None)
    assert len(fake.posts()) == 1


def test_wait_timeout_keeps_job_resumable(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "k")
    fake = FakeFal(output={}, statuses=["IN_PROGRESS"])
    monkeypatch.setattr(fal.urllib.request, "urlopen", fake)
    job = fal.submit("bytedance/seedance-2.0/text-to-video", {"prompt": "p"})
    with pytest.raises(fal.FalError, match="勿重复提交"):
        fal.wait(job, timeout=0, interval=0, sleep=lambda s: None)
    assert len(fake.posts()) == 1


def test_http_error_is_reported(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "k")

    def boom(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"detail":"bad key"}'))

    monkeypatch.setattr(fal.urllib.request, "urlopen", boom)
    with pytest.raises(fal.FalError, match="401"):
        fal.submit("bytedance/seedance-2.0/text-to-video", {"prompt": "p"})


def test_rejects_foreign_job_urls():
    with pytest.raises(fal.FalError):
        fal.status({"status_url": "https://evil.example.com/status", "response_url": "x"}, key="k")


def test_submit_video_maps_content(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "k")
    fake = FakeFal(output={})
    monkeypatch.setattr(fal.urllib.request, "urlopen", fake)
    job = fal.submit_video(
        model="fal:seedance-2.0",
        prompt="p",
        ratio="9:16",
        resolution="720p",
        duration=6,
        content=[{"type": "image_url", "image_url": {"url": "data:x"}, "role": "reference_image"}],
    )
    assert job["request_id"] == "req-123" and job["model"] == "seedance-2.0"
    (_m, url, body, _h) = fake.posts()[0]
    assert url.endswith("bytedance/seedance-2.0/reference-to-video")
    assert body["image_urls"] == ["data:x"] and body["duration"] == "6"


# ----------------------------------------------------------- registry wiring


def test_backends_registered(monkeypatch):
    from providers.image_factory import IMAGE_BACKENDS
    from providers.video_factory import VIDEO_BACKENDS

    assert IMAGE_BACKENDS.get("fal") is not None
    assert VIDEO_BACKENDS.get("fal") is not None
    assert VIDEO_BACKENDS.get("fal").resolve_model("fal:kling-v3-standard") == "kling-v3-standard"


def test_fal_video_submit_persists_job_before_enqueue(monkeypatch):
    import job_queue
    from providers import video_factory

    monkeypatch.setenv("FAL_KEY", "k")
    fake = FakeFal(output={})
    monkeypatch.setattr(fal.urllib.request, "urlopen", fake)
    order: list[str] = []

    class Store:
        def save(self, state):
            order.append("save:" + str(state["shots"][0].get("providerTaskId")))

    monkeypatch.setattr(job_queue, "enqueue", lambda kind, payload: order.append(f"enqueue:{kind}"))
    shot = {"id": "s1"}
    state = {"shots": [shot]}
    video_factory.FalVideoBackend().submit(
        store=Store(), shot=shot, state=state,
        payload={"basePrompt": "p"}, content=[{"type": "text", "text": "p"}],
        model="fal:seedance-2.0", ratio="9:16", resolution="720p", duration=5,
    )
    assert order == ["save:req-123", "enqueue:shot_video"]
    assert shot["_falJob"]["status_url"].startswith("https://queue.fal.run/")


def test_run_fal_shot_saves_take(monkeypatch, tmp_path):
    import drama_service
    from providers import video_jobs

    monkeypatch.setenv("FAL_KEY", "k")
    fake = FakeFal(output={"video": {"url": "https://v3b.fal.media/files/out.mp4"}}, media=MP4)
    monkeypatch.setattr(fal.urllib.request, "urlopen", fake)
    monkeypatch.setattr(
        drama_service, "_judge_video_file",
        lambda dest, prompt, entities: {"pass": True, "score": 1, "qaPass": True, "skipped": False, "reason": ""},
    )
    job = fal.submit("bytedance/seedance-2.0/text-to-video", {"prompt": "p"})
    job.update(model="seedance-2.0", duration="5", resolution="720p")
    state = {"shots": [{"id": "s1", "status": "generating", "providerTaskId": "req-123", "_falJob": job, "prompt": "p"}]}

    class Store:
        def load(self, pid):
            return state

        def save(self, st):
            pass

        def _dir(self, pid):
            return tmp_path

        def persist_media(self, pid, rel):
            pass

    monkeypatch.setattr(fal, "wait", lambda j, **kw: fal.result(j))
    video_jobs.run_fal_shot(store=Store(), project_id="p1", shot_id="s1", model="seedance-2.0", resolution="720p")
    shot = state["shots"][0]
    assert shot["status"] == "success", shot.get("error")
    assert shot["videos"][0]["backend"] == "fal"
    assert (tmp_path / shot["videos"][0]["path"]).read_bytes() == MP4
    assert "_falJob" not in shot
    assert len(fake.posts()) == 1

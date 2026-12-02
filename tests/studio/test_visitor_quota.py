"""Per-visitor daily quota that replaced the GitHub star gate."""

from __future__ import annotations

import contextvars
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STUDIO_SERVER = ROOT / "studio" / "server"
if str(STUDIO_SERVER) not in sys.path:
    sys.path.insert(0, str(STUDIO_SERVER))

import github_star  # noqa: E402
import visitor_quota  # noqa: E402
from auth_context import set_current_user  # noqa: E402
from github_star import GitHubStarError  # noqa: E402


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for name in (
        "STUDIO_VISITOR_DAILY_QUOTA",
        "STUDIO_VISITOR_DAILY_VIDEO_QUOTA",
        "STUDIO_REQUIRE_GITHUB_STAR",
        "REDIS_URL",
        "STUDIO_REDIS_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    visitor_quota._reset_for_tests()
    yield
    visitor_quota._reset_for_tests()


def _run(fn):
    return contextvars.copy_context().run(fn)


def test_star_gate_is_retired_even_with_legacy_flag(monkeypatch):
    monkeypatch.setenv("STUDIO_REQUIRE_GITHUB_STAR", "1")
    assert github_star.required() is False

    def body():
        set_current_user(None)
        status = github_star.status_for_current_user()
        assert status["required"] is False
        assert status["verified"] is True
        # LLM / TTS style calls (no kind) never raise
        for _ in range(100):
            github_star.assert_github_star_or_raise()

    _run(body)


def test_self_hosted_default_is_unlimited():
    def body():
        set_current_user({"userId": "demo"})
        for _ in range(200):
            visitor_quota.consume("image")
            visitor_quota.consume("video")

    _run(body)


def test_legacy_flag_turns_on_default_quota(monkeypatch):
    monkeypatch.setenv("STUDIO_REQUIRE_GITHUB_STAR", "1")

    def body():
        visitor_quota.set_client_ip("203.0.113.7")
        set_current_user({"userId": "demo"})
        for _ in range(5):
            visitor_quota.consume("video")
        with pytest.raises(GitHubStarError) as exc:
            visitor_quota.consume("video")
        assert exc.value.code == "daily_quota_exceeded"
        # images still allowed up to the total (20 = 5 videos + 15 images)
        for _ in range(15):
            visitor_quota.consume("image")
        with pytest.raises(GitHubStarError):
            visitor_quota.consume("image")

    _run(body)


def test_demo_users_are_split_by_ip(monkeypatch):
    monkeypatch.setenv("STUDIO_VISITOR_DAILY_QUOTA", "2")

    def visitor(ip):
        def body():
            visitor_quota.set_client_ip(ip)
            set_current_user({"userId": "demo"})
            visitor_quota.consume("image")
            visitor_quota.consume("image")
            with pytest.raises(GitHubStarError):
                visitor_quota.consume("image")

        _run(body)

    visitor("198.51.100.1")
    visitor("198.51.100.2")  # a second visitor has their own allowance


def test_signed_in_user_keyed_by_user_id(monkeypatch):
    monkeypatch.setenv("STUDIO_VISITOR_DAILY_QUOTA", "1")

    def body():
        visitor_quota.set_client_ip("198.51.100.9")
        set_current_user({"userId": "u-123"})
        visitor_quota.consume("image")
        visitor_quota.set_client_ip("198.51.100.10")  # same account, new IP
        with pytest.raises(GitHubStarError):
            visitor_quota.consume("image")

    _run(body)


def test_zero_means_unlimited(monkeypatch):
    monkeypatch.setenv("STUDIO_VISITOR_DAILY_QUOTA", "0")
    monkeypatch.setenv("STUDIO_VISITOR_DAILY_VIDEO_QUOTA", "0")

    def body():
        set_current_user({"userId": "demo"})
        for _ in range(50):
            visitor_quota.consume("video")

    _run(body)


def test_rejected_call_is_not_counted(monkeypatch):
    monkeypatch.setenv("STUDIO_VISITOR_DAILY_QUOTA", "3")
    monkeypatch.setenv("STUDIO_VISITOR_DAILY_VIDEO_QUOTA", "1")

    def body():
        visitor_quota.set_client_ip("192.0.2.5")
        set_current_user(None)
        visitor_quota.consume("video")
        with pytest.raises(GitHubStarError):
            visitor_quota.consume("video")  # over video cap; must not eat the total
        visitor_quota.consume("image")
        visitor_quota.consume("image")
        with pytest.raises(GitHubStarError):
            visitor_quota.consume("image")

    _run(body)


def test_caller_kind_detection(monkeypatch):
    monkeypatch.setenv("STUDIO_VISITOR_DAILY_QUOTA", "1")
    calls = {}

    def fake_consume(kind):
        calls["kind"] = kind

    monkeypatch.setattr(visitor_quota, "consume", fake_consume)
    ns = {"__name__": "providers.image_factory", "g": github_star.assert_github_star_or_raise}
    exec("def call():\n    g()\n", ns)
    ns["call"]()
    assert calls["kind"] == "image"
    ns["__name__"] = "providers.video_factory"
    exec("def call():\n    g()\n", ns)
    ns["call"]()
    assert calls["kind"] == "video"
    ns["__name__"] = "providers.llm"
    exec("def call():\n    g()\n", ns)
    ns["call"]()
    assert calls["kind"] == ""


def test_client_ip_from_headers():
    assert visitor_quota.client_ip_from_headers({"x-real-ip": "1.2.3.4"}, "10.0.0.1") == "1.2.3.4"
    assert visitor_quota.client_ip_from_headers({"x-forwarded-for": "9.9.9.9, 5.6.7.8"}, "10.0.0.1") == "5.6.7.8"
    assert visitor_quota.client_ip_from_headers({}, "10.0.0.1") == "10.0.0.1"

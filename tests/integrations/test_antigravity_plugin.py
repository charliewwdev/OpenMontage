"""Antigravity plugin bundle: manifest + skill layout checks, helper CLI safety (offline)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "integrations" / "antigravity"
SCRIPT = PLUGIN / "skills" / "openmontage-studio" / "scripts" / "studio_api.py"
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def test_manifest_has_marketplace_fields():
    m = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
    for field in ("name", "displayName", "description", "version", "logo", "suggestedPrompts", "author"):
        assert m.get(field), field
    assert KEBAB.match(m["name"])
    assert len(m["suggestedPrompts"]) <= 3
    assert (PLUGIN / m["logo"]).is_file()
    assert (PLUGIN / "README.md").is_file()
    assert m["author"]["url"].startswith("https://")


def test_skill_names_match_folders():
    skills = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
    assert skills
    for path in skills:
        front = path.read_text(encoding="utf-8").split("---")[1]
        name = re.search(r"^name:\s*(\S+)", front, re.M).group(1)
        assert name == path.parent.name
        assert KEBAB.match(name)
        assert re.search(r"^description:", front, re.M)


def test_helper_refuses_paid_generation_without_yes():
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "produce", "--brief", "x"],
        capture_output=True,
        text=True,
        env={"OPENMONTAGE_STUDIO_URL": "http://127.0.0.1:9"},
    )
    assert out.returncode != 0
    assert "--yes" in (out.stderr + out.stdout)


def test_helper_is_executable():
    assert SCRIPT.stat().st_mode & 0o111

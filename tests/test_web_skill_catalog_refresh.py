"""Web UI: the tools toggle refreshes each room's skill catalog.

Ported from core's test_web_tool_toggle_refreshes_each_room
(tests/test_agent_skills_client_spec.py), pointed at uag-web's
routes_api, plus the sandboxed-server skip from core beeb94a.
"""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from uagent import core as core_module
from uagent.runtime import skills_catalog
from uag_web import routes_api


@pytest.fixture()
def home(tmp_path: Path, monkeypatch) -> Path:
    """An empty home directory, so user skill roots start empty."""
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("USERPROFILE", str(h))
    monkeypatch.delenv("UAGENT_SKILLS_DIRS", raising=False)
    return h


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    p = tmp_path / "project"
    p.mkdir()
    return p


def _write_skill(root: Path, dirname: str, frontmatter: str, body: str = "Body\n"):
    skill_dir = root / dirname
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\n{frontmatter}---\n\n{body}", encoding="utf-8"
    )
    return skill_dir


def _room_with_catalog(project: Path) -> SimpleNamespace:
    return SimpleNamespace(
        history=[
            {"role": "system", "content": "base"},
            skills_catalog.build_catalog_message(str(project)),
        ],
        base_dir=str(project),
        responses_state={"previous_response_id": "resp_1", "provider": "openai"},
    )


def test_web_tool_toggle_refreshes_each_room(
    home: Path, project: Path, monkeypatch
) -> None:
    monkeypatch.setenv("UAGENT_SKILLS_CATALOG", "1")
    monkeypatch.setattr(core_module, "tools_enabled", True, raising=False)
    _write_skill(home / ".agents" / "skills", "a", "name: a\ndescription: d\n")
    room = _room_with_catalog(project)
    manager = SimpleNamespace(
        rooms={"r": room}, rooms_lock=threading.Lock(), sandbox_enabled=False
    )
    monkeypatch.setattr(routes_api, "web_manager", manager)

    core_module.tools_enabled = False
    routes_api._refresh_room_skill_catalogs()
    assert not any(skills_catalog.is_catalog_message(m) for m in room.history)
    assert "previous_response_id" not in room.responses_state

    core_module.tools_enabled = True
    routes_api._refresh_room_skill_catalogs()
    assert skills_catalog.is_catalog_message(room.history[1])


def test_refresh_skips_rooms_on_a_sandboxed_web_server(
    home: Path, project: Path, monkeypatch
) -> None:
    monkeypatch.setenv("UAGENT_SKILLS_CATALOG", "1")
    monkeypatch.setattr(core_module, "tools_enabled", False, raising=False)
    _write_skill(home / ".agents" / "skills", "a", "name: a\ndescription: d\n")
    room = _room_with_catalog(project)
    history_before = list(room.history)
    manager = SimpleNamespace(
        rooms={"r": room}, rooms_lock=threading.Lock(), sandbox_enabled=True
    )
    monkeypatch.setattr(routes_api, "web_manager", manager)

    routes_api._refresh_room_skill_catalogs()
    # Sandboxed rooms never carry a catalog: nothing is dropped or
    # restored, and the Responses continuation is left alone.
    assert room.history == history_before
    assert room.responses_state.get("previous_response_id") == "resp_1"

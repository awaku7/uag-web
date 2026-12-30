"""Web UI: a user message is time-stamped before it is logged.

Core 0.8.47 stamps each user message with its sent time (and the break
since the previous turn) via ``stamp_user_time`` so the model can see
when the message was sent. The Web worker must do the same before
``core.log_message``; the stamp is gated by ``UAGENT_TIME_CONTEXT``
inside the core helper.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

from uagent.runtime.identity_context import IdentityContext, TurnContext
from uagent.runtime.session_store import SessionStore, project_id_from_path
from uagent.runtime.time_context import TIME_KEY
from uag_web import agent_worker
from uag_web.rooms import WebRoom


def _run_one_turn(monkeypatch, tmp_path):
    monkeypatch.setenv("UAGENT_PROVIDER", "offline-test")
    monkeypatch.setattr(agent_worker, "resolve_identity_mode", lambda: "local")
    monkeypatch.setattr(
        agent_worker.web_manager, "execution_profile", "local_trusted", raising=False
    )
    monkeypatch.setattr(
        agent_worker.web_manager, "sandbox_enabled", False, raising=False
    )

    logged: list[dict] = []
    with SessionStore(tmp_path / "sessions.sqlite3") as store:
        session = store.create_session(project="web", entry_point="web")
        core = SimpleNamespace(
            log_message=lambda message: logged.append(dict(message)),
            auto_pilot_active=False,
            interrupt_lock=threading.Lock(),
            interrupt_requested=False,
            status_busy=False,
            status_label="IDLE",
            _last_round_outcome={},
            session_store=store,
            session_id=session.session_id,
            _session_store_active_id=session.session_id,
        )
        monkeypatch.setattr(agent_worker, "core", core)
        monkeypatch.setattr(
            agent_worker.providers,
            "make_client",
            lambda _core: ("offline-test", object(), "test-model"),
        )

        def fake_run_llm_rounds(_provider, _client, _model, history, *, core, **_kw):
            history.append({"role": "assistant", "content": "done"})

        monkeypatch.setattr(
            agent_worker.llm_util, "run_llm_rounds", fake_run_llm_rounds
        )

        room = WebRoom("time-context")
        room.base_dir = str(tmp_path)
        room.history_initialized = True
        identity = IdentityContext(
            principal_id="local", authenticated=True, authn_kind="local"
        )
        turn = TurnContext(
            principal_id="local",
            room_id="time-context",
            project_id=project_id_from_path(str(tmp_path)),
            session_id=session.session_id,
            entry_point="web",
            authenticated=True,
            authn_kind="local",
            private_session=False,
        )
        agent_worker.run_agent_worker(
            room,
            "hello",
            turn_context=turn,
            identity_context=identity,
            project_path=str(tmp_path),
        )

    return [m for m in logged if m.get("role") == "user"]


def test_user_message_is_time_stamped_when_enabled(monkeypatch, tmp_path):
    monkeypatch.setenv("UAGENT_TIME_CONTEXT", "1")
    user_logs = _run_one_turn(monkeypatch, tmp_path)
    assert user_logs
    record = user_logs[0].get(TIME_KEY)
    assert isinstance(record, dict)
    assert record["at"]


def test_user_message_is_not_stamped_when_disabled(monkeypatch, tmp_path):
    monkeypatch.delenv("UAGENT_TIME_CONTEXT", raising=False)
    user_logs = _run_one_turn(monkeypatch, tmp_path)
    assert user_logs
    assert TIME_KEY not in user_logs[0]

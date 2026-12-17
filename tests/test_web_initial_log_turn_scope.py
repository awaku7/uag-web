"""Web UI: the initial user-message log runs under the turn's scope.

Message logging has identity-scoped side effects (a marker save queues
its notice under the current turn's scope), so the worker binds the
turn around the initial log, not only around the LLM rounds.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

from uagent.runtime.identity_context import (
    IdentityContext,
    TurnContext,
    get_current_turn_context,
)
from uagent.runtime.session_store import SessionStore, project_id_from_path
from uag_web import agent_worker
from uag_web.rooms import WebRoom


def test_initial_user_log_is_bound_to_the_turn(monkeypatch, tmp_path):
    monkeypatch.setenv("UAGENT_PROVIDER", "offline-test")
    monkeypatch.setattr(agent_worker, "resolve_identity_mode", lambda: "local")
    monkeypatch.setattr(
        agent_worker.web_manager, "execution_profile", "local_trusted", raising=False
    )
    monkeypatch.setattr(
        agent_worker.web_manager, "sandbox_enabled", False, raising=False
    )

    with SessionStore(tmp_path / "sessions.sqlite3") as store:
        session = store.create_session(project="web", entry_point="web")
        logged: list[tuple[dict, object]] = []
        core = SimpleNamespace(
            log_message=lambda message: logged.append(
                (dict(message), get_current_turn_context())
            ),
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

        room = WebRoom("log-scope")
        room.base_dir = str(tmp_path)
        room.history_initialized = True
        identity = IdentityContext(
            principal_id="local", authenticated=True, authn_kind="local"
        )
        turn = TurnContext(
            principal_id="local",
            room_id="log-scope",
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

    user_logs = [(m, t) for m, t in logged if m.get("role") == "user"]
    assert user_logs
    _message, bound_turn = user_logs[0]
    assert bound_turn is not None
    assert bound_turn.principal_id == "local"
    assert bound_turn.room_id == "log-scope"

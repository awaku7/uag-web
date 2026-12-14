"""Web UI: a document routed natively reaches the request on its turn only."""

from __future__ import annotations

import base64
import io
import threading
from types import SimpleNamespace

import pytest

from uagent import attachment_routing
from uagent.providers import llm_claude
from uag_web import agent_worker
from uag_web.rooms import WebRoom

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _pdf_bytes(pages: int = 2) -> bytes:
    pypdf = pytest.importorskip("pypdf")
    writer = pypdf.PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _serve_turn(
    monkeypatch,
    tmp_path,
    provider: str,
    *,
    filename: str = "20261211_report.pdf",
    mime: str = "application/pdf",
    data: bytes | None = None,
):
    monkeypatch.setenv("UAGENT_PROVIDER", provider)
    monkeypatch.setattr(agent_worker, "resolve_identity_mode", lambda: "local")
    monkeypatch.setattr(
        agent_worker.web_manager, "execution_profile", "local_trusted", raising=False
    )
    monkeypatch.setattr(
        agent_worker.web_manager, "sandbox_enabled", False, raising=False
    )
    core = SimpleNamespace(
        log_message=lambda message: None,
        auto_pilot_active=False,
        interrupt_lock=threading.Lock(),
        interrupt_requested=False,
        status_busy=False,
        status_label="IDLE",
        _last_round_outcome={},
    )
    monkeypatch.setattr(agent_worker, "core", core)
    monkeypatch.setattr(
        agent_worker.providers,
        "make_client",
        lambda _core: (provider, object(), "claude-opus-5-5"),
    )
    # The model check (llmcapa) is not what this test is about.
    monkeypatch.setattr(attachment_routing, "_model_supports", lambda *a: True)

    seen: list[list[dict]] = []
    seen_attachments: list[list[dict]] = []

    def fake_run_llm_rounds(_provider, _client, _model, history, *, core, **_kw):
        allowed = llm_claude._request_pdf_allowance(history)
        user = [m for m in history if m.get("role") == "user"][-1]
        seen.append(llm_claude._attachment_document_blocks(user, allowed))
        seen_attachments.append([dict(att) for att in user.get("attachments") or []])
        history.append({"role": "assistant", "content": "done"})

    monkeypatch.setattr(agent_worker.llm_util, "run_llm_rounds", fake_run_llm_rounds)

    room = WebRoom("native-pdf")
    room.base_dir = str(tmp_path)
    room.history_initialized = True
    path = tmp_path / filename
    path.write_bytes(_pdf_bytes() if data is None else data)
    attachments = [{"saved_path": str(path), "name": filename, "mime": mime}]
    agent_worker.run_agent_worker(room, "Summarize", attachments)
    return room, seen, seen_attachments


def test_a_routed_pdf_reaches_the_claude_request_on_its_turn(monkeypatch, tmp_path):
    room, seen, _seen_attachments = _serve_turn(monkeypatch, tmp_path, "claude")

    ((block,),) = seen
    assert block["type"] == "document"
    assert block["source"]["media_type"] == "application/pdf"
    # Not kept in the history for later turns.
    user = [m for m in room.history if m.get("role") == "user"][-1]
    assert "attachments" not in user


def test_a_routed_pdf_reaches_the_openai_request_on_its_turn(monkeypatch, tmp_path):
    room, _seen, seen_attachments = _serve_turn(monkeypatch, tmp_path, "openai")

    (att,) = seen_attachments[0]
    data, pages, media_type = attachment_routing.document_attachment_data(att)
    assert media_type == "application/pdf"
    assert pages == 2
    assert att["data_url"] == f"data:application/pdf;base64,{data}"
    # Not kept in the history for later turns.
    user = [m for m in room.history if m.get("role") == "user"][-1]
    assert "attachments" not in user


def test_an_office_document_reaches_the_openai_request_on_its_turn(
    monkeypatch, tmp_path
):
    # Office documents go natively only on OpenAI's Responses API; the
    # worker predicts the next round's transport when routing.
    monkeypatch.setattr(
        attachment_routing, "responses_transport", lambda prov, model: True
    )
    payload = b"PK\x03\x04" + b"fake-docx-content"
    room, _seen, seen_attachments = _serve_turn(
        monkeypatch,
        tmp_path,
        "openai",
        filename="20261214_plan.docx",
        mime=DOCX_MIME,
        data=payload,
    )

    (att,) = seen_attachments[0]
    encoded = base64.b64encode(payload).decode("ascii")
    # The data URL carries the document's own mime, not application/pdf.
    assert att["data_url"] == f"data:{DOCX_MIME};base64,{encoded}"
    assert "pages" not in att
    assert attachment_routing.document_attachment_data(att) == (
        encoded,
        None,
        DOCX_MIME,
    )
    # Not kept in the history for later turns.
    user = [m for m in room.history if m.get("role") == "user"][-1]
    assert "attachments" not in user


def test_a_provider_without_pdf_support_gets_no_document(monkeypatch, tmp_path):
    _room, seen, _seen_attachments = _serve_turn(monkeypatch, tmp_path, "azure")

    assert seen == [[]]

"""Ports of core's app-level guards (web_impl/app.py):

1. FastAPI's native telemetry stays off in the uag-web app. FastAPI 0.165's
   native telemetry raises TypeError on every request when an OpenTelemetry
   provider is configured and opentelemetry-api is 1.46+; uag configures its
   own OTEL providers, so the app is built with telemetry disabled via
   ``telemetry_off_kwargs()``.
2. ``.mjs`` static modules are served with a JavaScript MIME type even on
   Windows, whose MIME registry commonly maps ``.mjs`` to plain text;
   browsers reject module scripts served with that type.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from uag_web.app import app


def test_native_telemetry_is_off_on_the_web_app() -> None:
    config = getattr(app, "_telemetry", None)
    if config is None:
        return  # FastAPI version without native telemetry.
    assert config["tracing"] is False
    assert config["metrics"] is False
    assert config["logs"] is False
    assert config["operation_spans"] is False


def test_static_mjs_module_is_served_with_javascript_mime_type() -> None:
    response = TestClient(app).get("/static/command-picker.mjs")

    assert response.status_code == 200
    assert response.headers["content-type"].split(";", 1)[0] in {
        "application/javascript",
        "text/javascript",
    }

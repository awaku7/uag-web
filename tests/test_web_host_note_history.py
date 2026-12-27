"""Host notes stay hidden when history is rebuilt.

A turn can carry a host note (background exec completion notices)
ahead of the user's typed input.  Live, the worker strips the note
from the display copy and drops note-only messages entirely; the
stored message keeps a ``_host_note_prefix`` marker so the history
rebuild (reconnect snapshot / :load) hides it the same way instead
of showing the internal prompt as a user message.
"""

from uag_web.rooms import _rebuild_history_display_message

NOTE = "[Background exec abc123 finished] bash_exec: build — finished."


def test_rebuild_strips_host_note_prefix():
    message = {
        "role": "user",
        "content": f"{NOTE}\n\nplease check",
        "_host_note_prefix": NOTE,
    }
    out = _rebuild_history_display_message(message, "/tmp")
    assert out is not None
    assert out["content"] == "please check"
    assert "_host_note_prefix" not in out


def test_rebuild_drops_note_only_message():
    message = {"role": "user", "content": NOTE, "_host_note_prefix": NOTE}
    assert _rebuild_history_display_message(message, "/tmp") is None


def test_rebuild_keeps_plain_user_message():
    message = {"role": "user", "content": "hello"}
    out = _rebuild_history_display_message(message, "/tmp")
    assert out is not None
    assert out["content"] == "hello"


def test_rebuild_ignores_marker_on_non_user_roles():
    message = {
        "role": "assistant",
        "content": f"{NOTE}\n\nsummary",
        "_host_note_prefix": NOTE,
    }
    out = _rebuild_history_display_message(message, "/tmp")
    assert out is not None
    assert out["content"] == f"{NOTE}\n\nsummary"

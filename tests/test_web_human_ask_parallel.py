from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from uag_web import io
from uagent.i18n import (
    get_contextvar_locale,
    reset_contextvar_locale,
    set_contextvar_locale,
)
from uagent.runtime.identity_context import submit_with_current_context
from uag_web.rooms import (
    WebRoom,
    get_context_web_room,
    reset_context_web_room,
    set_context_web_room,
)


def test_web_human_ask_serializes_requests_within_one_room(monkeypatch):
    room = WebRoom("room-a")
    first_entered = threading.Event()
    second_entered = threading.Event()
    release_first = threading.Event()

    def fake_unlocked(current_room, args):
        assert current_room is room
        if args["message"] == "first":
            first_entered.set()
            assert release_first.wait(timeout=5)
            return "first-result"
        second_entered.set()
        return "second-result"

    monkeypatch.setattr(io, "_web_human_ask_unlocked", fake_unlocked)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(io.web_human_ask, room, {"message": "first"})
        assert first_entered.wait(timeout=5)

        second = executor.submit(io.web_human_ask, room, {"message": "second"})
        assert not second_entered.wait(timeout=0.2)

        release_first.set()
        assert first.result(timeout=5) == "first-result"
        assert second.result(timeout=5) == "second-result"
        assert second_entered.is_set()


def test_web_human_ask_keeps_different_rooms_parallel(monkeypatch):
    first_room = WebRoom("room-a")
    second_room = WebRoom("room-b")
    barrier = threading.Barrier(2)

    def fake_unlocked(room, args):
        barrier.wait(timeout=5)
        return f"{room.room_id}:{args['message']}"

    monkeypatch.setattr(io, "_web_human_ask_unlocked", fake_unlocked)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            io.web_human_ask,
            first_room,
            {"message": "first"},
        )
        second = executor.submit(
            io.web_human_ask,
            second_room,
            {"message": "second"},
        )

        assert first.result(timeout=5) == "room-a:first"
        assert second.result(timeout=5) == "room-b:second"


def test_web_human_ask_event_message_is_plain_question():
    # The browser confirmation dialog renders choices as buttons from
    # the structured list, so the event message (and the room state used
    # to restore the modal after reconnect) is the plain question; the
    # formatted list must not be duplicated inside it.
    import asyncio
    import json

    room = WebRoom("room-choices")
    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()
    room.loop = loop
    captured = {}

    async def fake_broadcast(payload, _connections=None):
        captured.update(payload)

    room.broadcast = fake_broadcast  # type: ignore[method-assign]
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                io.web_human_ask,
                room,
                {"message": "Pick one", "choices": ["Red", "Blue"]},
            )
            deadline = threading.Event()
            for _ in range(50):
                if captured:
                    break
                deadline.wait(0.1)
            assert captured.get("type") == "human_ask"
            assert captured["message"] == "Pick one"
            assert captured["choices"] == ["Red", "Blue"]
            assert room.human_ask_message == captured["message"]
            room.human_ask_result = "Red"
            room.human_ask_sync_event.set()
            result = json.loads(future.result(timeout=5))
            assert result["user_reply"] == "Red"
    finally:
        loop.call_soon_threadsafe(loop.stop)
        loop_thread.join(timeout=5)
        loop.close()


def test_parallel_context_propagates_web_room_and_locale():
    room = WebRoom("room-a")
    room.lang = "ja"
    room_token = set_context_web_room(room)
    locale_token = set_contextvar_locale(room.lang)
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = submit_with_current_context(
                executor,
                lambda: (
                    get_context_web_room().room_id,
                    get_contextvar_locale(),
                ),
            )
            assert future.result(timeout=5) == ("room-a", "ja")
    finally:
        reset_contextvar_locale(locale_token)
        reset_context_web_room(room_token)

"""Regression tests for pinned ZEN SDK checkouts and safe upgrades."""

from unittest.mock import Mock, call

import pytest

from scripts import setup_avatar


def test_version_pins_match_published_upstream_tags():
    assert setup_avatar.SOURCES["sdk"] == (
        "zen-lipsync",
        "v1.7.0",
        "ed588448a7fa69b45dfd3ca3969d4dc1e6137336",
    )
    assert setup_avatar.SOURCES["tts"] == (
        "zen-tts",
        "v1.4.0",
        "16b12ff6a3eec71ab0bcc7054b5901f5ff3b25cc",
    )
    assert setup_avatar.SOURCES["avatars"] == (
        "zen-lipsync-avatars",
        "v1.3.0",
        "9c9eebf4f54175a8e39dfd4837addd21b0799d38",
    )
    assert len(setup_avatar.MODELS) == 4


@pytest.mark.parametrize(
    ("name", "previous"),
    [
        ("sdk", "ebecdf09261ac137487d9b08d42e8aaeddb2ae98"),
        ("tts", "eda96c40f7d811406e1ff908120fa19b787dc53d"),
        ("tts", "34fc2288e682bc87a6fccaf8d158c5c0647adccc"),
        ("avatars", "577fb04aba6e3bf006b39670cf4fd6884ae62266"),
    ],
)
def test_existing_clean_previous_release_is_upgraded(
    monkeypatch, tmp_path, name, previous
):
    target = tmp_path / name
    target.mkdir()
    repo, tag, commit = setup_avatar.SOURCES[name]
    run = Mock()
    read = Mock(side_effect=[f"{previous}\n", "", f"{commit}\n"])
    monkeypatch.setattr(setup_avatar.subprocess, "run", run)
    monkeypatch.setattr(setup_avatar.subprocess, "check_output", read)

    setup_avatar.ensure_source(name, repo, tag, commit, target)

    assert run.call_args_list == [
        call(
            ["git", "fetch", "--depth", "1", "origin", f"refs/tags/{tag}"],
            cwd=target,
            check=True,
        ),
        call(["git", "checkout", "--detach", commit], cwd=target, check=True),
    ]


def test_existing_current_revision_needs_no_git_changes(monkeypatch, tmp_path):
    target = tmp_path / "tts"
    target.mkdir()
    repo, tag, commit = setup_avatar.SOURCES["tts"]
    run = Mock()
    read = Mock(side_effect=[f"{commit}\n", ""])
    monkeypatch.setattr(setup_avatar.subprocess, "run", run)
    monkeypatch.setattr(setup_avatar.subprocess, "check_output", read)

    setup_avatar.ensure_source("tts", repo, tag, commit, target)

    run.assert_not_called()


@pytest.mark.parametrize(
    ("name", "revision", "dirty"),
    [
        ("tts", setup_avatar.PREVIOUS_COMMITS["tts"][0], "modified files"),
        ("tts", "unknown-commit", ""),
        ("sdk", setup_avatar.PREVIOUS_COMMITS["tts"][0], ""),
    ],
)
def test_untrusted_or_modified_checkouts_are_not_overwritten(
    monkeypatch, tmp_path, name, revision, dirty
):
    target = tmp_path / name
    target.mkdir()
    repo, tag, commit = setup_avatar.SOURCES[name]
    run = Mock()
    read = Mock(side_effect=[f"{revision}\n", dirty])
    monkeypatch.setattr(setup_avatar.subprocess, "run", run)
    monkeypatch.setattr(setup_avatar.subprocess, "check_output", read)

    with pytest.raises(RuntimeError, match="Modified|Unexpected"):
        setup_avatar.ensure_source(name, repo, tag, commit, target)

    run.assert_not_called()


def test_new_checkout_uses_upstream_tag_and_verifies_commit(monkeypatch, tmp_path):
    target = tmp_path / "tts"
    repo, tag, commit = setup_avatar.SOURCES["tts"]
    run = Mock()
    read = Mock(side_effect=[f"{commit}\n", ""])
    monkeypatch.setattr(setup_avatar.subprocess, "run", run)
    monkeypatch.setattr(setup_avatar.subprocess, "check_output", read)

    setup_avatar.ensure_source("tts", repo, tag, commit, target)

    run.assert_called_once_with(
        [
            "git",
            "clone",
            "--depth",
            "1",
            "--branch",
            "v1.4.0",
            "https://github.com/zenryokukikai/zen-tts.git",
            str(target),
        ],
        check=True,
    )

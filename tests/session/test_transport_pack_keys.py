"""Fork (YS): WebUI transport keys must carry the same logical session facts
as their canonical twins.

Contract (docs/custom-features-ys-nanobot.md §7.10):

    websocket:hr_review:aambience:01  ≡  hr_review:aambience#01

Both parse to (channel=hr_review, name=aambience, index=1), resolve the
``hr_review`` channel prompt, and seed the sidebar title ``aambience``.
Ordinary WebUI chats (``websocket:chat1``) must be untouched.
"""

from __future__ import annotations

from pathlib import Path

from nanobot.session.manager import Session, metadata_title
from nanobot.session.pack import (
    has_pack_index,
    normalise_transport_key,
    parse_session_key,
    prompt_channel_for_key,
    title_for_key,
)

WS = "websocket:hr_review:aambience:01"
CAN = "hr_review:aambience#01"


def test_parse_session_key_accepts_transport_and_canonical():
    assert parse_session_key(WS) == parse_session_key(CAN)
    k = parse_session_key(WS)
    assert (k.channel, k.session_name, k.index) == ("hr_review", "aambience", 1)


def test_has_pack_index_transport_form():
    assert has_pack_index(WS) is True
    assert has_pack_index(CAN) is True
    assert has_pack_index("websocket:chat1") is False
    assert has_pack_index("cli:direct") is False


def test_normalise_transport_key():
    assert normalise_transport_key(WS) == CAN
    assert normalise_transport_key("websocket:assistant:qna:01") == "assistant:qna#01"
    # canonical and non-pack forms pass through unchanged
    assert normalise_transport_key(CAN) == CAN
    assert normalise_transport_key("websocket:chat1") == "websocket:chat1"
    assert normalise_transport_key("cli:direct") == "cli:direct"


def test_prompt_channel_for_key():
    assert prompt_channel_for_key(WS) == "hr_review"
    assert prompt_channel_for_key("websocket:engineer:jobs:01") == "engineer"
    # ordinary transport chats and classic keys are not pack transport keys
    assert prompt_channel_for_key("websocket:chat1") is None
    assert prompt_channel_for_key("cli:direct") is None
    assert prompt_channel_for_key(CAN) is None  # canonical already IS the channel key


def test_title_for_key():
    assert title_for_key(WS) == "aambience"
    assert title_for_key(CAN) == "aambience"
    assert title_for_key("websocket:chat1") is None
    assert title_for_key("cli:direct") is None
    assert title_for_key("plain-session") is None


def test_session_title_seeding():
    assert metadata_title(Session(key=WS).metadata) == "aambience"
    assert metadata_title(Session(key=CAN).metadata) == "aambience"
    assert "title" not in Session(key="websocket:chat1").metadata
    assert "title" not in Session(key="cli:direct").metadata


def test_explicit_title_is_not_overwritten():
    s = Session(key=WS, metadata={"title": "My override"})
    assert metadata_title(s.metadata) == "My override"


def test_channel_prompt_resolves_logical_channel(tmp_path: Path):
    from nanobot.agent.context import ContextBuilder

    prompts = tmp_path / "prompts" / "system_prompts"
    prompts.mkdir(parents=True)
    (prompts / "channel_hr_review.md").write_text("You are the HR reviewer.", encoding="utf-8")

    loaded = ContextBuilder._load_channel_prompt(prompt_channel_for_key(WS), tmp_path)
    assert "HR reviewer" in loaded
    # the raw transport channel would load nothing
    assert ContextBuilder._load_channel_prompt("websocket", tmp_path) == ""


def test_build_system_prompt_prefers_key_channel(tmp_path: Path):
    """A websocket-transport turn on a pack key still gets channel_hr_review.md."""
    from nanobot.agent.context import ContextBuilder

    prompts = tmp_path / "prompts" / "system_prompts"
    prompts.mkdir(parents=True)
    (prompts / "channel_hr_review.md").write_text("MARKER-HR-REVIEW", encoding="utf-8")
    (prompts / "channel_websocket.md").write_text("MARKER-WEBSOCKET", encoding="utf-8")

    cb = ContextBuilder(tmp_path, timezone="UTC")
    prompt = cb.build_system_prompt(
        channel="websocket", workspace=tmp_path, session_key=WS,
    )
    assert "MARKER-HR-REVIEW" in prompt
    assert "MARKER-WEBSOCKET" not in prompt
    # without a pack session_key, the turn channel keeps the old behaviour
    plain = cb.build_system_prompt(channel="websocket", workspace=tmp_path, session_key="websocket:chat1")
    assert "MARKER-WEBSOCKET" in plain

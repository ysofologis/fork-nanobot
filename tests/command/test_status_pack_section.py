"""Fork (YS): /status pack section for WebUI transport keys.

The pack block must render the *logical* identity for both key forms:

    hr_review:aambience#01              (canonical)
    websocket:hr_review:aambience:01    (native TUI transport form)

including the channel-prompt file state and the seeded title (§7.10).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from nanobot.bus.events import InboundMessage
from nanobot.command.builtin import cmd_status
from nanobot.command.results import message_text
from nanobot.session.manager import Session


async def _value(v):
    return v


def _mk_ctx(key: str, workspace: Path):
    session = Session(key=key)
    loop = SimpleNamespace(
        workspace=workspace,
        sessions=SimpleNamespace(
            state=SimpleNamespace(
                get=lambda k: _value(session),
                project_history=lambda k, fn: _value(None),
            ),
        ),
        runtime_for_session=lambda s: _value(
            SimpleNamespace(model="m", context_window_tokens=200_000),
        ),
        web_config=SimpleNamespace(search=SimpleNamespace(provider=None, api_key=None)),
        _active_tasks={},
        subagents=SimpleNamespace(get_running_count_by_session=lambda k: 0),
        _start_time=0,
    )
    msg = InboundMessage(
        channel="websocket", sender_id="u", chat_id="c", content="/status", metadata={},
    )
    ctx = SimpleNamespace(
        msg=msg, session=session, key=key, raw="/status", args="",
        runtime=None, is_user_turn=True, loop=loop,
    )
    return ctx


def _make_workspace(tmp_path: Path, *, with_prompt: bool) -> Path:
    if with_prompt:
        prompts = tmp_path / "prompts" / "system_prompts"
        prompts.mkdir(parents=True)
        (prompts / "channel_hr_review.md").write_text("HR reviewer persona.", encoding="utf-8")
    else:
        tmp_path.mkdir(parents=True, exist_ok=True)
    return tmp_path


def _status_text(ctx) -> str:
    return message_text(asyncio.run(cmd_status(ctx)))


def test_status_transport_key_pack_section(tmp_path):
    ws = _make_workspace(tmp_path / "ws", with_prompt=False)
    key = "websocket:hr_review:aambience:01"
    text = _status_text(_mk_ctx(key, ws))
    assert "📦 Session Pack" in text
    assert f"Key:        `{key}`" in text
    assert "Channel:    `hr_review`" in text   # logical channel, not `websocket`
    assert "Topic:      `aambience`" in text
    assert "Package #:  1" in text
    assert "Prompt:     `channel_hr_review.md` (missing)" in text


def test_status_canonical_key_pack_section(tmp_path):
    ws = _make_workspace(tmp_path / "ws", with_prompt=False)
    text = _status_text(_mk_ctx("hr_review:aambience#01", ws))
    assert "Channel:    `hr_review`" in text
    assert "Topic:      `aambience`" in text
    assert "Package #:  1" in text


def test_status_prompt_loaded_and_seeded_title(tmp_path):
    ws = _make_workspace(tmp_path / "ws", with_prompt=True)
    # Session.__post_init__ seeds metadata["title"] = "aambience" for pack keys.
    text = _status_text(_mk_ctx("websocket:hr_review:aambience:01", ws))
    assert "Prompt:     `channel_hr_review.md` (loaded)" in text
    assert "Title:      `aambience`" in text


def test_status_plain_websocket_chat_no_pack_section(tmp_path):
    ws = _make_workspace(tmp_path / "ws", with_prompt=False)
    text = _status_text(_mk_ctx("websocket:chat1", ws))
    assert "Session Pack" not in text

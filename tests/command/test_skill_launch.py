"""Fork (YS) F8: ``/skill <name> [instructions...]`` launches a skill turn.

Bare ``/skill`` remains the upstream listing command; the prefix form
expands into an agent turn that invokes the skill through the existing
``$skill-name`` explicit-invocation path (same content the model sees when
a user types ``$weather`` manually).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from agent.session_helpers import make_agent_loop

from nanobot.agent.loop import AgentLoop
from nanobot.agent.skills import SkillsLoader
from nanobot.bus.events import InboundMessage
from nanobot.bus.queue import MessageBus
from nanobot.command.application import register_builtin_commands
from nanobot.command.router import CommandContext, CommandExpansion, CommandRouter


def _router() -> CommandRouter:
    r = CommandRouter()
    register_builtin_commands(r)
    return r


def _ctx(loop: AgentLoop, raw: str) -> CommandContext:
    msg = InboundMessage(channel="cli", sender_id="user", chat_id="direct", content=raw)
    return CommandContext(
        msg=msg, session=None, key=msg.session_key, raw=raw,
        args=raw[len("/skill"):].strip() if raw != "/skill" else "",
        loop=loop, is_user_turn=True,
    )


def _write_skill(base: Path, name: str, *, description: str = "Do a thing") -> None:
    skill_dir = base / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n\nStep one.\n",
        encoding="utf-8",
    )


def _make_loop(tmp_path: Path) -> AgentLoop:
    from unittest.mock import AsyncMock, MagicMock

    provider = MagicMock(aclose=AsyncMock())
    provider.get_default_model.return_value = "test-model"
    provider.generation = MagicMock()
    provider.generation.max_tokens = 4096
    provider.generation.temperature = 0.1
    provider.generation.reasoning_effort = None
    from nanobot.config.schema import ModelPresetConfig

    loop = make_agent_loop(
        bus=MessageBus(), provider=provider, workspace=tmp_path, model="test-model",
        context_window_tokens=8000,
        model_presets={"default": ModelPresetConfig(
            model="test-model", max_tokens=4096, context_window_tokens=8000,
        )},
    )
    empty_builtin = tmp_path / "empty_builtin"
    empty_builtin.mkdir(exist_ok=True)
    loop.context.skills = SkillsLoader(tmp_path, builtin_skills_dir=empty_builtin)
    return loop


class TestSkillLaunchCommand:
    @pytest.mark.asyncio
    async def test_launch_expands_to_skill_reference(self, tmp_path: Path) -> None:
        _write_skill(tmp_path / "skills", "weather")
        loop = _make_loop(tmp_path)
        ctx = _ctx(loop, "/skill weather tomorrow")

        result = await _router().dispatch(ctx)

        assert isinstance(result, CommandExpansion)
        assert result.message.content == "$weather tomorrow"
        assert result.message.metadata["skill_launched"] == "weather"
        assert result.message.metadata["original_command"] == "/skill"
        assert result.message.metadata["original_content"] == "/skill weather tomorrow"
        # ctx.msg untouched: the raw command is what history persists.
        assert ctx.msg.content == "/skill weather tomorrow"

    @pytest.mark.asyncio
    async def test_launch_without_instructions(self, tmp_path: Path) -> None:
        _write_skill(tmp_path / "skills", "weather")
        loop = _make_loop(tmp_path)
        result = await _router().dispatch(_ctx(loop, "/skill weather"))
        assert isinstance(result, CommandExpansion)
        assert result.message.content == "$weather"

    @pytest.mark.asyncio
    async def test_unknown_skill_returns_error(self, tmp_path: Path) -> None:
        (tmp_path / "skills").mkdir()
        loop = _make_loop(tmp_path)
        result = await _router().dispatch(_ctx(loop, "/skill nope"))
        assert not isinstance(result, CommandExpansion)
        assert "No skill named `nope`" in result.content
        assert result.metadata["render_as"] == "text"

    @pytest.mark.asyncio
    async def test_unmet_requirements_reported(self, tmp_path: Path) -> None:
        skill_dir = tmp_path / "skills" / "needsbinary"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: needsbinary\ndescription: x\nmetadata: "
            "{nanobot: {requires: {bins: [definitely-not-a-real-binary-xyz]}}}\n---\n\nbody\n",
            encoding="utf-8",
        )
        loop = _make_loop(tmp_path)
        result = await _router().dispatch(_ctx(loop, "/skill needsbinary go"))
        assert not isinstance(result, CommandExpansion)
        assert "not available" in result.content
        assert "definitely-not-a-real-binary-xyz" in result.content

    @pytest.mark.asyncio
    async def test_no_args_listing_unchanged(self, tmp_path: Path) -> None:
        _write_skill(tmp_path / "skills", "weather")
        loop = _make_loop(tmp_path)
        msg = InboundMessage(channel="cli", sender_id="user", chat_id="direct", content="/skill")
        ctx = CommandContext(msg=msg, session=None, key=msg.session_key, raw="/skill", loop=loop)
        result = await _router().dispatch(ctx)
        assert not isinstance(result, CommandExpansion)  # upstream listing command
        from nanobot.command.results import message_text

        assert "weather" in message_text(result)

    @pytest.mark.asyncio
    async def test_non_user_turn_rejected(self, tmp_path: Path) -> None:
        _write_skill(tmp_path / "skills", "weather")
        loop = _make_loop(tmp_path)
        ctx = _ctx(loop, "/skill weather")
        ctx.is_user_turn = False
        result = await _router().dispatch(ctx)
        assert not isinstance(result, CommandExpansion)
        assert "user turn" in result.content

    def test_dispatchable_and_agent_turn_lifecycle(self) -> None:
        router = _router()
        assert router.is_dispatchable_command("/skill weather") is True
        from nanobot.command.application import builtin_command_starts_agent_turn

        assert builtin_command_starts_agent_turn("/skill") is False
        assert builtin_command_starts_agent_turn("/skill weather") is True

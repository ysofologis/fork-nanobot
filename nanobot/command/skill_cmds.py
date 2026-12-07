"""``/skill <name> [instructions...]`` — launch a skill as an agent turn.

Fork (YS) Feature 8. ``/skill`` with no arguments stays the upstream
listing command (``nanobot.command.builtin.cmd_skill``). With an argument,
the command expands into a normal agent turn whose current message invokes
the skill through the existing ``$skill-name`` explicit-invocation path
(``SkillsLoader.build_explicit_skill_runtime_context``), so the loaded
SKILL.md body reaches the model exactly as if the user had typed
``$<name> <instructions>`` themselves.

Resolution sources are the ones the loader already searches, in loader
order: project ``skills/``, workspace ``skills/``, shared, plugin, builtin
— i.e. "the workspace skills folder" requested by the user plus everything
``/skill`` lists.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

from nanobot.bus.events import OutboundMessage
from nanobot.command.router import CommandContext, CommandExpansion


def _text_reply(ctx: CommandContext, content: str) -> OutboundMessage:
    return OutboundMessage(
        channel=ctx.msg.channel,
        chat_id=ctx.msg.chat_id,
        content=content,
        metadata={**dict(ctx.msg.metadata or {}), "render_as": "text"},
    )


async def cmd_skill_launch(ctx: CommandContext) -> OutboundMessage | CommandExpansion:
    """``/skill <name> [instructions...]`` — expand into a ``$name`` agent turn."""
    args = ctx.args.strip()
    name, _, extra = args.partition(" ")
    extra = extra.strip()
    if not name:
        return _text_reply(
            ctx,
            "Usage: `/skill <name> [instructions...]`\n"
            "Launches a skill from the workspace `skills/` folder as an agent turn.\n"
            "Use `/skill` (no arguments) to list available skills.",
        )
    if not ctx.is_user_turn:
        return _text_reply(ctx, "Skills can only be launched from a user turn.")

    loop = ctx.loop
    session = ctx.session
    if session is None and ctx.msg.channel == loop.workspace_scopes.scoped_channel:
        session = await loop.sessions.state.read_header(ctx.key)

    loader = loop.context.skills
    scope = loop.workspace_scopes.for_turn(
        channel=ctx.msg.channel, message_metadata=ctx.msg.metadata,
        session_metadata=session.metadata if session else None,
    )

    def resolve() -> tuple[str | None, str | None]:
        """Return (resolved_name, error_text)."""
        with loader.snapshot(scope.project_path):
            entries = {entry["name"] for entry in loader.list_skills(filter_unavailable=False)}
            if name not in entries:
                aliases = getattr(loader, "_skill_aliases", dict)()
                name_or_alias = aliases.get(name)
                if name_or_alias in entries:
                    resolved = name_or_alias
                else:
                    return None, (
                        f"No skill named `{name}`.\n"
                        "Use `/skill` to list available skills."
                    )
            else:
                resolved = name
            available, reason = loader.get_skill_availability(resolved)
            if not available:
                return None, f"Skill `{resolved}` is not available (missing: {reason})."
            return resolved, None

    resolved, error = await asyncio.to_thread(resolve)
    if error is not None:
        return _text_reply(ctx, error)
    assert resolved is not None  # narrow for type checkers; error path returns

    content = f"${resolved}{f' {extra}' if extra else ''}"
    metadata: dict[str, Any] = {
        **dict(ctx.msg.metadata or {}),
        "original_command": "/skill",
        "original_content": ctx.msg.content,
        "skill_launched": resolved,
    }
    return CommandExpansion(
        message=replace(ctx.msg, content=content, metadata=metadata),
    )

"""The standard application's composed command registrations and display catalog."""

from __future__ import annotations

from nanobot.command.builtin import CHAT_UI_COMMAND_REPLACEMENTS, register_core_commands
from nanobot.command.builtin import build_help_text as build_registered_help_text
from nanobot.command.router import CommandRouter, normalize_command_text
from nanobot.command.spec import BuiltinCommandSpec
from nanobot.goal.command import register_goal_command


def register_builtin_commands(router: CommandRouter) -> None:
    """Register the standard application commands."""
    register_core_commands(router)
    register_goal_command(router)


def _builtin_specs() -> tuple[BuiltinCommandSpec, ...]:
    router = CommandRouter()
    register_builtin_commands(router)
    specs = list(router.specs)
    # Fork (YS): /prompt, /handler, and /pack commands are registered by
    # register_core_commands with explicit router calls (no spec), so add them
    # to the display catalog for /help and the WebUI palette. The literal
    # title/description fallback in _help_parts keeps them renderable without
    # translation-catalog entries.
    specs.extend(
        BuiltinCommandSpec(
            command, title, description, icon, arg_hint,
            lifecycle=lifecycle, accepts_args=accepts_args,
        )
        for command, title, description, icon, arg_hint, lifecycle, accepts_args in (
            ("/prompt", "Launch prompt",
             "Launch a saved prompt from prompts/<name>.md as an agent turn.",
             "sparkles", "<name> [extra text...]", "agent_turn_with_args", True),
            ("/prompt-list", "List prompts",
             "List all launchable prompts under the workspace prompts folder.",
             "list", "", "side_channel", False),
            ("/handler", "Switch session",
             "Switch the active session in TUI mode. Accepts canonical "
             "(channel:name#NN), WebUI (websocket:channel:name:NN), and bare "
             "(name#NN with current channel) forms.",
             "target", "<session-id>", "side_channel", True),
            ("/pack", "Session pack",
             "Create or switch to a topic-based session pack.",
             "package", "<topic>", "side_channel", True),
            ("/pack-list", "List packs", "List all session packs.",
             "list", "", "side_channel", False),
            ("/pack-search", "Search packs", "Search across all session packs.",
             "search", "<query>", "side_channel", True),
            ("/pack-summarize", "Summarize pack",
             "Generate or refresh a session pack summary.",
             "file-text", "[name]", "side_channel", True),
        )
    )
    return tuple(specs)


BUILTIN_COMMAND_SPECS = _builtin_specs()


def build_help_text(*, locale: object = None) -> str:
    return build_registered_help_text(BUILTIN_COMMAND_SPECS, locale=locale)


def builtin_command_palette() -> list[dict[str, str | bool]]:
    """Return structured command metadata for UI command palettes."""
    return [spec.as_dict() for spec in BUILTIN_COMMAND_SPECS if spec.command not in CHAT_UI_COMMAND_REPLACEMENTS]


def builtin_command_starts_agent_turn(text: str) -> bool:
    """Return whether WebUI ingress should expect a normal agent lifecycle."""
    normalized = normalize_command_text(text)
    command, separator, args = normalized.partition(" ")
    spec = next(
        (item for item in BUILTIN_COMMAND_SPECS if item.command == command.lower()),
        None,
    )
    if spec is None or (separator and not spec.accepts_args):
        return True
    if spec.lifecycle == "agent_turn":
        return True
    return spec.lifecycle == "agent_turn_with_args" and bool(args.strip())

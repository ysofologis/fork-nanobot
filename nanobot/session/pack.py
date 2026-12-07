"""Session pack key parsing and formatting.

Defines the ``SessionPackKey`` dataclass and ``parse_session_key`` /
``format_session_key`` helpers for the ``channel:session-name#NN``
convention.

Examples
--------
>>> parse_session_key("assistant:nanobot-features#01")
SessionPackKey(channel='assistant', session_name='nanobot-features', index=1)

>>> parse_session_key("nanobot-features#01")
SessionPackKey(channel=None, session_name='nanobot-features', index=1)

>>> parse_session_key("assistant:nanobot-features")
SessionPackKey(channel='assistant', session_name='nanobot-features', index=0)

>>> parse_session_key("plain-session")
SessionPackKey(channel=None, session_name='plain-session', index=0)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SESSION_KEY_RE = re.compile(
    r"^(?:(?P<channel>[a-zA-Z0-9_-]+):)?"
    r"(?P<name>[a-zA-Z0-9_/-]+?)"
    r"(?:#(?P<idx>\d+))?$"
)

# WebUI transport form: ``websocket:<channel>:<name>[:NN|#NN]``. The native TUI
# and WebUI persist sessions under keys that keep the ``websocket:`` transport
# prefix and rewrite the ``#`` pack delimiter to ``:`` (URL-fragment escaping).
# Recognising this shape lets fork features (channel prompts, pack commands,
# titles) treat a TUI session and its canonical ``channel:name#NN`` twin as the
# same logical session. Mirrors nanobot/command/handler_grammar.py; keep both
# in sync (session/ must not import from command/, hence the duplication).
_WS_TRANSPORT_RE = re.compile(
    r"^websocket:(?P<channel>[a-zA-Z0-9_-]+):(?P<name>[a-zA-Z0-9_/-]+?)"
    r"(?::(?P<idx>\d+)|#(?P<idx2>\d+))?$"
)


def normalise_transport_key(key: str) -> str:
    """Map a WebUI transport pack key to its canonical ``channel:name#NN`` form.

    Keys that do not match the transport pack shape (e.g. ``websocket:chat1``,
    a bare ``cli:direct``, or an already-canonical key) are returned unchanged.
    """
    m = _WS_TRANSPORT_RE.match(key.strip())
    if not m:
        return key.strip()
    idx = m.group("idx") or m.group("idx2")
    if idx is None:
        return f"{m.group('channel')}:{m.group('name')}"
    return f"{m.group('channel')}:{m.group('name')}#{idx}"


def prompt_channel_for_key(key: str) -> str | None:
    """Return the logical channel embedded in a WebUI transport pack key.

    ``websocket:hr_review:aambience:01`` → ``"hr_review"``. Used to route F1
    channel prompts (``prompts/system_prompts/channel_<channel>.md``) for
    sessions whose turn-level channel is the ``websocket`` transport rather
    than a real channel. Returns None for keys that are not transport pack
    keys, so callers keep the turn channel unchanged.
    """
    m = _WS_TRANSPORT_RE.match(key.strip())
    return m.group("channel") if m else None


def title_for_key(key: str) -> str | None:
    """Return the session name embedded in a pack key, for sidebar titles.

    Both forms qualify: canonical ``channel:name#NN`` and WebUI transport
    ``websocket:channel:name[:NN]``. Two-part plain keys (``websocket:chat1``,
    ``cli:direct``) deliberately get no title so upstream auto-naming keeps
    working for ordinary chats.
    """
    s = key.strip()
    m = _WS_TRANSPORT_RE.match(s)
    if m:
        return m.group("name")
    m = _SESSION_KEY_RE.match(s)
    if m and m.group("channel") and m.group("idx"):
        return m.group("name")
    return None


@dataclass(frozen=True)
class SessionPackKey:
    """Parsed components of a session pack key.

    Attributes
    ----------
    channel:
        Routing channel (e.g. ``"assistant"``).  ``None`` when omitted.
    session_name:
        Topic or feature slug (e.g. ``"nanobot-features"``).
    index:
        Sequential session number parsed from ``#NN`` suffix.
        ``0`` when the suffix is absent.
    """

    channel: str | None
    session_name: str
    index: int = 0


def parse_session_key(key: str) -> SessionPackKey:
    """Parse a session key string into its components.

    Supported formats
    -----------------
    - ``channel:name#NN`` → full pack key
    - ``channel:name`` → pack key without index
    - ``name#NN`` → channel-less pack key
    - ``name`` → plain session (no channel, no index)
    - ``websocket:channel:name[:NN]`` → WebUI transport form of the full pack
      key (fork extension; the ``websocket:`` transport prefix is stripped and
      a trailing ``:NN`` is read as the pack index)

    Raises
    ------
    ValueError
        If *key* does not match any known pattern.
    """
    m = _SESSION_KEY_RE.match(key.strip())
    if not m:
        m = _SESSION_KEY_RE.match(normalise_transport_key(key))
    if not m:
        raise ValueError(f"Invalid session key: {key!r}")
    return SessionPackKey(
        channel=m.group("channel"),
        session_name=m.group("name"),
        index=int(m.group("idx")) if m.group("idx") else 0,
    )


def format_session_key(pack: SessionPackKey) -> str:
    """Reverse of :func:`parse_session_key` — compose a key string."""
    prefix = f"{pack.channel}:" if pack.channel else ""
    suffix = f"#{pack.index:02d}" if pack.index else ""
    return f"{prefix}{pack.session_name}{suffix}"


def has_pack_index(key: str) -> bool:
    """Return ``True`` if *key* contains a ``#NN`` pack index suffix.

    Also recognises the WebUI transport form ``websocket:channel:name:NN``.
    """
    s = key.strip()
    m = _SESSION_KEY_RE.match(s) or _SESSION_KEY_RE.match(normalise_transport_key(s))
    return bool(m and m.group("idx"))

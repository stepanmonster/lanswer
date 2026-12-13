"""Shared message types and inbound validation for protocol v1.

Player ``join``, ``answer``, and ``pong`` and display ``display_join``,
``start_game``, and ``terminate_game`` travel client → server. Payload validation lives here instead of being duplicated in the server and tests.
Server → client messages are plain dicts built at the call site; the type
constants below keep both sides from drifting on spelling.
"""

from __future__ import annotations

import unicodedata

from common.config import MAX_NICKNAME_LEN

# Message type strings -------------------------------------------------------
JOIN = "join"
DISPLAY_JOIN = "display_join"
ANSWER = "answer"
PONG = "pong"
START_GAME = "start_game"
TERMINATE_GAME = "terminate_game"

JOIN_OK = "join_ok"
DISPLAY_OK = "display_ok"
JOIN_ERROR = "join_error"
LOBBY_UPDATE = "lobby_update"
QUESTION = "question"
RESULT = "result"
LEADERBOARD = "leaderboard"
GAME_OVER = "game_over"
PLAYER_LEFT = "player_left"
PING = "ping"
START_ERROR = "start_error"
TERMINATE_ERROR = "terminate_error"

# Character categories that can break single-line UI output or inject line
# breaks into a message.
_UNSAFE_CATEGORIES = frozenset({"Cc", "Zl", "Zp"})


class MessageError(Exception):
    """An inbound message is malformed; its text is safe to show to users."""


def nickname_error(nickname: object) -> str | None:
    """Return why ``nickname`` is invalid, or ``None`` if it is valid."""
    if not isinstance(nickname, str):
        return "Nickname must be a string"
    trimmed = nickname.strip()
    if not trimmed:
        return "Nickname must not be empty"
    if len(trimmed) > MAX_NICKNAME_LEN:
        return f"Nickname must be at most {MAX_NICKNAME_LEN} characters"
    if any(unicodedata.category(char) in _UNSAFE_CATEGORIES for char in trimmed):
        return "Nickname must not contain control characters"
    return None


def parse_join(message: object) -> str:
    """Validate a join request and return the trimmed nickname."""
    payload = _payload_of_type(message, JOIN)
    nickname = payload.get("nickname")
    if not isinstance(nickname, str):
        raise MessageError("Nickname must be a string")
    reason = nickname_error(nickname)
    if reason is not None:
        raise MessageError(reason)
    return nickname.strip()


def parse_answer(
    message: object,
    *,
    expected_index: int,
    choice_count: int,
) -> int:
    """Validate an answer for the current question and return the choice."""
    payload = _payload_of_type(message, ANSWER)
    question_index = payload.get("question_index")
    choice = payload.get("choice")
    if isinstance(question_index, bool) or not isinstance(question_index, int):
        raise MessageError("question_index must be an integer")
    if isinstance(choice, bool) or not isinstance(choice, int):
        raise MessageError("choice must be an integer")
    if question_index != expected_index:
        raise MessageError("Answer does not match the current question")
    if not 0 <= choice < choice_count:
        raise MessageError("Choice is out of range")
    return choice


def _payload_of_type(message: object, expected: str) -> dict[str, object]:
    """Return the message after checking its object type and ``type`` field."""
    if not isinstance(message, dict):
        raise MessageError("Message must be a JSON object")
    if message.get("type") != expected:
        raise MessageError(f"Expected a {expected!r} message")
    return message
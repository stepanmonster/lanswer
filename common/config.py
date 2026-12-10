"""Shared configuration defaults for the LANswer server and client.

Keeping all limits and defaults in one module ensures the server and client
agree on timeouts and sizes. Tests construct their own ``ServerConfig`` (for
example with port ``0`` and short timers) instead of mutating global state.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Network defaults -----------------------------------------------------------
DEFAULT_HOST = "0.0.0.0"
DEFAULT_CLIENT_HOST = "127.0.0.1"
DEFAULT_PORT = 5555

# Lobby limits ---------------------------------------------------------------
MIN_PLAYERS = 1
MAX_PLAYERS = 16

# Question rules -------------------------------------------------------------
MIN_TIME_LIMIT = 5
MAX_TIME_LIMIT = 60

# Heartbeat and liveness (seconds) -------------------------------------------
HEARTBEAT_INTERVAL = 5.0
HEARTBEAT_TIMEOUT = 15.0
CLIENT_LIVENESS_TIMEOUT = 20.0

# Message framing ------------------------------------------------------------
MAX_NICKNAME_LEN = 20
MAX_MESSAGE_BYTES = 8192
SEND_TIMEOUT = 5.0

# Scoring --------------------------------------------------------------------
SCORE_MAX = 1000
SCORE_MIN_CORRECT = 100

# Game pacing ----------------------------------------------------------------
INTERMISSION_SECONDS = 5.0

# Default question bank ------------------------------------------------------
DEFAULT_QUESTIONS_PATH = PROJECT_ROOT / "data" / "questions.json"


@dataclass(frozen=True)
class ServerConfig:
    """Immutable runtime configuration for one server instance.

    Tests build their own instance (ephemeral port, short timers) and pass it
    into the server, avoiding hidden global state and making timing-sensitive
    behavior deterministic.
    """

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    min_players: int = MIN_PLAYERS
    max_players: int = MAX_PLAYERS
    questions_path: Path = DEFAULT_QUESTIONS_PATH
    heartbeat_interval: float = HEARTBEAT_INTERVAL
    heartbeat_timeout: float = HEARTBEAT_TIMEOUT
    send_timeout: float = SEND_TIMEOUT
    intermission_seconds: float = INTERMISSION_SECONDS

    def validation_errors(self) -> list[str]:
        """Return a list of configuration problems; empty means usable."""
        errors: list[str] = []
        # Port 0 asks the OS for an ephemeral port; tests use it. The CLI
        # still rejects 0, so interactive runs always get a known port.
        if not 0 <= self.port <= 65535:
            errors.append(
                f"port must be between 0 and 65535 (0 = ephemeral), got {self.port}"
            )
        if self.min_players < 1:
            errors.append(f"min_players must be at least 1, got {self.min_players}")
        if self.max_players < self.min_players:
            errors.append(
                f"max_players ({self.max_players}) must be >= "
                f"min_players ({self.min_players})"
            )
        if self.heartbeat_interval <= 0:
            errors.append("heartbeat_interval must be positive")
        if self.heartbeat_timeout <= 0:
            errors.append("heartbeat_timeout must be positive")
        if self.send_timeout <= 0:
            errors.append("send_timeout must be positive")
        if self.intermission_seconds < 0:
            errors.append("intermission_seconds must not be negative")
        if not str(self.questions_path).strip():
            errors.append("questions_path must not be empty")
        return errors

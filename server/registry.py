"""Thread-safe player registry for the lobby."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from server.connection import ClientConnection


@dataclass(frozen=True)
class Player:
    """A joined player and their live connection."""

    nickname: str
    connection: ClientConnection


class PlayerRegistry:
    """Case-insensitive nickname registry guarded by one lock."""

    def __init__(self) -> None:
        self._players: dict[str, Player] = {}
        self._lock = threading.Lock()

    @property
    def count(self) -> int:
        """Number of joined players."""
        with self._lock:
            return len(self._players)

    def try_register(self, nickname: str, connection: ClientConnection) -> bool:
        """Register a nickname; return ``False`` if it or the connection is taken."""
        key = nickname.casefold()
        with self._lock:
            if key in self._players:
                return False
            if any(
                player.connection is connection
                for player in self._players.values()
            ):
                return False
            self._players[key] = Player(nickname, connection)
            return True

    def player_for(self, connection: ClientConnection) -> Player | None:
        """Return the player using ``connection``, if any."""
        with self._lock:
            for player in self._players.values():
                if player.connection is connection:
                    return player
        return None

    def remove(self, connection: ClientConnection) -> Player | None:
        """Remove the player using ``connection``; return them if found."""
        with self._lock:
            key_to_remove = next(
                (
                    key
                    for key, player in self._players.items()
                    if player.connection is connection
                ),
                None,
            )
            if key_to_remove is None:
                return None
            return self._players.pop(key_to_remove)

    def snapshot(self) -> list[Player]:
        """Return a copy so callers can send without holding the lock."""
        with self._lock:
            return list(self._players.values())

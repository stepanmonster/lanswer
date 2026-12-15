"""Authoritative game state for one LANswer session.

The session is transport-agnostic: ``server.app`` owns sockets and passes in
validated answers. One ``RLock`` guards all mutable state. Snapshots copy the
state into frozen objects so callers can read it without holding the lock.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType

from server.questions import Question


class GamePhase(str, Enum):
    """Lifecycle states for a single game."""

    LOBBY = "LOBBY"
    QUESTION = "QUESTION"
    REVEAL = "REVEAL"
    ENDED = "ENDED"


class GameStateError(Exception):
    """A phase transition is not valid in the current state."""


@dataclass(frozen=True)
class Answer:
    """A player's first accepted answer for the current question."""

    choice: int
    elapsed: float


@dataclass(frozen=True)
class GameSnapshot:
    """Immutable copy of the session state."""

    phase: GamePhase
    question_index: int
    scores: Mapping[str, int]
    answers: Mapping[str, Answer]


class GameSession:
    """One game's phases, scores, and current-round answers."""

    def __init__(self, questions: Sequence[Question]) -> None:
        if not questions:
            raise ValueError("GameSession requires at least one question")
        self._questions = tuple(questions)
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._phase = GamePhase.LOBBY
        self._question_index = -1
        self._scores: dict[str, int] = {}
        self._answers: dict[str, Answer] = {}

    @property
    def phase(self) -> GamePhase:
        """Current lifecycle phase."""
        with self._lock:
            return self._phase

    @property
    def question_index(self) -> int:
        """Current question index, or -1 in the lobby."""
        with self._lock:
            return self._question_index

    @property
    def question_count(self) -> int:
        """Number of questions in this game."""
        return len(self._questions)

    @property
    def player_count(self) -> int:
        """Number of players with a score entry."""
        with self._lock:
            return len(self._scores)

    @property
    def current_question(self) -> Question | None:
        """Question being answered or revealed, or ``None`` outside a round."""
        with self._lock:
            if self._phase not in (GamePhase.QUESTION, GamePhase.REVEAL):
                return None
            return self._questions[self._question_index]

    def start_game(self, players: Iterable[str]) -> None:
        """Start a new game with zeroed scores for ``players``."""
        nicknames = list(players)
        with self._condition:
            if self._phase is not GamePhase.LOBBY:
                raise GameStateError("Game can only start from the lobby")
            if not nicknames:
                raise GameStateError("At least one player is required")
            self._scores = {nickname: 0 for nickname in nicknames}
            self._answers.clear()
            self._question_index = 0
            self._phase = GamePhase.QUESTION
            self._condition.notify_all()

    def record_answer(self, nickname: str, choice: int, elapsed: float) -> bool:
        """Store the first on-time answer; return ``False`` when ignored."""
        with self._condition:
            if self._phase is not GamePhase.QUESTION:
                return False
            if nickname not in self._scores or nickname in self._answers:
                return False

            question = self._questions[self._question_index]
            if elapsed < 0 or elapsed > question.time_limit:
                return False
            if (
                isinstance(choice, bool)
                or not isinstance(choice, int)
                or not 0 <= choice < len(question.choices)
            ):
                return False

            self._answers[nickname] = Answer(choice=choice, elapsed=elapsed)
            self._condition.notify_all()
            return True

    def wait_for_answers(
        self,
        deadline: float,
        *,
        stop_event: threading.Event | None = None,
    ) -> bool:
        """Wait until every player answers or the deadline passes.

        Returns ``True`` when the round closed because all players answered,
        ``False`` when the deadline passed, the phase changed, or ``stop_event``
        was set.
        """
        with self._condition:
            while self._phase is GamePhase.QUESTION:
                if self._all_answered():
                    return True
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                if stop_event is not None and stop_event.is_set():
                    return False
                wait_time = remaining
                if stop_event is not None:
                    wait_time = min(remaining, 0.1)
                self._condition.wait(wait_time)
            return False

    def add_score(self, nickname: str, points: int) -> None:
        """Add points to a registered player's total."""
        with self._condition:
            if nickname in self._scores:
                self._scores[nickname] += points

    def remove_player(self, nickname: str) -> bool:
        """Drop a disconnected player and wake any round wait.

        If no players remain, the session resets to the lobby so the game loop
        aborts cleanly instead of waiting for a deadline.
        """
        with self._condition:
            if nickname not in self._scores:
                return False
            self._scores.pop(nickname, None)
            self._answers.pop(nickname, None)
            if not self._scores:
                self.return_to_lobby()
            else:
                self._condition.notify_all()
            return True

    def standings(self) -> list[tuple[str, int]]:
        """Return ``(nickname, score)`` pairs sorted by score desc, then name."""
        with self._lock:
            return sorted(
                self._scores.items(),
                key=lambda item: (-item[1], item[0]),
            )

    def reveal(self) -> None:
        """Move from the question phase to the reveal phase."""
        with self._condition:
            if self._phase is not GamePhase.QUESTION:
                raise GameStateError("No question is open to reveal")
            self._phase = GamePhase.REVEAL
            self._condition.notify_all()

    def next_question(self) -> bool:
        """Advance after reveal; return ``False`` when the game has ended."""
        with self._condition:
            if self._phase is not GamePhase.REVEAL:
                raise GameStateError("Reveal the current question first")
            if self._question_index + 1 >= len(self._questions):
                self._phase = GamePhase.ENDED
                self._condition.notify_all()
                return False

            self._question_index += 1
            self._answers.clear()
            self._phase = GamePhase.QUESTION
            self._condition.notify_all()
            return True

    def terminate(self) -> bool:
        """End an active game early and wake any round wait.

        Returns ``False`` when no game is currently in progress.
        """
        with self._condition:
            if self._phase is GamePhase.LOBBY:
                return False
            self._phase = GamePhase.ENDED
            self._answers.clear()
            self._condition.notify_all()
            return True

    def return_to_lobby(self) -> None:
        """Reset scores and answers and return to the lobby."""
        with self._condition:
            self._phase = GamePhase.LOBBY
            self._question_index = -1
            self._scores.clear()
            self._answers.clear()
            self._condition.notify_all()

    def snapshot(self) -> GameSnapshot:
        """Return an immutable copy of the current state."""
        with self._lock:
            return GameSnapshot(
                phase=self._phase,
                question_index=self._question_index,
                scores=MappingProxyType(dict(self._scores)),
                answers=MappingProxyType(dict(self._answers)),
            )

    def _all_answered(self) -> bool:
        """True when every score-bearing player has answered this round."""
        return bool(self._scores) and all(
            nickname in self._answers for nickname in self._scores
        )

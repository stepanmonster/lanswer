"""Tests for round synchronization and score aggregation."""

from __future__ import annotations

import threading
import time
import unittest

from server.game import GameSession
from server.questions import Question


def make_question(time_limit: int = 5) -> Question:
    return Question(
        text="Question?",
        choices=("A", "B", "C"),
        correct=0,
        time_limit=time_limit,
    )


class RoundWaitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = GameSession([make_question()])

    def test_round_closes_immediately_when_everyone_answered(self) -> None:
        self.game.start_game(["alice", "bob"])
        self.game.record_answer("alice", 0, 1.0)
        self.game.record_answer("bob", 1, 2.0)

        result = self.game.wait_for_answers(time.monotonic() + 1.0)

        self.assertTrue(result)

    def test_waiting_thread_wakes_on_the_last_answer(self) -> None:
        self.game.start_game(["alice", "bob"])
        result: list[bool] = []
        thread = threading.Thread(
            target=lambda: result.append(
                self.game.wait_for_answers(time.monotonic() + 2.0)
            ),
            daemon=True,
        )
        thread.start()
        time.sleep(0.05)

        self.game.record_answer("alice", 0, 1.0)
        time.sleep(0.05)
        self.assertTrue(thread.is_alive())

        self.game.record_answer("bob", 1, 1.0)
        thread.join(timeout=1.0)

        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [True])

    def test_deadline_closes_the_round(self) -> None:
        self.game.start_game(["alice"])
        started = time.monotonic()

        result = self.game.wait_for_answers(started + 0.1)

        self.assertFalse(result)
        self.assertGreaterEqual(time.monotonic() - started, 0.08)

    def test_stop_event_ends_the_wait(self) -> None:
        self.game.start_game(["alice"])
        stop = threading.Event()
        result: list[bool] = []
        thread = threading.Thread(
            target=lambda: result.append(
                self.game.wait_for_answers(
                    time.monotonic() + 10.0,
                    stop_event=stop,
                )
            ),
            daemon=True,
        )
        thread.start()
        time.sleep(0.05)

        stop.set()
        thread.join(timeout=1.0)

        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [False])

    def test_return_to_lobby_wakes_the_waiter(self) -> None:
        self.game.start_game(["alice"])
        result: list[bool] = []
        thread = threading.Thread(
            target=lambda: result.append(
                self.game.wait_for_answers(time.monotonic() + 10.0)
            ),
            daemon=True,
        )
        thread.start()
        time.sleep(0.05)

        self.game.return_to_lobby()
        thread.join(timeout=1.0)

        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [False])

    def test_wait_outside_question_phase_returns_false(self) -> None:
        self.assertFalse(
            self.game.wait_for_answers(time.monotonic() + 1.0)
        )


class ScoreAggregationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = GameSession([make_question()])
        self.game.start_game(["alice", "bob", "carol"])

    def test_add_score_and_rank_standings(self) -> None:
        self.game.add_score("alice", 500)
        self.game.add_score("bob", 700)
        self.game.add_score("carol", 700)
        self.game.add_score("unknown", 900)

        self.assertEqual(
            self.game.standings(),
            [("bob", 700), ("carol", 700), ("alice", 500)],
        )

"""Unit tests for GameSession phases, answers, and snapshots."""

from __future__ import annotations

import unittest

from server.game import (
    Answer,
    GamePhase,
    GameSession,
    GameStateError,
)
from server.questions import Question


def make_question(text: str = "Question", time_limit: int = 10) -> Question:
    return Question(
        text=text,
        choices=("Choice A", "Choice B", "Choice C"),
        correct=0,
        time_limit=time_limit,
    )


class GameSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = GameSession(
            [make_question("First question"), make_question("Second question")]
        )

    def test_starts_in_lobby_with_no_state(self) -> None:
        snapshot = self.game.snapshot()

        self.assertIs(self.game.phase, GamePhase.LOBBY)
        self.assertEqual(self.game.question_index, -1)
        self.assertIsNone(self.game.current_question)
        self.assertEqual(self.game.player_count, 0)
        self.assertEqual(dict(snapshot.scores), {})
        self.assertEqual(dict(snapshot.answers), {})

    def test_start_game_opens_first_question_and_zeros_scores(self) -> None:
        self.game.start_game(["alice", "bob"])

        snapshot = self.game.snapshot()
        self.assertIs(self.game.phase, GamePhase.QUESTION)
        self.assertEqual(self.game.question_index, 0)
        self.assertEqual(self.game.player_count, 2)
        self.assertEqual(self.game.question_count, 2)
        self.assertEqual(snapshot.scores["alice"], 0)
        self.assertEqual(snapshot.scores["bob"], 0)
        self.assertEqual(self.game.current_question, make_question("First question"))

    def test_constructor_requires_at_least_one_question(self) -> None:
        with self.assertRaises(ValueError):
            GameSession([])

    def test_start_game_requires_lobby_and_players(self) -> None:
        self.game.start_game(["alice"])

        with self.assertRaises(GameStateError):
            self.game.start_game(["bob"])

        empty = GameSession([make_question()])
        with self.assertRaises(GameStateError):
            empty.start_game([])
        self.assertIs(empty.phase, GamePhase.LOBBY)

    def test_records_first_answer_only(self) -> None:
        self.game.start_game(["alice", "bob"])

        self.assertTrue(self.game.record_answer("alice", 2, 3.0))
        self.assertFalse(self.game.record_answer("alice", 1, 4.0))

        answers = self.game.snapshot().answers
        self.assertEqual(answers["alice"], Answer(choice=2, elapsed=3.0))
        self.assertNotIn("bob", answers)

    def test_accepts_an_answer_at_the_deadline(self) -> None:
        self.game.start_game(["alice"])

        self.assertTrue(self.game.record_answer("alice", 1, 10.0))

        self.assertEqual(
            self.game.snapshot().answers["alice"],
            Answer(choice=1, elapsed=10.0),
        )

    def test_rejects_late_negative_and_invalid_answers(self) -> None:
        self.game.start_game(["alice"])

        self.assertFalse(self.game.record_answer("alice", 0, 10.01))
        self.assertFalse(self.game.record_answer("alice", 0, -0.01))
        self.assertFalse(self.game.record_answer("alice", 3, 1.0))
        self.assertFalse(self.game.record_answer("alice", -1, 1.0))
        self.assertFalse(self.game.record_answer("alice", True, 1.0))
        self.assertFalse(self.game.record_answer("unknown", 0, 1.0))

        self.assertEqual(dict(self.game.snapshot().answers), {})

    def test_rejects_answers_outside_the_question_phase(self) -> None:
        self.assertFalse(self.game.record_answer("alice", 0, 1.0))

        self.game.start_game(["alice", "bob"])
        self.assertTrue(self.game.record_answer("alice", 0, 1.0))
        self.game.reveal()

        self.assertFalse(self.game.record_answer("bob", 0, 1.0))
        self.assertEqual(list(self.game.snapshot().answers), ["alice"])

    def test_next_question_clears_answers_and_advances(self) -> None:
        self.game.start_game(["alice"])
        self.game.record_answer("alice", 1, 2.0)
        self.game.reveal()

        self.assertTrue(self.game.next_question())

        self.assertIs(self.game.phase, GamePhase.QUESTION)
        self.assertEqual(self.game.question_index, 1)
        self.assertEqual(self.game.current_question, make_question("Second question"))
        self.assertEqual(dict(self.game.snapshot().answers), {})

    def test_last_question_ends_the_game(self) -> None:
        self.game.start_game(["alice"])
        self.game.reveal()
        self.assertTrue(self.game.next_question())
        self.game.reveal()

        self.assertFalse(self.game.next_question())

        self.assertIs(self.game.phase, GamePhase.ENDED)
        self.assertIsNone(self.game.current_question)

    def test_invalid_phase_transitions_raise(self) -> None:
        with self.assertRaises(GameStateError):
            self.game.reveal()
        with self.assertRaises(GameStateError):
            self.game.next_question()

        self.game.start_game(["alice"])
        with self.assertRaises(GameStateError):
            self.game.next_question()

        self.game.reveal()
        with self.assertRaises(GameStateError):
            self.game.reveal()

    def test_return_to_lobby_resets_state(self) -> None:
        self.game.start_game(["alice"])
        self.game.record_answer("alice", 0, 1.0)

        self.game.return_to_lobby()

        self.assertIs(self.game.phase, GamePhase.LOBBY)
        self.assertEqual(self.game.question_index, -1)
        self.assertEqual(self.game.player_count, 0)
        self.assertEqual(dict(self.game.snapshot().scores), {})
        self.assertEqual(dict(self.game.snapshot().answers), {})

        self.game.start_game(["carol"])
        self.assertEqual(self.game.snapshot().scores["carol"], 0)

    def test_snapshot_is_immutable_and_independent(self) -> None:
        self.game.start_game(["alice"])
        snapshot = self.game.snapshot()

        with self.assertRaises(TypeError):
            snapshot.scores["alice"] = 100
        with self.assertRaises(TypeError):
            snapshot.answers["alice"] = Answer(choice=0, elapsed=1.0)

        self.game.record_answer("alice", 2, 1.0)
        self.assertEqual(dict(snapshot.answers), {})
        self.assertEqual(dict(self.game.snapshot().answers), {"alice": Answer(2, 1.0)})

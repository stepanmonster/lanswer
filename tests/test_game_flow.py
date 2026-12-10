"""End-to-end game flow over real sockets (start -> questions -> game over)."""

from __future__ import annotations

import contextlib
import io
import socket
import time
import unittest

from common.config import ServerConfig
from common.protocol import LineFramer, encode_message
from server.app import ServerApp
from server.questions import Question


class GameClient:
    """Small raw client that auto-pongs and buffers decoded messages."""

    def __init__(self, address: tuple[str, int]) -> None:
        self.sock = socket.create_connection(address, timeout=2.0)
        self.sock.settimeout(0.05)
        self.framer = LineFramer()
        self._buffer: list[dict[str, object]] = []

    def send(self, message: dict[str, object]) -> None:
        self.sock.sendall(encode_message(message))

    def join(self, nickname: str) -> None:
        self.send({"type": "join", "nickname": nickname})
        self.read_until("join_ok")
        self.read_until("lobby_update")

    def read_until(
        self,
        message_type: str,
        timeout: float = 3.0,
    ) -> list[dict[str, object]]:
        messages: list[dict[str, object]] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            while self._buffer:
                message = self._buffer.pop(0)
                if message.get("type") == "ping":
                    self.send({"type": "pong"})
                    continue
                messages.append(message)
                if message.get("type") == message_type:
                    return messages

            try:
                chunk = self.sock.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                raise AssertionError("connection closed before the expected message")
            self._buffer.extend(self.framer.feed(chunk))

        raise AssertionError(
            f"timed out waiting for {message_type!r}; got {messages!r}"
        )

    def close(self) -> None:
        self.sock.close()


class GameFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        questions = [
            Question(
                text="First question?",
                choices=("A", "B"),
                correct=0,
                time_limit=1,
            ),
            Question(
                text="Second question?",
                choices=("A", "B"),
                correct=1,
                time_limit=1,
            ),
        ]
        config = ServerConfig(
            host="127.0.0.1",
            port=0,
            min_players=2,
            intermission_seconds=0.0,
            heartbeat_interval=1.0,
            heartbeat_timeout=5.0,
            send_timeout=1.0,
        )
        self.app = ServerApp(config, questions=questions)
        with contextlib.redirect_stdout(io.StringIO()):
            self.app.start()
        self.addCleanup(self.app.shutdown)

        self.alice = GameClient(self.app.address)
        self.addCleanup(self.alice.close)
        self.bob = GameClient(self.app.address)
        self.addCleanup(self.bob.close)

        self.alice.join("alice")
        self.bob.join("bob")
        self.alice.read_until("lobby_update")

    def test_full_two_question_game(self) -> None:
        self.assertTrue(self.app.start_game())
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertFalse(self.app.start_game())
        self.assertIn("already running", output.getvalue())

        first = self.alice.read_until("question")[-1]
        self.assertEqual(first["index"], 0)
        self.assertEqual(first["total"], 2)
        self.assertEqual(first["text"], "First question?")
        self.assertEqual(first["choices"], ["A", "B"])
        self.bob.read_until("question")

        # Malformed, out-of-range, and wrong-index answers are ignored.
        self.alice.send({"type": "answer"})
        self.alice.send({"type": "answer", "question_index": 9, "choice": 0})
        self.alice.send({"type": "answer", "question_index": 0, "choice": 9})

        for client in (self.alice, self.bob):
            client.send({"type": "answer", "question_index": 0, "choice": 0})
        # A duplicate does not replace the first answer.
        self.alice.send({"type": "answer", "question_index": 0, "choice": 1})

        first_results = self._read_round(self.alice)
        self._read_round(self.bob)
        self.assertEqual(first_results["correct_choice"], 0)
        self.assertTrue(first_results["correct"])
        self.assertGreaterEqual(first_results["points"], 100)
        self.assertLessEqual(first_results["points"], 1000)
        self.assertEqual(first_results["total_score"], first_results["points"])

        second = self.alice.read_until("question")[-1]
        self.assertEqual(second["index"], 1)
        self.assertEqual(second["text"], "Second question?")
        self.bob.read_until("question")

        for client in (self.alice, self.bob):
            client.send({"type": "answer", "question_index": 1, "choice": 1})

        second_alice = self._read_round(self.alice)
        second_bob = self._read_round(self.bob)
        self.assertEqual(second_alice["correct_choice"], 1)
        self.assertTrue(second_alice["correct"])
        self.assertGreaterEqual(second_alice["total_score"], 100)

        game_over = self.alice.read_until("game_over")[-1]
        self.bob.read_until("game_over")
        standings = game_over["standings"]
        self.assertEqual([entry["rank"] for entry in standings], [1, 2])
        expected = sorted(
            [
                ("alice", second_alice["total_score"]),
                ("bob", second_bob["total_score"]),
            ],
            key=lambda item: (-item[1], item[0]),
        )
        self.assertEqual(
            [(entry["nickname"], entry["score"]) for entry in standings],
            expected,
        )

        lobby = self.alice.read_until("lobby_update")[-1]
        self.assertEqual(lobby["players"], ["alice", "bob"])
        self.assertIn("phase: LOBBY", self.app.status_text())

    def test_deadline_reveals_without_a_silent_player(self) -> None:
        self.assertTrue(self.app.start_game())
        self.alice.read_until("question")
        self.bob.read_until("question")

        self.alice.send({"type": "answer", "question_index": 0, "choice": 0})
        messages = self.alice.read_until("leaderboard", timeout=3.0)

        result = next(m for m in messages if m.get("type") == "result")
        leaderboard = next(m for m in messages if m.get("type") == "leaderboard")
        self.assertTrue(result["correct"])
        self.assertGreaterEqual(result["points"], 100)
        self.assertEqual(
            leaderboard["standings"],
            [
                {"nickname": "alice", "score": result["points"]},
                {"nickname": "bob", "score": 0},
            ],
        )

    def test_disconnect_mid_question_lets_remaining_player_finish(self) -> None:
        app = self._start_single_question_server(min_players=2)

        alice = GameClient(app.address)
        self.addCleanup(alice.close)
        bob = GameClient(app.address)
        self.addCleanup(bob.close)
        alice.join("alice")
        bob.join("bob")
        alice.read_until("lobby_update")

        self.assertTrue(app.start_game())
        alice.read_until("question")
        bob.read_until("question")

        started = time.monotonic()
        alice.send({"type": "answer", "question_index": 0, "choice": 0})
        bob.close()

        messages = alice.read_until("game_over", timeout=2.0)
        elapsed = time.monotonic() - started

        self.assertLess(elapsed, 2.0)
        left = next(m for m in messages if m.get("type") == "player_left")
        self.assertEqual(left["nickname"], "bob")
        self.assertEqual(left["reason"], "disconnected")
        leaderboard = next(m for m in messages if m.get("type") == "leaderboard")
        self.assertEqual(
            [entry["nickname"] for entry in leaderboard["standings"]],
            ["alice"],
        )
        alice.read_until("lobby_update", timeout=2.0)
        self.assertIn("phase: LOBBY", app.status_text())

    def test_all_players_disconnecting_mid_game_aborts_to_lobby(self) -> None:
        app = self._start_single_question_server(min_players=1)

        alice = GameClient(app.address)
        self.addCleanup(alice.close)
        alice.join("alice")

        self.assertTrue(app.start_game())
        alice.read_until("question")
        alice.close()

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            status = app.status_text()
            if "players: 0" in status and "phase: LOBBY" in status:
                break
            time.sleep(0.02)
        else:
            self.fail(f"server did not abort to lobby: {app.status_text()}")

        carol = GameClient(app.address)
        self.addCleanup(carol.close)
        carol.join("carol")
        self.assertIn("players: 1", app.status_text())

    def _start_single_question_server(self, *, min_players: int) -> ServerApp:
        questions = [
            Question(
                text="Long question?",
                choices=("A", "B"),
                correct=0,
                time_limit=5,
            ),
        ]
        config = ServerConfig(
            host="127.0.0.1",
            port=0,
            min_players=min_players,
            intermission_seconds=0.0,
            heartbeat_interval=1.0,
            heartbeat_timeout=5.0,
            send_timeout=1.0,
        )
        app = ServerApp(config, questions=questions)
        with contextlib.redirect_stdout(io.StringIO()):
            app.start()
        self.addCleanup(app.shutdown)
        return app

    def _read_round(self, client: GameClient) -> dict[str, object]:
        messages = client.read_until("leaderboard")
        result = next(m for m in messages if m.get("type") == "result")
        leaderboard = next(m for m in messages if m.get("type") == "leaderboard")
        result["correct_choice"] = leaderboard["correct_choice"]
        return result

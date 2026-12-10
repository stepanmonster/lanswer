"""Real-socket hardening and edge-case integration tests (Phase 5)."""

from __future__ import annotations

import contextlib
import io
import socket
import time
import unittest

from common.config import MAX_MESSAGE_BYTES, ServerConfig
from server.app import ServerApp
from server.questions import Question
from tests.test_game_flow import GameClient


def _wait_for_eof(sock: socket.socket, timeout: float = 2.0) -> bool:
    """Return True once the peer closes its side of the socket."""
    sock.settimeout(0.05)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            data = sock.recv(4096)
        except socket.timeout:
            continue
        except OSError:
            return True
        if not data:
            return True
    return False


class ServerHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        questions = [
            Question(
                text="Hardening question?",
                choices=("Alpha", "Beta"),
                correct=0,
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

    def _connect_player(self, nickname: str) -> GameClient:
        client = GameClient(self.app.address)
        self.addCleanup(client.close)
        client.join(nickname)
        return client

    def test_oversized_line_closes_offending_connection_only(self) -> None:
        alice = self._connect_player("alice")
        bob = self._connect_player("bob")
        alice.read_until("lobby_update")

        abuser = socket.create_connection(self.app.address, timeout=2.0)
        self.addCleanup(abuser.close)
        abuser.sendall(b"x" * (MAX_MESSAGE_BYTES + 64))

        self.assertTrue(
            _wait_for_eof(abuser),
            "Server should close a connection that sends an oversized frame",
        )

        # Healthy clients still play normally.
        self.assertTrue(self.app.start_game())
        q_alice = alice.read_until("question")[-1]
        q_bob = bob.read_until("question")[-1]
        self.assertEqual(q_alice["text"], "Hardening question?")
        self.assertEqual(q_bob["text"], "Hardening question?")

    def test_malformed_json_ignored_without_disconnecting_players(self) -> None:
        alice = self._connect_player("alice")
        alice.sock.sendall(b"{not valid json\n")

        bob = self._connect_player("bob")
        alice.read_until("lobby_update")

        self.assertTrue(self.app.start_game())
        q_alice = alice.read_until("question")[-1]
        q_bob = bob.read_until("question")[-1]
        self.assertEqual(q_alice["index"], 0)
        self.assertEqual(q_bob["index"], 0)

    def test_duplicate_nickname_returns_join_error(self) -> None:
        alice = self._connect_player("Alice")

        duplicate = GameClient(self.app.address)
        self.addCleanup(duplicate.close)
        duplicate.send({"type": "join", "nickname": "  alice  "})
        err = duplicate.read_until("join_error")[-1]
        self.assertIn("taken", str(err["reason"]).lower())

        # Original player remains in lobby; a distinct second player can still join.
        bob = self._connect_player("bob")
        lobby = alice.read_until("lobby_update")[-1]
        self.assertEqual(lobby["players"], ["Alice", "bob"])

    def test_first_answer_wins_and_late_answer_ignored(self) -> None:
        alice = self._connect_player("alice")
        bob = self._connect_player("bob")
        alice.read_until("lobby_update")

        self.assertTrue(self.app.start_game())
        alice.read_until("question")
        bob.read_until("question")

        # Alice sends correct answer first, then immediately tries to overwrite with wrong choice.
        alice.send({"type": "answer", "question_index": 0, "choice": 0})
        alice.send({"type": "answer", "question_index": 0, "choice": 1})
        bob.send({"type": "answer", "question_index": 0, "choice": 1})

        alice_res = alice.read_until("result")[-1]
        self.assertTrue(alice_res["correct"])
        self.assertGreater(alice_res["points"], 0)

        alice.read_until("game_over")
        bob.read_until("game_over")

        # Late/stale answer after round closure must not crash or trigger extra results.
        alice.send({"type": "answer", "question_index": 0, "choice": 0})
        with self.assertRaises(AssertionError):
            alice.read_until("result", timeout=0.2)

    def test_rapid_connect_disconnect_churn(self) -> None:
        for _ in range(10):
            sock = socket.create_connection(self.app.address, timeout=2.0)
            sock.close()

        alice = self._connect_player("alice")
        bob = self._connect_player("bob")
        alice.read_until("lobby_update")
        self.assertTrue(self.app.start_game())
        alice.read_until("question")
        bob.read_until("question")

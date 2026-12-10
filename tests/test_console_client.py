"""Unit and real-socket integration tests for ``tools.console_client``."""

from __future__ import annotations

import contextlib
import io
import queue
import threading
import time
import unittest

from common.config import ServerConfig
from server.app import ServerApp
from server.questions import Question
from tools.console_client import ConsoleClient, build_parser


class ParserTests(unittest.TestCase):
    def test_parses_host_port_and_nickname(self) -> None:
        args = build_parser().parse_args(
            ["--host", "192.168.1.10", "--port", "6000", "--nickname", "alice"]
        )

        self.assertEqual(args.host, "192.168.1.10")
        self.assertEqual(args.port, 6000)
        self.assertEqual(args.nickname, "alice")

    def test_rejects_invalid_port(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                build_parser().parse_args(["--port", "70000"])
        self.assertEqual(caught.exception.code, 2)


class ConsoleClientIntegrationTests(unittest.TestCase):
    def _start_server(
        self,
        *,
        min_players: int = 1,
        questions: list[Question] | None = None,
    ) -> ServerApp:
        bank = questions or [
            Question(
                text="First?",
                choices=("Alpha", "Beta"),
                correct=0,
                time_limit=5,
            ),
            Question(
                text="Second?",
                choices=("Gamma", "Delta"),
                correct=1,
                time_limit=5,
            ),
        ]
        config = ServerConfig(
            host="127.0.0.1",
            port=0,
            min_players=min_players,
            intermission_seconds=0.0,
            heartbeat_interval=0.1,
            heartbeat_timeout=2.0,
            send_timeout=1.0,
        )
        app = ServerApp(config, questions=bank)
        with contextlib.redirect_stdout(io.StringIO()):
            app.start()
        self.addCleanup(app.shutdown)
        return app

    @staticmethod
    def _wait_until(predicate, timeout: float = 3.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.02)
        raise AssertionError("condition was not met before timeout")

    def test_duplicate_nickname_returns_error_exit_code(self) -> None:
        app = self._start_server(min_players=1)
        host, port = app.address

        first_inputs: queue.Queue[str] = queue.Queue()
        first_client = ConsoleClient(
            host,
            port,
            "alice",
            input_func=lambda _prompt: first_inputs.get(),
            output_func=lambda _line: None,
        )
        first_thread = threading.Thread(target=first_client.run, daemon=True)
        first_thread.start()
        self.addCleanup(lambda: (first_inputs.put("q"), first_thread.join(2.0)))

        self._wait_until(lambda: "| players: 1 |" in app.status_text())

        dup_lines: list[str] = []
        dup_client = ConsoleClient(
            host,
            port,
            "ALICE",
            input_func=lambda _prompt: "q",
            output_func=dup_lines.append,
        )
        exit_code = dup_client.run()

        self.assertEqual(exit_code, 1)
        self.assertTrue(
            any("Nickname already taken" in line for line in dup_lines),
            f"unexpected output: {dup_lines!r}",
        )

    def test_two_console_clients_play_a_full_game(self) -> None:
        app = self._start_server(min_players=2)
        host, port = app.address

        alice_inputs: queue.Queue[str] = queue.Queue()
        bob_inputs: queue.Queue[str] = queue.Queue()
        alice_lines: list[str] = []
        bob_lines: list[str] = []
        results: list[int] = []

        alice = ConsoleClient(
            host,
            port,
            "alice",
            input_func=lambda _prompt: alice_inputs.get(),
            output_func=alice_lines.append,
        )
        bob = ConsoleClient(
            host,
            port,
            "bob",
            input_func=lambda _prompt: bob_inputs.get(),
            output_func=bob_lines.append,
        )

        alice_thread = threading.Thread(
            target=lambda: results.append(alice.run()), daemon=True
        )
        bob_thread = threading.Thread(
            target=lambda: results.append(bob.run()), daemon=True
        )
        alice_thread.start()
        bob_thread.start()
        self.addCleanup(
            lambda: (
                alice_inputs.put("q"),
                bob_inputs.put("q"),
                alice_thread.join(2.0),
                bob_thread.join(2.0),
            )
        )

        self._wait_until(
            lambda: "| players: 2 |" in app.status_text()
            and any("Joined as alice" in line for line in alice_lines)
            and any("Joined as bob" in line for line in bob_lines)
        )

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(app.start_game())

        self._wait_until(
            lambda: any("Question 1/2" in line for line in alice_lines)
            and any("Question 1/2" in line for line in bob_lines)
        )
        # Invalid local entries are rejected without crashing before a valid 1-based answer.
        alice_inputs.put("not-a-number")
        alice_inputs.put("9")
        alice_inputs.put("1")
        bob_inputs.put("2")

        self._wait_until(
            lambda: any("Question 2/2" in line for line in alice_lines)
            and any("Question 2/2" in line for line in bob_lines)
        )
        alice_inputs.put("2")
        bob_inputs.put("2")

        self._wait_until(
            lambda: any("Game over" in line for line in alice_lines)
            and any("Game over" in line for line in bob_lines)
        )

        alice_inputs.put("q")
        bob_inputs.put("q")
        alice_thread.join(timeout=2.0)
        bob_thread.join(timeout=2.0)

        self.assertEqual(results, [0, 0])
        self.assertTrue(any("Invalid choice" in line for line in alice_lines))
        self.assertTrue(any("Correct" in line for line in alice_lines))
        self.assertTrue(any("Leaderboard" in line for line in alice_lines))
        self.assertTrue(any("#1 alice" in line for line in alice_lines))

"""Unit tests for the server listener, console, and shutdown path."""

from __future__ import annotations

import contextlib
import io
import socket
import time
import unittest

from common.config import ServerConfig
from server.app import (
    ServerApp,
    ServerStartError,
    connection_hints,
    create_listener,
    startup_lines,
)


class StartupBannerTests(unittest.TestCase):
    def test_startup_lines_list_each_connection_hint(self) -> None:
        lines = startup_lines(
            "0.0.0.0",
            5555,
            ["127.0.0.1", "192.168.1.20"],
        )

        self.assertEqual(lines[0], "LANswer server listening on 0.0.0.0:5555")
        self.assertEqual(lines[1], "Players can connect to:")
        self.assertIn("  127.0.0.1:5555", lines)
        self.assertIn("  192.168.1.20:5555", lines)
        self.assertEqual(lines[-1], "Type 'help' for console commands.")

    def test_connection_hints_for_specific_host(self) -> None:
        self.assertEqual(connection_hints("127.0.0.1"), ["127.0.0.1"])

    def test_wildcard_hints_include_loopback(self) -> None:
        hints = connection_hints("0.0.0.0")

        self.assertIn("127.0.0.1", hints)
        self.assertEqual(len(hints), len(set(hints)))


class ListenerTests(unittest.TestCase):
    def test_listener_binds_ephemeral_port(self) -> None:
        listener = create_listener(ServerConfig(host="127.0.0.1", port=0))
        try:
            host, port = listener.getsockname()[:2]
        finally:
            listener.close()

        self.assertEqual(host, "127.0.0.1")
        self.assertGreater(port, 0)

    def test_port_in_use_raises_clear_error(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
            blocker.bind(("127.0.0.1", 0))
            blocker.listen()
            port = blocker.getsockname()[1]

            with self.assertRaises(ServerStartError) as caught:
                create_listener(ServerConfig(host="127.0.0.1", port=port))

        message = str(caught.exception)
        self.assertIn("could not listen", message)
        self.assertIn("another server", message)


class ServerAppTests(unittest.TestCase):
    def test_accepts_raw_connection_and_shuts_down(self) -> None:
        app = ServerApp(ServerConfig(host="127.0.0.1", port=0))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            app.start()
        try:
            host, port = app.address
            with socket.create_connection((host, port), timeout=2.0):
                self._wait_for_clients(app, 1)
                self.assertEqual(app.client_count, 1)
        finally:
            app.shutdown()

        self.assertIn("LANswer server listening", output.getvalue())

    def test_console_help_status_and_quit(self) -> None:
        commands = iter(["help", "status", "quit"])
        app = ServerApp(
            ServerConfig(host="127.0.0.1", port=0),
            input_func=lambda _prompt: next(commands),
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exit_code = app.run()
        text = output.getvalue()

        self.assertEqual(exit_code, 0)
        self.assertIn("Commands:", text)
        self.assertIn("clients: 0", text)
        self.assertIn("Server stopped.", text)

    def test_console_eof_shuts_down_cleanly(self) -> None:
        def raise_eof(_prompt: str) -> str:
            raise EOFError

        app = ServerApp(
            ServerConfig(host="127.0.0.1", port=0),
            input_func=raise_eof,
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exit_code = app.run()

        self.assertEqual(exit_code, 0)
        self.assertIn("Server stopped.", output.getvalue())

    def test_start_game_requires_minimum_players(self) -> None:
        app = ServerApp(
            ServerConfig(host="127.0.0.1", port=0, min_players=2)
        )
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            started = app.start_game()

        self.assertFalse(started)
        self.assertIn("Need at least 2 player(s)", output.getvalue())
        self.assertIn("phase: LOBBY", app.status_text())

    @staticmethod
    def _wait_for_clients(app: ServerApp, expected: int) -> None:
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if app.client_count >= expected:
                return
            time.sleep(0.01)
        raise AssertionError(
            f"expected {expected} client(s), got {app.client_count}"
        )

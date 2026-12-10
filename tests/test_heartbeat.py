"""Integration tests for heartbeat pings and stale-client cleanup."""

from __future__ import annotations

import contextlib
import io
import socket
import time
import unittest
from collections.abc import Callable

from common.config import ServerConfig
from common.protocol import LineFramer, encode_message
from server.app import ServerApp

INTERVAL = 0.05
TIMEOUT = 0.3
Message = dict[str, object]


class HeartbeatTests(unittest.TestCase):
    def start_server(self) -> ServerApp:
        config = ServerConfig(
            host="127.0.0.1",
            port=0,
            heartbeat_interval=INTERVAL,
            heartbeat_timeout=TIMEOUT,
            send_timeout=0.5,
        )
        app = ServerApp(config)
        with contextlib.redirect_stdout(io.StringIO()):
            app.start()
        self.addCleanup(app.shutdown)
        return app

    def join(self, app: ServerApp, nickname: str) -> tuple[socket.socket, LineFramer]:
        sock = socket.create_connection(app.address, timeout=2.0)
        self.addCleanup(sock.close)
        framer = LineFramer()
        sock.sendall(encode_message({"type": "join", "nickname": nickname}))
        self._read_until(
            sock,
            framer,
            lambda messages: any(m.get("type") == "join_ok" for m in messages),
        )
        return sock, framer

    def _read_until(
        self,
        sock: socket.socket,
        framer: LineFramer,
        predicate: Callable[[list[Message]], bool],
        *,
        pong: bool = False,
        timeout: float = 3.0,
    ) -> list[Message]:
        messages: list[Message] = []
        deadline = time.monotonic() + timeout
        sock.settimeout(0.05)
        while time.monotonic() < deadline:
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            for message in framer.feed(chunk):
                messages.append(message)
                if pong and message.get("type") == "ping":
                    sock.sendall(encode_message({"type": "pong"}))
            if predicate(messages):
                break
        return messages

    def _wait_until(
        self,
        predicate: Callable[[], bool],
        timeout: float = 2.0,
    ) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.01)
        raise AssertionError("condition was not met before the timeout")

    def test_silent_client_is_removed_and_others_notified(self) -> None:
        app = self.start_server()
        observer, observer_framer = self.join(app, "observer")
        self.join(app, "silent")

        def removed_and_updated(seen: list[Message]) -> bool:
            left_at = next(
                (
                    index
                    for index, message in enumerate(seen)
                    if message.get("type") == "player_left"
                ),
                None,
            )
            if left_at is None:
                return False
            return any(
                message.get("type") == "lobby_update"
                and message.get("players") == ["observer"]
                for message in seen[left_at + 1 :]
            )

        messages = self._read_until(
            observer,
            observer_framer,
            removed_and_updated,
            pong=True,
        )

        left = [m for m in messages if m.get("type") == "player_left"]
        updates = [m for m in messages if m.get("type") == "lobby_update"]
        self.assertEqual(len(left), 1)
        self.assertEqual(left[0]["nickname"], "silent")
        self.assertEqual(left[0]["reason"], "disconnected")
        self.assertEqual(updates[-1]["players"], ["observer"])
        self._wait_until(lambda: app.client_count == 1)
        self.assertIn("players: 1", app.status_text())

    def test_pong_keeps_client_alive_past_timeout(self) -> None:
        app = self.start_server()
        ponger, framer = self.join(app, "ponger")

        messages = self._read_until(
            ponger,
            framer,
            lambda _messages: False,
            pong=True,
            timeout=TIMEOUT * 2.5,
        )

        self.assertTrue(any(m.get("type") == "ping" for m in messages))
        self.assertFalse(any(m.get("type") == "player_left" for m in messages))
        self.assertEqual(app.client_count, 1)
        self.assertIn("players: 1", app.status_text())

    def test_unjoined_silent_connection_is_closed(self) -> None:
        app = self.start_server()
        sock = socket.create_connection(app.address, timeout=2.0)
        self.addCleanup(sock.close)

        self._wait_until(lambda: app.client_count == 1)
        self._wait_until(lambda: app.client_count == 0)

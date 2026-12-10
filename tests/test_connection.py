"""Unit tests for ClientConnection framing, sends, and disconnect handling."""

from __future__ import annotations

import socket
import time
import unittest

from server.connection import ClientConnection


def _wait_for(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition was not met before the timeout")


def _recv_line(sock: socket.socket) -> bytes:
    data = bytearray()
    while not data.endswith(b"\n"):
        chunk = sock.recv(1024)
        if not chunk:
            break
        data.extend(chunk)
    return bytes(data)


class ClientConnectionTests(unittest.TestCase):
    def make_connection(self):
        server_sock, peer = socket.socketpair()
        peer.settimeout(2.0)
        messages: list[dict[str, object]] = []
        disconnected: list[ClientConnection] = []
        connection = ClientConnection(
            server_sock,
            ("peer", 0),
            on_message=lambda _conn, message: messages.append(message),
            on_disconnect=disconnected.append,
            send_timeout=1.0,
        )
        self.addCleanup(peer.close)
        self.addCleanup(connection.close)
        connection.start()
        return connection, peer, messages, disconnected

    def test_decodes_coalesced_inbound_messages(self) -> None:
        _, peer, messages, _ = self.make_connection()
        peer.sendall(
            b'{"type":"join","nickname":"alice"}\n'
            b'{"type":"pong"}\n'
        )

        _wait_for(lambda: len(messages) == 2)

        self.assertEqual(
            messages,
            [{"type": "join", "nickname": "alice"}, {"type": "pong"}],
        )

    def test_send_writes_one_json_line(self) -> None:
        connection, peer, _, _ = self.make_connection()

        self.assertTrue(connection.send({"type": "ping"}))
        self.assertEqual(_recv_line(peer), b'{"type":"ping"}\n')

    def test_peer_close_notifies_once(self) -> None:
        connection, peer, _, disconnected = self.make_connection()
        peer.close()

        _wait_for(lambda: len(disconnected) == 1)
        connection.close()

        self.assertEqual(len(disconnected), 1)
        self.assertTrue(connection.is_closed)

    def test_close_is_idempotent(self) -> None:
        connection, _, _, disconnected = self.make_connection()

        connection.close()
        connection.close()

        self.assertEqual(len(disconnected), 1)

    def test_send_after_close_returns_false(self) -> None:
        connection, _, _, _ = self.make_connection()

        connection.close()

        self.assertFalse(connection.send({"type": "ping"}))

    def test_inbound_message_marks_activity(self) -> None:
        connection, peer, messages, _ = self.make_connection()
        before = connection.last_activity
        time.sleep(0.02)

        peer.sendall(b'{"type":"pong"}\n')

        _wait_for(lambda: connection.last_activity > before)
        self.assertEqual(messages, [{"type": "pong"}])

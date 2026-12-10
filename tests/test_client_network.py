"""Tests for the client network transport layer (``client.network``)."""

from __future__ import annotations

import queue
import socket
import threading
import time
import unittest

from common.protocol import LineFramer, encode_message
from client.network import ClientNetwork


class DummyServer:
    """Minimal TCP server for testing ``ClientNetwork`` in isolation."""

    def __init__(self) -> None:
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(4)
        self._listener.settimeout(0.5)
        self.address = self._listener.getsockname()[:2]
        self.accepted = threading.Event()
        self.received: queue.Queue[dict[str, object]] = queue.Queue()
        self._client: socket.socket | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        framer = LineFramer()
        while not self._stop.is_set():
            try:
                client, _ = self._listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self._client = client
            client.settimeout(0.2)
            self.accepted.set()
            while not self._stop.is_set():
                try:
                    chunk = client.recv(4096)
                except socket.timeout:
                    continue
                except OSError:
                    return
                if not chunk:
                    return
                for msg in framer.feed(chunk):
                    self.received.put(msg)
            return

    def send(self, message: dict[str, object]) -> None:
        assert self.accepted.wait(timeout=2.0)
        assert self._client is not None
        self._client.sendall(encode_message(message))

    def close_client(self) -> None:
        if self._client is not None:
            try:
                self._client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._client.close()
            self._client = None

    def close(self) -> None:
        self._stop.set()
        self.close_client()
        try:
            self._listener.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)


class ClientNetworkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = DummyServer()
        self.addCleanup(self.server.close)

    def _wait_event(
        self,
        network: ClientNetwork,
        expected_type: str,
        timeout: float = 2.0,
    ) -> dict[str, object]:
        deadline = time.monotonic() + timeout
        seen: list[dict[str, object]] = []
        while time.monotonic() < deadline:
            remaining = max(0.01, deadline - time.monotonic())
            try:
                event = network.events.get(timeout=min(0.1, remaining))
            except queue.Empty:
                continue
            seen.append(event)
            if event.get("type") == expected_type:
                return event
        self.fail(f"timed out waiting for {expected_type!r}; saw {seen!r}")

    def test_join_question_answer_and_result_flow(self) -> None:
        network = ClientNetwork()
        self.addCleanup(network.close)

        network.connect(*self.server.address, "alice")
        join_msg = self.server.received.get(timeout=2.0)
        self.assertEqual(join_msg, {"type": "join", "nickname": "alice"})

        self.server.send({"type": "join_ok", "nickname": "alice", "player_count": 1})
        join_ok = self._wait_event(network, "join_ok")
        self.assertEqual(join_ok["nickname"], "alice")

        self.server.send(
            {
                "type": "question",
                "index": 0,
                "total": 1,
                "text": "Q1?",
                "choices": ["A", "B"],
                "time_limit": 10,
            }
        )
        question = self._wait_event(network, "question")
        self.assertEqual(question["text"], "Q1?")

        network.send_answer(0, 1)
        answer_msg = self.server.received.get(timeout=2.0)
        self.assertEqual(
            answer_msg,
            {"type": "answer", "question_index": 0, "choice": 1},
        )

        self.server.send(
            {
                "type": "result",
                "question_index": 0,
                "correct": True,
                "points": 900,
                "total_score": 900,
            }
        )
        result = self._wait_event(network, "result")
        self.assertTrue(result["correct"])
        self.assertEqual(result["points"], 900)

    def test_auto_pongs_without_forwarding_ping_to_ui_queue(self) -> None:
        network = ClientNetwork()
        self.addCleanup(network.close)

        network.connect(*self.server.address, "alice")
        self.server.received.get(timeout=2.0)  # join

        self.server.send({"type": "ping"})
        pong_msg = self.server.received.get(timeout=2.0)
        self.assertEqual(pong_msg, {"type": "pong"})

        self.server.send({"type": "lobby_update", "players": ["alice"]})
        event = network.events.get(timeout=2.0)
        self.assertEqual(event["type"], "lobby_update")

    def test_server_close_emits_single_disconnected_event(self) -> None:
        network = ClientNetwork()
        self.addCleanup(network.close)

        network.connect(*self.server.address, "alice")
        self.server.received.get(timeout=2.0)
        self.server.close_client()

        event = self._wait_event(network, "disconnected")
        self.assertIn("reason", event)
        time.sleep(0.05)
        self.assertTrue(network.events.empty())

    def test_connection_failure_emits_disconnected_without_raising(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            unused_port = probe.getsockname()[1]

        network = ClientNetwork(connect_timeout=0.5)
        self.addCleanup(network.close)
        network.connect("127.0.0.1", unused_port, "alice")

        event = self._wait_event(network, "disconnected", timeout=2.0)
        self.assertIn("Could not connect", str(event["reason"]))

    def test_liveness_timeout_emits_disconnected(self) -> None:
        network = ClientNetwork(liveness_timeout=0.15)
        self.addCleanup(network.close)

        network.connect(*self.server.address, "alice")
        self.server.received.get(timeout=2.0)

        event = self._wait_event(network, "disconnected", timeout=2.0)
        self.assertIn("timed out", str(event["reason"]).lower())

    def test_poll_events_drains_queue_and_close_is_idempotent(self) -> None:
        network = ClientNetwork()
        network.connect(*self.server.address, "alice")
        self.server.received.get(timeout=2.0)

        self.server.send({"type": "join_ok", "nickname": "alice", "player_count": 1})
        self.server.send({"type": "lobby_update", "players": ["alice"]})
        time.sleep(0.05)

        drained = network.poll_events()
        self.assertEqual([e["type"] for e in drained], ["join_ok", "lobby_update"])
        self.assertEqual(network.poll_events(), [])

        network.close()
        network.close()
        self.assertFalse(network.is_connected)

"""Tests for read-only host display handshake, fanout isolation, and UI (Task 3.8)."""

from __future__ import annotations

import gc
import io
import json
import queue
import socket
import time
import tkinter as tk
import unittest
from typing import Any

from common.config import ServerConfig
from common.protocol import LineFramer, send_message
from server.app import ServerApp
from server.questions import Question


def _make_questions() -> list[Question]:
    return [
        Question(
            text="Which protocol is reliable?",
            choices=("UDP", "TCP", "ICMP"),
            correct=1,
            time_limit=1,
        )
    ]


class _TestClient:
    """Minimal raw TCP JSON-lines client for server isolation tests."""

    def __init__(self, host: str, port: int) -> None:
        self.sock = socket.create_connection((host, port), timeout=2.0)
        self.sock.settimeout(2.0)
        self.framer = LineFramer()
        self.inbox: list[dict[str, Any]] = []

    def send(self, payload: dict[str, Any]) -> None:
        send_message(self.sock, payload)

    def read_until(self, target_type: str, *, timeout: float = 3.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for idx, msg in enumerate(self.inbox):
                if msg.get("type") == target_type:
                    return self.inbox.pop(idx)
            chunk = self.sock.recv(4096)
            if not chunk:
                raise AssertionError(f"Connection closed before {target_type!r}")
            for msg in self.framer.feed(chunk):
                if msg.get("type") == "ping":
                    self.send({"type": "pong"})
                    continue
                self.inbox.append(msg)
        raise AssertionError(f"Timed out waiting for {target_type!r}")

    def drain_briefly(self, seconds: float = 0.2) -> list[dict[str, Any]]:
        self.sock.settimeout(seconds)
        try:
            while True:
                try:
                    chunk = self.sock.recv(4096)
                except TimeoutError:
                    break
                if not chunk:
                    break
                for msg in self.framer.feed(chunk):
                    if msg.get("type") == "ping":
                        self.send({"type": "pong"})
                        continue
                    self.inbox.append(msg)
        finally:
            self.sock.settimeout(2.0)
        drained = list(self.inbox)
        self.inbox.clear()
        return drained

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class DisplayServerIsolationTests(unittest.TestCase):
    def setUp(self) -> None:
        config = ServerConfig(
            host="127.0.0.1",
            port=0,
            min_players=1,
            max_players=1,
            intermission_seconds=0.05,
        )
        self.server = ServerApp(
            config,
            questions=_make_questions(),
            input_func=lambda _prompt="": (_ for _ in ()).throw(EOFError),
        )
        self.server.start()
        self.port = self.server.address[1]
        self.addCleanup(self.server.shutdown)

    def test_display_join_skips_player_slot_and_never_receives_result(self) -> None:
        display = _TestClient("127.0.0.1", self.port)
        self.addCleanup(display.close)
        display.send({"type": "display_join"})
        display_ok = display.read_until("display_ok")
        self.assertEqual(display_ok["players"], [])
        self.assertIn("| players: 0 |", self.server.status_text())

        # max_players=1 still allows a real player to join.
        player = _TestClient("127.0.0.1", self.port)
        self.addCleanup(player.close)
        player.send({"type": "join", "nickname": "alice"})
        player.read_until("join_ok")
        lobby = display.read_until("lobby_update")
        self.assertEqual(lobby["players"], ["alice"])

        self.assertTrue(self.server.start_game())
        q_player = player.read_until("question")
        q_display = display.read_until("question")
        self.assertEqual(q_display["text"], q_player["text"])

        player.send({"type": "answer", "question_index": 0, "choice": 1})
        result = player.read_until("result")
        self.assertTrue(result["correct"])
        player.read_until("leaderboard")
        player.read_until("game_over")

        lb_display = display.read_until("leaderboard")
        self.assertEqual(lb_display["correct_choice"], 1)
        go_display = display.read_until("game_over")
        self.assertEqual(go_display["standings"][0]["nickname"], "alice")
        remaining = display.drain_briefly(0.15)
        self.assertFalse(any(msg.get("type") == "result" for msg in remaining))

    def test_display_disconnect_does_not_notify_or_remove_players(self) -> None:
        player = _TestClient("127.0.0.1", self.port)
        self.addCleanup(player.close)
        player.send({"type": "join", "nickname": "alice"})
        player.read_until("join_ok")
        player.read_until("lobby_update")

        display = _TestClient("127.0.0.1", self.port)
        display.send({"type": "display_join"})
        display.read_until("display_ok")
        display.close()

        time.sleep(0.15)
        self.assertIn("| players: 1 |", self.server.status_text())
        remaining = player.drain_briefly(0.15)
        self.assertFalse(any(msg.get("type") == "player_left" for msg in remaining))

    def test_role_conflicts_return_join_error(self) -> None:
        display = _TestClient("127.0.0.1", self.port)
        self.addCleanup(display.close)
        display.send({"type": "display_join"})
        display.read_until("display_ok")
        display.send({"type": "join", "nickname": "alice"})
        err = display.read_until("join_error")
        self.assertIn("display", err["reason"].lower())

    def test_display_can_terminate_active_game_and_players_cannot(self) -> None:
        display = _TestClient("127.0.0.1", self.port)
        self.addCleanup(display.close)
        display.send({"type": "display_join"})
        display.read_until("display_ok")

        # Terminating while idle in lobby returns terminate_error.
        display.send({"type": "terminate_game"})
        idle_err = display.read_until("terminate_error")
        self.assertIn("no game", idle_err["reason"].lower())

        player = _TestClient("127.0.0.1", self.port)
        self.addCleanup(player.close)
        player.send({"type": "join", "nickname": "alice"})
        player.read_until("join_ok")
        display.read_until("lobby_update")

        # Start a game with a longer question window so we terminate mid-question.
        self.server._game = type(self.server._game)(
            [
                Question(
                    text="Long question",
                    choices=("A", "B"),
                    correct=0,
                    time_limit=30,
                )
            ]
        )
        display.send({"type": "start_game"})
        player.read_until("question")
        display.read_until("question")

        # Regular player cannot terminate the game.
        player.send({"type": "terminate_game"})
        player_err = player.read_until("terminate_error")
        self.assertIn("host display", player_err["reason"].lower())

        # Localhost host display terminates immediately and returns server to lobby.
        display.send({"type": "terminate_game"})
        go_player = player.read_until("game_over")
        go_display = display.read_until("game_over")
        self.assertTrue(go_player.get("terminated"))
        self.assertTrue(go_display.get("terminated"))
        self.assertIn("terminated", str(go_player.get("reason", "")).lower())
        player.read_until("lobby_update")
        display.read_until("lobby_update")
        self.assertIn("phase: LOBBY", self.server.status_text())


class FakeDisplayNetwork:
    def __init__(self) -> None:
        self.events: queue.Queue[dict[str, Any]] = queue.Queue()
        self.display_connect_calls: list[tuple[str, int]] = []
        self.start_game_calls = 0
        self.terminate_game_calls = 0
        self.closed = False

    def connect_display(self, host: str, port: int) -> None:
        self.display_connect_calls.append((host, port))

    def start_game(self) -> None:
        self.start_game_calls += 1

    def terminate_game(self) -> None:
        self.terminate_game_calls += 1

    def poll_events(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        while True:
            try:
                items.append(self.events.get_nowait())
            except queue.Empty:
                return items

    def close(self) -> None:
        self.closed = True


class HostDisplayUITests(unittest.TestCase):
    def setUp(self) -> None:
        from client.ui.host_display import HostDisplayApp

        self.root = tk.Tk()
        self.root.withdraw()
        self.network = FakeDisplayNetwork()
        self.app = HostDisplayApp(
            self.root,
            network=self.network,
            host="127.0.0.1",
            port=5555,
        )
        self.addCleanup(self._cleanup)

    def _cleanup(self) -> None:
        try:
            self.app.on_close()
        except tk.TclError:
            pass
        self.app = None  # type: ignore[assignment]
        self.root = None  # type: ignore[assignment]
        gc.collect()

    def test_host_display_mirrors_full_game_and_disconnect(self) -> None:
        self.app.connect_button.invoke()
        self.assertEqual(self.network.display_connect_calls, [("127.0.0.1", 5555)])

        self.network.events.put({"type": "display_ok", "players": ["alice", "bob"]})
        self.app.process_events()
        self.assertIs(self.app.current_screen, self.app.lobby_screen)
        self.assertEqual(
            list(self.app.lobby_screen.player_listbox.get(0, tk.END)),
            ["alice", "bob"],
        )

        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 2,
                "text": "What is TCP?",
                "choices": ["Protocol", "Database"],
                "time_limit": 10,
            }
        )
        self.app.process_events()
        self.assertIs(self.app.current_screen, self.app.question_screen)
        self.assertEqual(self.app.question_screen.question_var.get(), "What is TCP?")
        self.assertIn("Protocol", self.app.question_screen.choices_var.get())

        self.network.events.put(
            {
                "type": "leaderboard",
                "question_index": 0,
                "correct_choice": 0,
                "standings": [{"nickname": "alice", "score": 900}],
            }
        )
        self.app.process_events()
        self.assertIs(self.app.current_screen, self.app.leaderboard_screen)
        self.assertIsNone(self.app.question_screen._countdown_after_id)
        self.assertIn("Protocol [correct]", self.app.leaderboard_screen.correct_choice_var.get())

        self.network.events.put(
            {
                "type": "game_over",
                "standings": [{"nickname": "alice", "score": 900, "rank": 1}],
            }
        )
        self.app.process_events()
        self.assertIs(self.app.current_screen, self.app.game_over_screen)

        self.network.events.put({"type": "disconnected", "reason": "Server stopped"})
        self.app.process_events()
        self.assertIs(self.app.current_screen, self.app.connect_screen)
        self.assertIn("Server stopped", self.app.status_var.get())

    def test_host_display_start_game_error_and_reenable_after_game_over(self) -> None:
        self.app.connect_button.invoke()
        self.network.events.put({"type": "display_ok", "players": ["alice"]})
        self.app.process_events()

        self.app.start_button.invoke()
        # Double-click while pending must not send a second start_game request.
        self.app.submit_start()
        self.assertEqual(self.network.start_game_calls, 1)
        self.assertEqual(str(self.app.start_button["state"]), "disabled")

        self.network.events.put(
            {"type": "start_error", "reason": "Need at least 2 player(s) to start."}
        )
        self.app.process_events()
        self.assertEqual(str(self.app.start_button["state"]), "normal")
        self.assertIn("2 player", self.app.lobby_screen.notice_var.get())

        # Starting a round and finishing must leave Start Game ready for the next round.
        self.app.start_button.invoke()
        self.assertEqual(self.network.start_game_calls, 2)
        self.network.events.put(
            {
                "type": "game_over",
                "standings": [{"nickname": "alice", "score": 1000, "rank": 1}],
            }
        )
        self.app.process_events()
        self.app.game_over_screen.back_button.invoke()
        self.assertIs(self.app.current_screen, self.app.lobby_screen)
        self.assertEqual(str(self.app.start_button["state"]), "normal")

    def test_host_display_connect_validation_and_double_submit_guard(self) -> None:
        self.app.host_var.set("   ")
        self.app.submit_connect()
        self.assertEqual(self.network.display_connect_calls, [])
        self.assertIn("host", self.app.status_var.get().lower())

        self.app.host_var.set("127.0.0.1")
        self.app.port_var.set("70000")
        self.app.submit_connect()
        self.assertEqual(self.network.display_connect_calls, [])
        self.assertIn("port", self.app.status_var.get().lower())

        self.app.port_var.set("5555")
        self.app.submit_connect()
        self.app.submit_connect()
        self.assertEqual(self.network.display_connect_calls, [("127.0.0.1", 5555)])

    def test_host_display_terminate_inline_confirm_error_and_game_over(self) -> None:
        self.app.connect_button.invoke()
        self.network.events.put({"type": "display_ok", "players": ["alice"]})
        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 2,
                "text": "Active Q",
                "choices": ["A", "B"],
                "time_limit": 15,
            }
        )
        self.app.process_events()

        # First click opens inline confirmation without sending terminate_game.
        self.app.terminate_button.invoke()
        self.assertTrue(self.app._terminate_confirming)
        self.assertEqual(self.network.terminate_game_calls, 0)

        # Cancel dismisses confirmation cleanly.
        self.app.cancel_terminate_button.invoke()
        self.assertFalse(self.app._terminate_confirming)
        self.assertEqual(self.app.host_action_var.get(), "")

        # Confirm sends terminate_game once and guards double-click.
        self.app.terminate_button.invoke()
        self.app.confirm_terminate_button.invoke()
        self.app.submit_terminate()
        self.assertEqual(self.network.terminate_game_calls, 1)

        # Server error resets bar and displays reason.
        self.network.events.put(
            {"type": "terminate_error", "reason": "No game is currently running."}
        )
        self.app.process_events()
        self.assertIn("no game", self.app.host_action_var.get().lower())
        self.assertEqual(str(self.app.terminate_button["state"]), "normal")

        # Terminated game_over renders terminated banner and re-enables Start Game.
        self.network.events.put(
            {
                "type": "game_over",
                "terminated": True,
                "reason": "Game terminated by host.",
                "standings": [{"nickname": "alice", "score": 300, "rank": 1}],
            }
        )
        self.app.process_events()
        self.assertIs(self.app.current_screen, self.app.game_over_screen)
        self.assertEqual(self.app.game_over_screen.title_var.get(), "Game Terminated")
        self.assertEqual(str(self.app.start_button["state"]), "normal")

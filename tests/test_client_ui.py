"""Tests for the plain Tkinter client shell and Connect screen (Task 3.2)."""

from __future__ import annotations

import gc
import queue
import tkinter as tk
import unittest

from client.ui.app import QuizClientApp
from common.config import DEFAULT_CLIENT_HOST, DEFAULT_PORT


class FakeNetwork:
    """In-memory stand-in for ``ClientNetwork`` for deterministic UI tests."""

    def __init__(self) -> None:
        self.events: queue.Queue[dict[str, object]] = queue.Queue()
        self.connect_calls: list[tuple[str, int, str]] = []
        self.answer_calls: list[tuple[int, int]] = []
        self.closed = False

    def connect(self, host: str, port: int, nickname: str) -> None:
        self.connect_calls.append((host, port, nickname))

    def send_answer(self, question_index: int, choice: int) -> None:
        self.answer_calls.append((question_index, choice))

    def poll_events(self) -> list[dict[str, object]]:
        drained: list[dict[str, object]] = []
        while True:
            try:
                drained.append(self.events.get_nowait())
            except queue.Empty:
                return drained

    def close(self) -> None:
        self.closed = True


class _TkAppTestCase(unittest.TestCase):
    """Base test case that initializes and cleanly collects Tk state."""

    def setUp(self) -> None:
        self.root = tk.Tk()
        self.root.withdraw()
        self.network = FakeNetwork()
        self.app = QuizClientApp(
            self.root,
            network=self.network,
            host=DEFAULT_CLIENT_HOST,
            port=DEFAULT_PORT,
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


class ConnectScreenTests(_TkAppTestCase):

    def test_defaults_prefill_host_and_port(self) -> None:
        screen = self.app.connect_screen
        self.assertEqual(screen.host_var.get(), DEFAULT_CLIENT_HOST)
        self.assertEqual(screen.port_var.get(), str(DEFAULT_PORT))
        self.assertEqual(screen.nickname_var.get(), "")

    def test_invalid_inputs_block_connect_and_show_inline_errors(self) -> None:
        screen = self.app.connect_screen

        screen.host_var.set("   ")
        screen.port_var.set("5555")
        screen.nickname_var.set("alice")
        screen.submit()
        self.assertEqual(self.network.connect_calls, [])
        self.assertIn("host", screen.status_var.get().lower())

        screen.host_var.set("127.0.0.1")
        screen.port_var.set("99999")
        screen.submit()
        self.assertEqual(self.network.connect_calls, [])
        self.assertIn("port", screen.status_var.get().lower())

        screen.port_var.set("5555")
        screen.nickname_var.set("   ")
        screen.submit()
        self.assertEqual(self.network.connect_calls, [])
        self.assertIn("empty", screen.status_var.get().lower())
        self.assertEqual(str(screen.connect_button["state"]), "normal")

    def test_valid_submit_disables_button_and_handles_join_error(self) -> None:
        screen = self.app.connect_screen
        screen.host_var.set("127.0.0.1")
        screen.port_var.set("5555")
        screen.nickname_var.set(" alice ")
        screen.submit()

        self.assertEqual(self.network.connect_calls, [("127.0.0.1", 5555, "alice")])
        self.assertEqual(str(screen.connect_button["state"]), "disabled")

        self.network.events.put(
            {"type": "join_error", "reason": "Nickname already taken"}
        )
        self.app.process_events()

        self.assertEqual(str(screen.connect_button["state"]), "normal")
        self.assertEqual(screen.status_var.get(), "Nickname already taken")
        self.assertIs(self.app.current_screen, screen)

    def test_disconnected_during_join_reenables_connect_button(self) -> None:
        screen = self.app.connect_screen
        screen.nickname_var.set("alice")
        screen.submit()

        self.network.events.put(
            {"type": "disconnected", "reason": "Connection refused"}
        )
        self.app.process_events()

        self.assertEqual(str(screen.connect_button["state"]), "normal")
        self.assertEqual(screen.status_var.get(), "Connection refused")

    def test_join_ok_transitions_to_lobby_screen(self) -> None:
        screen = self.app.connect_screen
        screen.nickname_var.set("alice")
        screen.submit()

        self.network.events.put(
            {"type": "join_ok", "nickname": "alice", "player_count": 1}
        )
        self.app.process_events()

        self.assertIs(self.app.current_screen, self.app.lobby_screen)

    def test_on_close_closes_network_and_destroys_root(self) -> None:
        self.app.on_close()
        self.assertTrue(self.app.closed)
        self.assertTrue(self.network.closed)
        try:
            exists = bool(self.root.winfo_exists())
        except tk.TclError:
            exists = False
        self.assertFalse(exists)


class LobbyScreenTests(_TkAppTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.app.connect_screen.nickname_var.set("alice")
        self.app.connect_screen.submit()
        self.network.events.put(
            {"type": "join_ok", "nickname": "alice", "player_count": 1}
        )
        self.app.process_events()

    def test_lobby_update_renders_player_listbox_and_count(self) -> None:
        self.network.events.put(
            {"type": "lobby_update", "players": ["alice", "bob"]}
        )
        self.app.process_events()

        screen = self.app.lobby_screen
        self.assertEqual(list(screen.player_listbox.get(0, tk.END)), ["alice", "bob"])
        self.assertIn("2", screen.count_var.get())
        self.assertIn("Waiting", screen.status_var.get())

    def test_player_left_updates_roster_and_notice(self) -> None:
        self.network.events.put(
            {"type": "lobby_update", "players": ["alice", "bob"]}
        )
        self.network.events.put(
            {"type": "player_left", "nickname": "bob", "reason": "disconnected"}
        )
        self.app.process_events()

        screen = self.app.lobby_screen
        self.assertEqual(list(screen.player_listbox.get(0, tk.END)), ["alice"])
        self.assertIn("bob", screen.notice_var.get())

    def test_disconnect_in_lobby_returns_to_connect_with_notice(self) -> None:
        self.network.events.put(
            {"type": "disconnected", "reason": "Server closed the connection"}
        )
        self.app.process_events()

        self.assertIs(self.app.current_screen, self.app.connect_screen)
        self.assertEqual(
            self.app.connect_screen.status_var.get(),
            "Server closed the connection",
        )
        self.assertEqual(str(self.app.connect_screen.connect_button["state"]), "normal")

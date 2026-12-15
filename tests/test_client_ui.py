"""Tests for plain Tkinter client screens and QuizClientApp."""

from __future__ import annotations

import gc
import queue
import socket
import time
import tkinter as tk
import unittest

from client.network import ClientNetwork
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

    def make_clock(self) -> object | None:
        return None

    def setUp(self) -> None:
        self.root = tk.Tk()
        self.root.withdraw()
        self.network = FakeNetwork()
        clock = self.make_clock()
        kwargs: dict[str, object] = {
            "network": self.network,
            "host": DEFAULT_CLIENT_HOST,
            "port": DEFAULT_PORT,
        }
        if clock is not None:
            kwargs["clock"] = clock
        self.app = QuizClientApp(self.root, **kwargs)  # type: ignore[arg-type]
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
        self.assertEqual(screen.status_var.get(), "")
        self.assertEqual(str(screen.host_entry["state"]), "normal")

    def test_pending_state_disables_entries_and_restores_on_error(self) -> None:
        screen = self.app.connect_screen
        screen.nickname_var.set("alice")
        screen.submit()
        self.assertEqual(str(screen.host_entry["state"]), "disabled")
        self.assertEqual(str(screen.port_entry["state"]), "disabled")
        self.assertEqual(str(screen.nickname_entry["state"]), "disabled")

        screen.show_error("Server full")
        self.assertEqual(str(screen.host_entry["state"]), "normal")
        self.assertEqual(str(screen.port_entry["state"]), "normal")
        self.assertEqual(str(screen.nickname_entry["state"]), "normal")
        self.assertEqual(screen.status_var.get(), "Server full")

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


class _FakeClock:
    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now


class QuestionScreenTests(_TkAppTestCase):
    def make_clock(self) -> _FakeClock:
        self.clock = _FakeClock(100.0)
        return self.clock

    def setUp(self) -> None:
        super().setUp()
        self.app.connect_screen.nickname_var.set("alice")
        self.app.connect_screen.submit()
        self.network.events.put(
            {"type": "join_ok", "nickname": "alice", "player_count": 2}
        )
        self.app.process_events()

    def test_question_renders_text_choices_and_switches_screen(self) -> None:
        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 3,
                "text": "Which protocol does LANswer use?",
                "choices": ["UDP", "TCP", "ICMP", "HTTP"],
                "time_limit": 15,
            }
        )
        self.app.process_events()

        screen = self.app.question_screen
        self.assertIs(self.app.current_screen, screen)
        self.assertIn("Question 1 of 3", screen.progress_var.get())
        self.assertEqual(screen.question_var.get(), "Which protocol does LANswer use?")
        self.assertEqual(
            [str(btn.cget("text")) for btn in screen.choice_buttons],
            ["UDP", "TCP", "ICMP", "HTTP"],
        )
        self.assertTrue(
            all(str(btn["state"]) == "normal" for btn in screen.choice_buttons)
        )
        self.assertIn("15s", screen.countdown_var.get())

    def test_countdown_updates_via_after_250ms(self) -> None:
        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 2,
                "text": "Ping?",
                "choices": ["Yes", "No"],
                "time_limit": 10,
            }
        )
        self.app.process_events()

        screen = self.app.question_screen
        self.assertIsNotNone(screen._countdown_after_id)
        self.assertIn("10s", screen.countdown_var.get())

        self.clock.now = 104.0
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            self.root.update()
            if "6s" in screen.countdown_var.get():
                break
            time.sleep(0.02)

        self.assertIn("6s", screen.countdown_var.get())

    def test_clicking_choice_locks_all_buttons_and_sends_single_answer(self) -> None:
        self.network.events.put(
            {
                "type": "question",
                "index": 1,
                "total": 5,
                "text": "Pick one",
                "choices": ["A", "B", "C"],
                "time_limit": 12,
            }
        )
        self.app.process_events()

        screen = self.app.question_screen
        screen.choice_buttons[2].invoke()
        # Simulate accidental double-click or second programmatic trigger.
        screen.select_choice(2)
        screen.select_choice(0)

        self.assertEqual(self.network.answer_calls, [(1, 2)])
        self.assertTrue(
            all(str(btn["state"]) == "disabled" for btn in screen.choice_buttons)
        )

    def test_next_question_resets_buttons_and_countdown(self) -> None:
        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 2,
                "text": "First",
                "choices": ["One", "Two"],
                "time_limit": 10,
            }
        )
        self.app.process_events()
        screen = self.app.question_screen
        screen.choice_buttons[0].invoke()
        self.assertEqual(self.network.answer_calls, [(0, 0)])

        self.clock.now = 120.0
        self.network.events.put(
            {
                "type": "question",
                "index": 1,
                "total": 2,
                "text": "Second",
                "choices": ["Red", "Green", "Blue", "Yellow"],
                "time_limit": 20,
            }
        )
        self.app.process_events()

        self.assertEqual(len(screen.choice_buttons), 4)
        self.assertTrue(
            all(str(btn["state"]) == "normal" for btn in screen.choice_buttons)
        )
        self.assertIn("20s", screen.countdown_var.get())
        self.assertEqual(screen.status_var.get(), "")

        screen.choice_buttons[3].invoke()
        self.assertEqual(self.network.answer_calls, [(0, 0), (1, 3)])

    def test_on_close_cancels_active_countdown_timer(self) -> None:
        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 2,
                "text": "Closing soon",
                "choices": ["True", "False"],
                "time_limit": 15,
            }
        )
        self.app.process_events()
        self.assertIsNotNone(self.app.question_screen._countdown_after_id)

        self.app.on_close()
        self.assertIsNone(self.app.question_screen._countdown_after_id)
        self.assertIsNone(self.app.question_screen.countdown_bar._anim_id)
        self.assertIsNone(self.app.lobby_screen.beacon._after_id)

    def test_countdown_expiry_locks_choices_against_late_clicks(self) -> None:
        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 1,
                "text": "Too late?",
                "choices": ["Yes", "No"],
                "time_limit": 5,
            }
        )
        self.app.process_events()

        screen = self.app.question_screen
        self.clock.now = 106.0
        screen._countdown_tick()

        self.assertTrue(
            all(str(btn["state"]) == "disabled" for btn in screen.choice_buttons)
        )
        self.assertIn("Time's up", screen.status_var.get())
        screen.select_choice(0)
        self.assertEqual(self.network.answer_calls, [])

    def test_numeric_shortcut_ignored_for_entry_widgets(self) -> None:
        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 1,
                "text": "Shortcut guard",
                "choices": ["One", "Two"],
                "time_limit": 10,
            }
        )
        self.app.process_events()

        class _Event:
            widget = self.app.connect_screen.nickname_entry

        self.app.question_screen._on_key_choice(_Event(), 0)  # type: ignore[arg-type]
        self.assertEqual(self.network.answer_calls, [])


class ResultAndGameOverScreenTests(_TkAppTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.app.connect_screen.nickname_var.set("alice")
        self.app.connect_screen.submit()
        self.network.events.put(
            {"type": "join_ok", "nickname": "alice", "player_count": 2}
        )
        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 2,
                "text": "Which protocol?",
                "choices": ["UDP", "TCP", "ICMP"],
                "time_limit": 15,
            }
        )
        self.app.process_events()

    def test_result_and_leaderboard_render_score_correct_choice_and_standings(self) -> None:
        self.network.events.put(
            {
                "type": "result",
                "question_index": 0,
                "correct": True,
                "points": 820,
                "total_score": 820,
            }
        )
        self.network.events.put(
            {
                "type": "leaderboard",
                "question_index": 0,
                "correct_choice": 1,
                "standings": [
                    {"nickname": "bob", "score": 400},
                    {"nickname": "alice", "score": 820},
                ],
            }
        )
        self.app.process_events()

        screen = self.app.result_screen
        self.assertIs(self.app.current_screen, screen)
        self.assertIsNone(self.app.question_screen._countdown_after_id)
        self.assertIn("Correct", screen.outcome_var.get())
        self.assertIn("820", screen.outcome_var.get())
        self.assertIn("TCP [correct]", screen.correct_choice_var.get())
        rows = list(screen.standings_listbox.get(0, tk.END))
        self.assertEqual(len(rows), 2)
        self.assertIn("alice", rows[0])
        self.assertIn("820", rows[0])
        self.assertIn("bob", rows[1])

    def test_incorrect_result_displays_incorrect_and_zero_points(self) -> None:
        self.network.events.put(
            {
                "type": "result",
                "question_index": 0,
                "correct": False,
                "points": 0,
                "total_score": 500,
            }
        )
        self.app.process_events()

        screen = self.app.result_screen
        self.assertIs(self.app.current_screen, screen)
        self.assertIn("Incorrect", screen.outcome_var.get())
        self.assertIn("0", screen.outcome_var.get())
        self.assertIn("500", screen.outcome_var.get())

    def test_game_over_and_back_to_lobby_switches_locally(self) -> None:
        self.network.events.put(
            {
                "type": "game_over",
                "standings": [
                    {"nickname": "alice", "score": 1640, "rank": 1},
                    {"nickname": "bob", "score": 550, "rank": 2},
                ],
            }
        )
        self.network.events.put(
            {"type": "lobby_update", "players": ["alice", "bob"]}
        )
        self.app.process_events()

        screen = self.app.game_over_screen
        self.assertIs(self.app.current_screen, screen)
        rows = list(screen.standings_listbox.get(0, tk.END))
        self.assertEqual(len(rows), 2)
        self.assertIn("1", rows[0])
        self.assertIn("alice", rows[0])
        self.assertIn("1640", rows[0])

        screen.back_button.invoke()
        self.assertIs(self.app.current_screen, self.app.lobby_screen)
        self.assertEqual(
            list(self.app.lobby_screen.player_listbox.get(0, tk.END)),
            ["alice", "bob"],
        )
        self.assertEqual(self.network.answer_calls, [])

    def test_rank_callout_co_champions_and_empty_standings(self) -> None:
        self.network.events.put(
            {
                "type": "leaderboard",
                "question_index": 0,
                "correct_choice": 1,
                "standings": [
                    {"nickname": "bob", "score": 900},
                    {"nickname": "alice", "score": 650},
                ],
            }
        )
        self.app.process_events()
        self.assertIn("#2", self.app.result_screen.rank_callout_var.get())
        self.assertIn("250", self.app.result_screen.rank_callout_var.get())

        self.network.events.put(
            {
                "type": "game_over",
                "standings": [
                    {"nickname": "alice", "score": 900, "rank": 1},
                    {"nickname": "bob", "score": 900, "rank": 1},
                ],
            }
        )
        self.app.process_events()
        self.assertIn("Co-Champions", self.app.game_over_screen.champion_var.get())

        self.network.events.put({"type": "game_over", "standings": []})
        self.app.process_events()
        self.assertEqual(self.app.game_over_screen.champion_var.get(), "")
        self.assertEqual(
            list(self.app.game_over_screen.standings_listbox.get(0, tk.END)), []
        )

        # Terminated game switches title/banner and resets on normal game_over.
        self.network.events.put(
            {
                "type": "game_over",
                "terminated": True,
                "reason": "Game terminated by host.",
                "standings": [{"nickname": "alice", "score": 500, "rank": 1}],
            }
        )
        self.app.process_events()
        self.assertEqual(self.app.game_over_screen.title_var.get(), "Game Terminated")
        self.assertIn("terminated", self.app.game_over_screen.champion_var.get().lower())

        self.network.events.put(
            {
                "type": "game_over",
                "standings": [{"nickname": "alice", "score": 900, "rank": 1}],
            }
        )
        self.app.process_events()
        self.assertEqual(self.app.game_over_screen.title_var.get(), "Final Standings")
        self.assertIn("Champion: alice", self.app.game_over_screen.champion_var.get())


class ThreadBridgeAndErrorStateTests(_TkAppTestCase):
    def test_disconnect_from_game_screens_returns_to_connect_and_cancels_timer(self) -> None:
        self.app.connect_screen.nickname_var.set("alice")
        self.app.connect_screen.submit()
        self.network.events.put({"type": "join_ok", "nickname": "alice", "player_count": 1})
        self.network.events.put(
            {
                "type": "question",
                "index": 0,
                "total": 1,
                "text": "Q1",
                "choices": ["A", "B"],
                "time_limit": 15,
            }
        )
        self.app.process_events()
        self.assertIsNotNone(self.app.question_screen._countdown_after_id)

        self.network.events.put({"type": "disconnected", "reason": "Connection lost"})
        self.app.process_events()

        self.assertIsNone(self.app.question_screen._countdown_after_id)
        self.assertIs(self.app.current_screen, self.app.connect_screen)
        self.assertEqual(self.app.connect_screen.status_var.get(), "Connection lost")
        self.assertEqual(str(self.app.connect_screen.connect_button["state"]), "normal")

        # Also verify disconnect from result and game_over screens.
        for screen in (self.app.result_screen, self.app.game_over_screen):
            self.app.show_screen(screen)
            self.network.events.put({"type": "disconnected", "reason": "Server stopped"})
            self.app.process_events()
            self.assertIs(self.app.current_screen, self.app.connect_screen)
            self.assertEqual(self.app.connect_screen.status_var.get(), "Server stopped")

    def test_real_network_server_close_and_exit_join_threads(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        host, port = listener.getsockname()
        self.addCleanup(listener.close)

        root = tk.Tk()
        root.withdraw()
        network = ClientNetwork()
        app = QuizClientApp(root, network=network, host=host, port=port)
        try:
            app.connect_screen.nickname_var.set("alice")
            app.connect_screen.submit()
            conn, _ = listener.accept()
            conn.close()

            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                app.process_events()
                if (
                    app.current_screen is app.connect_screen
                    and "closed" in app.connect_screen.status_var.get().lower()
                ):
                    break
                time.sleep(0.02)

            self.assertIn("closed", app.connect_screen.status_var.get().lower())
            self.assertEqual(str(app.connect_screen.connect_button["state"]), "normal")

            app.on_close()
            if network._receiver_thread is not None:
                self.assertFalse(network._receiver_thread.is_alive())
            if network._sender_thread is not None:
                self.assertFalse(network._sender_thread.is_alive())
        finally:
            if not app.closed:
                app.on_close()
            app = None  # type: ignore[assignment]
            root = None  # type: ignore[assignment]
            gc.collect()

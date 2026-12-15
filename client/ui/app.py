"""Tkinter application shell and event pump for the LANswer client.

``QuizClientApp`` manages screen transitions and polls ``ClientNetwork`` on
the Tkinter main thread via ``after(50, ...)``. Only the UI thread ever reads or
mutates Tk widgets.
"""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk
from typing import Any

from client.network import ClientNetwork, DISCONNECTED
from client.ui.screens import (
    ConnectScreen,
    GameOverScreen,
    LobbyScreen,
    QuestionScreen,
    ResultScreen,
)
from client.ui.theme import apply_theme
from common.config import DEFAULT_CLIENT_HOST, DEFAULT_PORT

POLL_INTERVAL_MS = 50


class QuizClientApp:
    """Manage the Tk window, screens, and network-to-UI event loop."""

    def __init__(
        self,
        root: tk.Tk,
        *,
        network: Any | None = None,
        host: str = DEFAULT_CLIENT_HOST,
        port: int = DEFAULT_PORT,
        poll_interval_ms: int = POLL_INTERVAL_MS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._root = root
        self._network = network if network is not None else ClientNetwork()
        self._poll_interval_ms = poll_interval_ms
        self._poll_after_id: str | None = None
        self._nickname: str = ""
        self.closed = False

        self._root.title("LANswer — UPV Edition")
        apply_theme(self._root, geometry="780x680", minsize=(640, 580))
        self._root.columnconfigure(0, weight=1)
        self._root.rowconfigure(0, weight=1)
        self._root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._container = ttk.Frame(self._root)
        self._container.grid(row=0, column=0, sticky="nsew")
        self._container.columnconfigure(0, weight=1)
        self._container.rowconfigure(0, weight=1)

        self.connect_screen = ConnectScreen(
            self._container,
            default_host=host,
            default_port=port,
            on_connect=self._handle_connect,
        )
        self.lobby_screen = LobbyScreen(self._container)
        self.question_screen = QuestionScreen(
            self._container,
            on_answer=self._handle_answer,
            clock=clock,
        )
        self.result_screen = ResultScreen(self._container)
        self.game_over_screen = GameOverScreen(
            self._container,
            on_back_to_lobby=self._handle_back_to_lobby,
        )
        self.current_screen: ttk.Frame = self.connect_screen
        self.show_screen(self.connect_screen)

        self._handlers: dict[str, Callable[[dict[str, Any]], None]] = {
            "join_ok": self._on_join_ok,
            "join_error": self._on_join_error,
            "lobby_update": self._on_lobby_update,
            "player_left": self._on_player_left,
            "question": self._on_question,
            "result": self._on_result,
            "leaderboard": self._on_leaderboard,
            "game_over": self._on_game_over,
            DISCONNECTED: self._on_disconnected,
        }

        self._schedule_poll()

    def show_screen(self, screen: ttk.Frame) -> None:
        """Display ``screen`` inside the root container."""
        self.current_screen.grid_remove()
        screen.grid(row=0, column=0, sticky="nsew")
        self.current_screen = screen
        on_show = getattr(screen, "on_show", None)
        if callable(on_show):
            on_show()

    def process_events(self) -> None:
        """Drain pending network events and dispatch each on the UI thread."""
        if self.closed:
            return
        for event in self._network.poll_events():
            event_type = event.get("type")
            if isinstance(event_type, str):
                handler = self._handlers.get(event_type)
                if handler is not None:
                    handler(event)

    def on_close(self) -> None:
        """Stop timers and polling, close the network connection, and destroy the window."""
        if self.closed:
            return
        self.closed = True
        if self._poll_after_id is not None:
            try:
                self._root.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        self.question_screen.cancel_countdown()
        self.lobby_screen.stop_animations()
        self._network.close()
        try:
            self._root.destroy()
        except tk.TclError:
            pass

    def _schedule_poll(self) -> None:
        if not self.closed:
            self._poll_after_id = self._root.after(
                self._poll_interval_ms,
                self._poll_loop,
            )

    def _poll_loop(self) -> None:
        if self.closed:
            return
        self.process_events()
        self._schedule_poll()

    def _handle_connect(self, host: str, port: int, nickname: str) -> None:
        self._nickname = nickname
        self._network.connect(host, port, nickname)

    def _handle_answer(self, question_index: int, choice: int) -> None:
        self._network.send_answer(question_index, choice)

    def _handle_back_to_lobby(self) -> None:
        self.show_screen(self.lobby_screen)

    def _on_join_ok(self, event: dict[str, Any]) -> None:
        nickname = str(event.get("nickname", self._nickname))
        self._nickname = nickname
        self.question_screen.cancel_countdown()
        self.connect_screen.set_pending(False)
        self.lobby_screen.set_joined(nickname)
        self.show_screen(self.lobby_screen)

    def _on_join_error(self, event: dict[str, Any]) -> None:
        reason = str(event.get("reason", "Could not join the game."))
        self.question_screen.cancel_countdown()
        self.connect_screen.show_error(reason)
        self.show_screen(self.connect_screen)

    def _on_lobby_update(self, event: dict[str, Any]) -> None:
        players = event.get("players", [])
        if isinstance(players, list):
            self.lobby_screen.set_players([str(name) for name in players])

    def _on_player_left(self, event: dict[str, Any]) -> None:
        nickname = str(event.get("nickname", "A player"))
        reason = str(event.get("reason", "disconnected"))
        self.lobby_screen.on_player_left(nickname, reason)

    def _on_question(self, event: dict[str, Any]) -> None:
        raw_choices = event.get("choices", [])
        choices = (
            [str(item) for item in raw_choices]
            if isinstance(raw_choices, list)
            else []
        )
        self.question_screen.set_question(
            index=int(event.get("index", 0)),
            total=int(event.get("total", 0)),
            text=str(event.get("text", "")),
            choices=choices,
            time_limit=float(event.get("time_limit", 0)),
        )
        self.show_screen(self.question_screen)

    def _on_result(self, event: dict[str, Any]) -> None:
        self.question_screen.cancel_countdown()
        self.result_screen.set_result(
            correct=bool(event.get("correct", False)),
            points=int(event.get("points", 0)),
            total_score=int(event.get("total_score", 0)),
        )
        self.show_screen(self.result_screen)

    def _on_leaderboard(self, event: dict[str, Any]) -> None:
        self.question_screen.cancel_countdown()
        raw_standings = event.get("standings", [])
        standings = (
            [row for row in raw_standings if isinstance(row, dict)]
            if isinstance(raw_standings, list)
            else []
        )
        self.result_screen.set_leaderboard(
            correct_choice=int(event.get("correct_choice", -1)),
            choices=self.question_screen.choices,
            standings=standings,
            player_nickname=self._nickname,
        )
        self.show_screen(self.result_screen)

    def _on_game_over(self, event: dict[str, Any]) -> None:
        self.question_screen.cancel_countdown()
        raw_standings = event.get("standings", [])
        standings = (
            [row for row in raw_standings if isinstance(row, dict)]
            if isinstance(raw_standings, list)
            else []
        )
        self.game_over_screen.set_standings(
            standings,
            player_nickname=self._nickname,
            terminated=bool(event.get("terminated", False)),
            reason=str(event.get("reason", "")),
        )
        self.show_screen(self.game_over_screen)

    def _on_disconnected(self, event: dict[str, Any]) -> None:
        reason = str(event.get("reason", "Disconnected from server."))
        self.question_screen.cancel_countdown()
        self.connect_screen.show_error(reason)
        self.show_screen(self.connect_screen)


def run_client(*, host: str = DEFAULT_CLIENT_HOST, port: int = DEFAULT_PORT) -> int:
    """Create the Tk root window, start ``QuizClientApp``, and run mainloop."""
    root = tk.Tk()
    QuizClientApp(root, host=host, port=port)
    root.mainloop()
    return 0

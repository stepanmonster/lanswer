"""Plain read-only Tkinter host display for the LANswer quiz server."""

from __future__ import annotations

import math
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk
from typing import Any

from client.network import ClientNetwork, DISCONNECTED
from client.ui.screens import (
    COUNTDOWN_INTERVAL_MS,
    GameOverScreen,
    LobbyScreen,
    ResultScreen,
)
from common.config import DEFAULT_CLIENT_HOST, DEFAULT_PORT

POLL_INTERVAL_MS = 50


class _ReadOnlyQuestionScreen(ttk.Frame):
    """Plain read-only question display with countdown (no answer buttons)."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(parent, padding=16)
        self._clock = clock
        self._active = False
        self._deadline = 0.0
        self._countdown_after_id: str | None = None
        self.choices: list[str] = []

        self.progress_var = tk.StringVar(value="")
        self.countdown_var = tk.StringVar(value="")
        self.question_var = tk.StringVar(value="")
        self.choices_var = tk.StringVar(value="")

        self.columnconfigure(0, weight=1)

        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, textvariable=self.progress_var).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(header, textvariable=self.countdown_var).grid(
            row=0, column=1, sticky="e"
        )

        ttk.Label(self, textvariable=self.question_var, wraplength=480).grid(
            row=1, column=0, sticky="w", pady=(0, 12)
        )
        ttk.Label(self, textvariable=self.choices_var, wraplength=480).grid(
            row=2, column=0, sticky="w"
        )

    def set_question(
        self,
        *,
        index: int,
        total: int,
        text: str,
        choices: list[str],
        time_limit: int | float,
    ) -> None:
        """Render the active question and choices read-only and start countdown."""
        self.cancel_countdown()
        self._active = True
        self._deadline = self._clock() + max(0.0, float(time_limit))
        self.choices = list(choices)

        self.progress_var.set(f"Question {index + 1} of {total}")
        self.question_var.set(text)
        lines = [f"{chr(65 + idx)}. {choice}" for idx, choice in enumerate(choices)]
        self.choices_var.set("\n".join(lines))

        remaining = self._refresh_countdown()
        if remaining > 0:
            self._schedule_countdown()

    def cancel_countdown(self) -> None:
        """Cancel any pending countdown ``after`` callback."""
        self._active = False
        if self._countdown_after_id is not None:
            try:
                self.after_cancel(self._countdown_after_id)
            except tk.TclError:
                pass
            self._countdown_after_id = None

    def _refresh_countdown(self) -> int:
        remaining = math.ceil(max(0.0, self._deadline - self._clock()))
        self.countdown_var.set(f"Time left: {remaining}s")
        return remaining

    def _schedule_countdown(self) -> None:
        if self._active:
            self._countdown_after_id = self.after(
                COUNTDOWN_INTERVAL_MS,
                self._countdown_tick,
            )

    def _countdown_tick(self) -> None:
        self._countdown_after_id = None
        if not self._active:
            return
        if self._refresh_countdown() > 0:
            self._schedule_countdown()


class HostDisplayApp:
    """Manage the read-only host display window and network event loop."""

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
        self.closed = False

        self._root.title("LANswer — Host Display")
        self._root.columnconfigure(0, weight=1)
        self._root.rowconfigure(0, weight=1)
        self._root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._container = ttk.Frame(self._root)
        self._container.grid(row=0, column=0, sticky="nsew")
        self._container.columnconfigure(0, weight=1)
        self._container.rowconfigure(0, weight=1)

        self.host_var = tk.StringVar(value=host)
        self.port_var = tk.StringVar(value=str(port))
        self.status_var = tk.StringVar(value="")

        self.connect_screen = self._build_connect_screen()
        self.lobby_screen = LobbyScreen(self._container)
        self.lobby_screen.header_var.set("Host Display — Lobby")
        self.question_screen = _ReadOnlyQuestionScreen(self._container, clock=clock)
        self.leaderboard_screen = ResultScreen(self._container)
        self.game_over_screen = GameOverScreen(
            self._container,
            on_back_to_lobby=lambda: self.show_screen(self.lobby_screen),
        )

        self.current_screen: ttk.Frame = self.connect_screen
        self.show_screen(self.connect_screen)

        self._handlers: dict[str, Callable[[dict[str, Any]], None]] = {
            "display_ok": self._on_display_ok,
            "join_error": self._on_error,
            "lobby_update": self._on_lobby_update,
            "player_left": self._on_player_left,
            "question": self._on_question,
            "leaderboard": self._on_leaderboard,
            "game_over": self._on_game_over,
            DISCONNECTED: self._on_disconnected,
        }

        self._schedule_poll()

    def _build_connect_screen(self) -> ttk.Frame:
        frame = ttk.Frame(self._container, padding=16)
        frame.columnconfigure(1, weight=1)
        ttk.Label(frame, text="LANswer — Host Display").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12)
        )
        ttk.Label(frame, text="Server IP:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.host_var).grid(
            row=1, column=1, sticky="ew", padx=(8, 0), pady=4
        )
        ttk.Label(frame, text="Port:").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.port_var).grid(
            row=2, column=1, sticky="ew", padx=(8, 0), pady=4
        )
        self.connect_button = ttk.Button(
            frame, text="Connect Display", command=self.submit_connect
        )
        self.connect_button.grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(12, 6)
        )
        ttk.Label(frame, textvariable=self.status_var, wraplength=320).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=4
        )
        return frame

    def submit_connect(self) -> None:
        """Validate host/port and connect as a read-only display."""
        host = self.host_var.get().strip()
        if not host:
            self.status_var.set("Server host must not be empty.")
            return
        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            self.status_var.set("Port must be an integer between 1 and 65535.")
            return
        if not 1 <= port <= 65535:
            self.status_var.set("Port must be an integer between 1 and 65535.")
            return

        self.connect_button.configure(state="disabled")
        self.status_var.set("Connecting...")
        self._network.connect_display(host, port)

    def show_screen(self, screen: ttk.Frame) -> None:
        """Display ``screen`` inside the root container."""
        self.current_screen.grid_remove()
        screen.grid(row=0, column=0, sticky="nsew")
        self.current_screen = screen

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
        """Stop polling, close the network connection, and destroy the window."""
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

    def _on_display_ok(self, event: dict[str, Any]) -> None:
        self.connect_button.configure(state="normal")
        self.status_var.set("")
        players = event.get("players", [])
        if isinstance(players, list):
            self.lobby_screen.set_players([str(name) for name in players])
        self.lobby_screen.notice_var.set("")
        self.show_screen(self.lobby_screen)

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

    def _on_leaderboard(self, event: dict[str, Any]) -> None:
        self.question_screen.cancel_countdown()
        raw_standings = event.get("standings", [])
        standings = (
            [row for row in raw_standings if isinstance(row, dict)]
            if isinstance(raw_standings, list)
            else []
        )
        self.leaderboard_screen.outcome_var.set("Round Leaderboard")
        self.leaderboard_screen.set_leaderboard(
            correct_choice=int(event.get("correct_choice", -1)),
            choices=self.question_screen.choices,
            standings=standings,
        )
        self.show_screen(self.leaderboard_screen)

    def _on_game_over(self, event: dict[str, Any]) -> None:
        self.question_screen.cancel_countdown()
        raw_standings = event.get("standings", [])
        standings = (
            [row for row in raw_standings if isinstance(row, dict)]
            if isinstance(raw_standings, list)
            else []
        )
        self.game_over_screen.set_standings(standings)
        self.show_screen(self.game_over_screen)

    def _on_error(self, event: dict[str, Any]) -> None:
        self._return_to_connect(str(event.get("reason", "Could not connect display.")))

    def _on_disconnected(self, event: dict[str, Any]) -> None:
        self._return_to_connect(str(event.get("reason", "Disconnected from server.")))

    def _return_to_connect(self, message: str) -> None:
        self.question_screen.cancel_countdown()
        self.connect_button.configure(state="normal")
        self.status_var.set(message)
        self.show_screen(self.connect_screen)


def run_host_display(
    *,
    host: str = DEFAULT_CLIENT_HOST,
    port: int = DEFAULT_PORT,
) -> int:
    """Create the Tk root window, start ``HostDisplayApp``, and run mainloop."""
    root = tk.Tk()
    HostDisplayApp(root, host=host, port=port)
    root.mainloop()
    return 0

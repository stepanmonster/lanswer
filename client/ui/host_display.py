"""UPV-themed projector host display for the LANswer quiz server."""

from __future__ import annotations

import math
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk
from typing import Any

from client.network import ClientNetwork, DISCONNECTED
from client.ui import theme
from client.ui.screens import (
    COUNTDOWN_INTERVAL_MS,
    GameOverScreen,
    LobbyScreen,
    ResultScreen,
    _bind_wraplength,
)
from common.config import DEFAULT_CLIENT_HOST, DEFAULT_PORT

POLL_INTERVAL_MS = 50
TERMINATE_CONFIRM_TIMEOUT_MS = 5000


class _ReadOnlyQuestionScreen(ttk.Frame):
    """Projector-ready question display with smooth countdown and 2x2 UPV tiles."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(parent, padding=24)
        self._clock = clock
        self._active = False
        self._deadline = 0.0
        self._duration = 0.0
        self._countdown_after_id: str | None = None
        self.choices: list[str] = []
        self._choice_labels: list[tk.Label] = []

        self.progress_var = tk.StringVar(value="")
        self.countdown_var = tk.StringVar(value="")
        self.question_var = tk.StringVar(value="")
        self.choices_var = tk.StringVar(value="")

        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.columnconfigure(0, weight=1)

        ttk.Label(header, textvariable=self.progress_var, style="Accent.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self._countdown_label = ttk.Label(
            header,
            textvariable=self.countdown_var,
            style="Timer.TLabel",
            width=15,
            anchor="e",
        )
        self._countdown_label.grid(row=0, column=1, sticky="e")

        self.countdown_bar = theme.CountdownBar(header)
        self.countdown_bar.grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0)
        )

        self._q_card = tk.Frame(
            self,
            bg=theme.PANEL,
            highlightbackground=theme.UP_MAROON,
            highlightthickness=2,
            padx=24,
            pady=20,
        )
        self._q_card.grid(row=1, column=0, sticky="ew", pady=(10, 18))
        self._q_card.columnconfigure(0, weight=1)

        self._question_label = tk.Label(
            self._q_card,
            textvariable=self.question_var,
            wraplength=760,
            font=theme.HEADING,
            bg=theme.PANEL,
            fg=theme.TEXT,
            justify="center",
        )
        self._question_label.grid(row=0, column=0, sticky="ew")
        _bind_wraplength(self._q_card, self._question_label, padding=56, minimum=260)

        self._choices_frame = ttk.Frame(self)
        self._choices_frame.grid(row=2, column=0, sticky="nsew")
        self._choices_frame.columnconfigure((0, 1), weight=1, uniform="tile")
        self._choices_frame.bind("<Configure>", self._sync_tile_wraplength)

    def _sync_tile_wraplength(self, event: tk.Event[Any]) -> None:
        width = getattr(event, "width", 0)
        if width <= 1 or not self._choice_labels:
            return
        cols = 1 if len(self._choice_labels) == 1 else 2
        tile_wrap = max(180, (width // cols) - 52)
        for lbl in self._choice_labels:
            try:
                lbl.configure(wraplength=tile_wrap)
            except tk.TclError:
                pass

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
        self._duration = float(time_limit)
        self.choices = list(choices)

        self.progress_var.set(f"Question {index + 1} of {total}")
        self.question_var.set(text)
        self._question_label.configure(
            font=theme.HEADING_COMPACT if len(text) > 110 else theme.HEADING
        )
        lines = [f"{chr(65 + idx)}. {choice}" for idx, choice in enumerate(choices)]
        self.choices_var.set("\n".join(lines))

        for tile in self._choices_frame.winfo_children():
            tile.destroy()
        self._choice_labels = []

        num_rows = 1 if len(choices) <= 2 else 2
        self._choices_frame.rowconfigure(0, weight=1, uniform="tile")
        self._choices_frame.rowconfigure(
            1, weight=1 if num_rows == 2 else 0, uniform="tile" if num_rows == 2 else ""
        )

        use_compact = any(len(c) > 60 for c in choices)
        choice_font = theme.BOLD if use_compact else theme.HEADING_COMPACT
        current_width = self._choices_frame.winfo_width()
        initial_wrap = (
            max(180, (current_width // 2) - 52) if current_width > 240 else 360
        )

        for idx, choice in enumerate(choices):
            shape, color = theme.TILES[idx % len(theme.TILES)]
            letter = chr(65 + idx)

            tile = tk.Frame(
                self._choices_frame,
                bg=color,
                highlightthickness=1,
                highlightbackground=theme.PANEL_ALT,
            )
            tile.columnconfigure(0, weight=1)
            tile.rowconfigure(1, weight=1)

            badge = tk.Label(
                tile,
                text=f" {shape}  {letter} ",
                bg=theme.BG,
                fg=theme.ACCENT,
                font=theme.BADGE_FONT,
                padx=8,
                pady=3,
            )
            badge.grid(row=0, column=0, sticky="w", padx=14, pady=(12, 4))

            lbl = tk.Label(
                tile,
                text=choice,
                bg=color,
                fg=theme.TEXT,
                font=choice_font,
                wraplength=initial_wrap,
                justify="center",
                padx=14,
                pady=12,
            )
            lbl.grid(row=1, column=0, sticky="nsew")
            self._choice_labels.append(lbl)

            tile.grid(
                row=idx // 2,
                column=idx % 2,
                sticky="nsew",
                padx=8,
                pady=8,
            )

        remaining = self._refresh_countdown()
        if remaining > 0:
            self._schedule_countdown()

    def cancel_countdown(self) -> None:
        """Cancel any pending countdown ``after`` callbacks."""
        self._active = False
        self.countdown_bar.stop()
        if self._countdown_after_id is not None:
            try:
                self.after_cancel(self._countdown_after_id)
            except tk.TclError:
                pass
            self._countdown_after_id = None

    def _refresh_countdown(self) -> int:
        remaining = math.ceil(max(0.0, self._deadline - self._clock()))
        self.countdown_var.set(f"Time left: {remaining}s")
        self._countdown_label.configure(
            style="TimerUrgent.TLabel" if remaining <= 5 else "Timer.TLabel"
        )
        if self._duration > 0:
            self.countdown_bar.set_fraction(
                (self._deadline - self._clock()) / self._duration
            )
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
    """Manage the projector host display window and network event loop."""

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
        self._confirm_after_id: str | None = None
        self._terminate_confirming = False
        self.closed = False

        self._root.title("LANswer — UPV Host Display")
        theme.apply_theme(self._root, geometry="920x680", minsize=(680, 560))
        self._root.columnconfigure(0, weight=1)
        self._root.rowconfigure(0, weight=1)
        self._root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._container = ttk.Frame(self._root)
        self._container.grid(row=0, column=0, sticky="nsew")
        self._container.columnconfigure(0, weight=1)
        self._container.rowconfigure(0, weight=1)

        self.host_action_var = tk.StringVar(value="")
        self._control_bar = self._build_control_bar()

        self.host_var = tk.StringVar(value=host)
        self.port_var = tk.StringVar(value=str(port))
        self.status_var = tk.StringVar(value="")

        self.connect_screen = self._build_connect_screen()

        self.lobby_screen = LobbyScreen(self._container)
        self.lobby_screen.header_var.set("UPV Host Display — Lobby")
        self.lobby_screen.status_var.set(
            "Waiting for players — click Start Game when ready…"
        )
        self.start_button = ttk.Button(
            self.lobby_screen,
            text="Start Game",
            command=self.submit_start,
            style="Success.TButton",
            cursor="hand2",
        )
        self.start_button.grid(row=6, column=0, sticky="ew", pady=(12, 0))

        self.question_screen = _ReadOnlyQuestionScreen(self._container, clock=clock)
        self.leaderboard_screen = ResultScreen(self._container)
        self.game_over_screen = GameOverScreen(
            self._container,
            on_back_to_lobby=self._handle_back_to_lobby,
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
            "start_error": self._on_start_error,
            "terminate_error": self._on_terminate_error,
        }

        self._schedule_poll()

    def _build_control_bar(self) -> tk.Frame:
        """Bottom host bar shown during active rounds for safe game termination."""
        bar = tk.Frame(
            self._root,
            bg=theme.PANEL,
            highlightthickness=1,
            highlightbackground=theme.PANEL_ALT,
            padx=20,
            pady=10,
        )
        bar.columnconfigure(0, weight=1)

        self._host_action_label = tk.Label(
            bar,
            textvariable=self.host_action_var,
            bg=theme.PANEL,
            fg=theme.MUTED,
            font=theme.BODY,
            anchor="w",
        )
        self._host_action_label.grid(row=0, column=0, sticky="ew", padx=(0, 12))

        self.terminate_button = ttk.Button(
            bar,
            text="Terminate Game",
            command=self.request_terminate,
            style="Danger.TButton",
            cursor="hand2",
        )
        self.terminate_button.grid(row=0, column=2, sticky="e")

        self.cancel_terminate_button = ttk.Button(
            bar,
            text="Cancel",
            command=self.cancel_terminate,
            style="Secondary.TButton",
            cursor="hand2",
        )
        self.confirm_terminate_button = ttk.Button(
            bar,
            text="Confirm Terminate",
            command=self.submit_terminate,
            style="Danger.TButton",
            cursor="hand2",
        )
        return bar

    def _cancel_confirm_timer(self) -> None:
        if self._confirm_after_id is not None:
            try:
                self._root.after_cancel(self._confirm_after_id)
            except tk.TclError:
                pass
            self._confirm_after_id = None

    def _set_host_action(self, message: str, *, is_error: bool = False) -> None:
        self._host_action_label.configure(
            fg=theme.DANGER if is_error else theme.MUTED
        )
        self.host_action_var.set(message)

    def _reset_terminate_bar(self, *, clear_message: bool = True) -> None:
        self._cancel_confirm_timer()
        self._terminate_confirming = False
        self.cancel_terminate_button.grid_remove()
        self.confirm_terminate_button.grid_remove()
        self.terminate_button.configure(state="normal", cursor="hand2")
        self.terminate_button.grid(row=0, column=2, sticky="e")
        if clear_message:
            self._set_host_action("", is_error=False)

    def request_terminate(self) -> None:
        """Open non-blocking inline confirmation before ending the active round."""
        if str(self.terminate_button["state"]) == "disabled":
            return
        self._cancel_confirm_timer()
        self._terminate_confirming = True
        self.terminate_button.grid_remove()
        self.cancel_terminate_button.grid(row=0, column=1, sticky="e", padx=(0, 8))
        self.confirm_terminate_button.configure(state="normal", cursor="hand2")
        self.confirm_terminate_button.grid(row=0, column=2, sticky="e")
        self._set_host_action(
            "End the current game early for all players?", is_error=True
        )
        try:
            self._confirm_after_id = self._root.after(
                TERMINATE_CONFIRM_TIMEOUT_MS,
                self.cancel_terminate,
            )
        except tk.TclError:
            self._confirm_after_id = None

    def cancel_terminate(self) -> None:
        """Dismiss the inline terminate confirmation without stopping the round."""
        self._reset_terminate_bar(clear_message=True)

    def submit_terminate(self) -> None:
        """Send ``terminate_game`` to the server to end the active round."""
        if str(self.confirm_terminate_button["state"]) == "disabled":
            return
        terminate_game = getattr(self._network, "terminate_game", None)
        if terminate_game is None:
            self._reset_terminate_bar(clear_message=False)
            self._set_host_action(
                "Terminate is not connected to the server yet.", is_error=True
            )
            return
        self._cancel_confirm_timer()
        self._terminate_confirming = False
        self.cancel_terminate_button.grid_remove()
        self.confirm_terminate_button.configure(state="disabled", cursor="")
        self.terminate_button.configure(state="disabled", cursor="")
        self._set_host_action("Terminating game…", is_error=False)
        terminate_game()

    def _on_terminate_error(self, event: dict[str, Any]) -> None:
        self._reset_terminate_bar(clear_message=False)
        self._set_host_action(
            str(event.get("reason", "Could not terminate the game.")),
            is_error=True,
        )

    def _handle_back_to_lobby(self) -> None:
        self.start_button.configure(state="normal", cursor="hand2")
        self.lobby_screen.set_notice("", is_error=False)
        self.show_screen(self.lobby_screen)

    def _on_start_error(self, event: dict[str, Any]) -> None:
        self.start_button.configure(state="normal", cursor="hand2")
        self.lobby_screen.set_notice(
            str(event.get("reason", "Could not start the game.")),
            is_error=True,
        )

    def _set_connect_status(self, message: str, *, is_error: bool) -> None:
        self._connect_status_label.configure(
            style="CardError.TLabel" if is_error else "CardMuted.TLabel"
        )
        self.status_var.set(message)

    def _set_connect_pending(self, pending: bool) -> None:
        state = "disabled" if pending else "normal"
        self.connect_button.configure(state=state, cursor="" if pending else "hand2")
        for entry in (self.host_entry, self.port_entry):
            entry.configure(state=state)
        if pending:
            self._set_connect_status("Connecting display…", is_error=False)
        else:
            self._set_connect_status("", is_error=False)

    def _build_connect_screen(self) -> ttk.Frame:
        outer = ttk.Frame(self._container, padding=24)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)

        card_border = tk.Frame(
            outer,
            bg=theme.PANEL,
            highlightthickness=1,
            highlightbackground=theme.PANEL_ALT,
        )
        card_border.grid(row=1, column=0, sticky="ew", padx=48)
        card_border.columnconfigure(0, weight=1)

        theme.build_upv_ribbon(card_border, height=6).grid(
            row=0, column=0, sticky="ew"
        )

        card = ttk.Frame(card_border, style="Card.TFrame", padding=(28, 22, 28, 24))
        card.grid(row=1, column=0, sticky="nsew")
        card.columnconfigure(1, weight=1)

        ttk.Label(card, text="LANswer Host", style="CardTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 2)
        )
        ttk.Label(
            card,
            text="UPV Projector Display • Host Arena View",
            style="CardSubtitle.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 20))

        ttk.Label(card, text="Server IP:", style="CardBold.TLabel").grid(
            row=2, column=0, sticky="w", pady=7
        )
        self.host_entry = ttk.Entry(card, textvariable=self.host_var)
        self.host_entry.grid(row=2, column=1, sticky="ew", padx=(14, 0), pady=7)

        ttk.Label(card, text="Port:", style="CardBold.TLabel").grid(
            row=3, column=0, sticky="w", pady=7
        )
        self.port_entry = ttk.Entry(card, textvariable=self.port_var)
        self.port_entry.grid(row=3, column=1, sticky="ew", padx=(14, 0), pady=7)

        ttk.Label(
            card,
            text="Localhost (127.0.0.1) displays can also start rounds from the lobby",
            style="CardSmallMuted.TLabel",
        ).grid(row=4, column=1, sticky="w", padx=(14, 0), pady=(0, 6))

        self.connect_button = ttk.Button(
            card,
            text="Connect Display",
            command=self.submit_connect,
            cursor="hand2",
        )
        self.connect_button.grid(
            row=5, column=0, columnspan=2, sticky="ew", pady=(14, 8)
        )

        card.rowconfigure(6, minsize=40)
        self._connect_status_label = ttk.Label(
            card,
            textvariable=self.status_var,
            wraplength=520,
            style="CardMuted.TLabel",
        )
        self._connect_status_label.grid(
            row=6, column=0, columnspan=2, sticky="nw", pady=(4, 0)
        )
        _bind_wraplength(
            card, self._connect_status_label, padding=56, minimum=240
        )

        for entry in (self.host_entry, self.port_entry):
            entry.bind("<Return>", lambda _event: self.submit_connect())

        return outer

    def submit_connect(self) -> None:
        """Validate host/port and connect as a host display."""
        if str(self.connect_button["state"]) == "disabled":
            return
        host = self.host_var.get().strip()
        if not host:
            self._set_connect_status(
                "Server host must not be empty.", is_error=True
            )
            self.host_entry.focus_set()
            return
        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            self._set_connect_status(
                "Port must be an integer between 1 and 65535.", is_error=True
            )
            self.port_entry.focus_set()
            return
        if not 1 <= port <= 65535:
            self._set_connect_status(
                "Port must be an integer between 1 and 65535.", is_error=True
            )
            self.port_entry.focus_set()
            return

        self._set_connect_pending(True)
        self._network.connect_display(host, port)

    def submit_start(self) -> None:
        """Ask the server to start the game."""
        if str(self.start_button["state"]) == "disabled":
            return
        start_game = getattr(self._network, "start_game", None)
        if start_game is None:
            self.lobby_screen.set_notice(
                "Start is not connected to the server yet.", is_error=True
            )
            return
        self.lobby_screen.set_notice("Starting quiz round…", is_error=False)
        self.start_button.configure(state="disabled", cursor="")
        start_game()

    def show_screen(self, screen: ttk.Frame) -> None:
        """Display ``screen`` inside the root container and toggle the host bar."""
        self.current_screen.grid_remove()
        screen.grid(row=0, column=0, sticky="nsew")
        self.current_screen = screen
        if screen in (self.question_screen, self.leaderboard_screen):
            self._control_bar.grid(row=1, column=0, sticky="ew")
        else:
            self._reset_terminate_bar(clear_message=True)
            self._control_bar.grid_remove()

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
        self._cancel_confirm_timer()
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

    def _on_display_ok(self, event: dict[str, Any]) -> None:
        self._set_connect_pending(False)
        self.start_button.configure(state="normal", cursor="hand2")
        players = event.get("players", [])
        if isinstance(players, list):
            self.lobby_screen.set_players([str(name) for name in players])
        self.lobby_screen.set_notice("", is_error=False)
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
        self.start_button.configure(state="disabled", cursor="")
        self.lobby_screen.set_notice("", is_error=False)
        self._reset_terminate_bar(clear_message=True)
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
        self.leaderboard_screen.set_host_header("Round Leaderboard")
        self.leaderboard_screen.set_leaderboard(
            correct_choice=int(event.get("correct_choice", -1)),
            choices=self.question_screen.choices,
            standings=standings,
        )
        self.show_screen(self.leaderboard_screen)

    def _on_game_over(self, event: dict[str, Any]) -> None:
        self.question_screen.cancel_countdown()
        self.start_button.configure(state="normal", cursor="hand2")
        raw_standings = event.get("standings", [])
        standings = (
            [row for row in raw_standings if isinstance(row, dict)]
            if isinstance(raw_standings, list)
            else []
        )
        self.game_over_screen.set_standings(
            standings,
            terminated=bool(event.get("terminated", False)),
            reason=str(event.get("reason", "")),
        )
        self.show_screen(self.game_over_screen)

    def _on_error(self, event: dict[str, Any]) -> None:
        self._return_to_connect(
            str(event.get("reason", "Could not connect display."))
        )

    def _on_disconnected(self, event: dict[str, Any]) -> None:
        self._return_to_connect(
            str(event.get("reason", "Disconnected from server."))
        )

    def _return_to_connect(self, message: str) -> None:
        self.question_screen.cancel_countdown()
        self._set_connect_pending(False)
        self._set_connect_status(message, is_error=True)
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

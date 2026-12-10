"""Plain functional Tkinter screens for the LANswer client.

UI rules:
- Use default ``ttk`` widgets and ``grid`` layout only (no custom theme/colors).
- Never import ``socket``, ``threading``, ``common.protocol``, or ``common.messages``.
- Call callbacks provided by ``QuizClientApp``; all updates arrive on the UI thread.
"""

from __future__ import annotations

import math
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk
from typing import Any

from client.network import validate_nickname

COUNTDOWN_INTERVAL_MS = 250


class ConnectScreen(ttk.Frame):
    """Plain join form: server IP, port, nickname, Connect button, inline status."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        default_host: str,
        default_port: int,
        on_connect: Callable[[str, int, str], None],
    ) -> None:
        super().__init__(parent, padding=16)
        self._on_connect = on_connect

        self.host_var = tk.StringVar(value=default_host)
        self.port_var = tk.StringVar(value=str(default_port))
        self.nickname_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="")

        self.columnconfigure(1, weight=1)

        ttk.Label(self, text="LANswer").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12)
        )

        ttk.Label(self, text="Server IP:").grid(row=1, column=0, sticky="w", pady=4)
        self.host_entry = ttk.Entry(self, textvariable=self.host_var)
        self.host_entry.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=4)

        ttk.Label(self, text="Port:").grid(row=2, column=0, sticky="w", pady=4)
        self.port_entry = ttk.Entry(self, textvariable=self.port_var)
        self.port_entry.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=4)

        ttk.Label(self, text="Nickname:").grid(row=3, column=0, sticky="w", pady=4)
        self.nickname_entry = ttk.Entry(self, textvariable=self.nickname_var)
        self.nickname_entry.grid(row=3, column=1, sticky="ew", padx=(8, 0), pady=4)

        self.connect_button = ttk.Button(
            self, text="Connect", command=self.submit
        )
        self.connect_button.grid(
            row=4, column=0, columnspan=2, sticky="ew", pady=(12, 6)
        )

        self.status_label = ttk.Label(
            self, textvariable=self.status_var, wraplength=280
        )
        self.status_label.grid(row=5, column=0, columnspan=2, sticky="w", pady=4)

        for entry in (self.host_entry, self.port_entry, self.nickname_entry):
            entry.bind("<Return>", lambda _event: self.submit())

    def validate_inputs(self) -> tuple[str, int, str] | None:
        """Validate host, port, and nickname; show inline error and return None if invalid."""
        host = self.host_var.get().strip()
        if not host:
            self.status_var.set("Server host must not be empty.")
            return None

        raw_port = self.port_var.get().strip()
        try:
            port = int(raw_port)
        except ValueError:
            self.status_var.set("Port must be an integer between 1 and 65535.")
            return None
        if not 1 <= port <= 65535:
            self.status_var.set("Port must be an integer between 1 and 65535.")
            return None

        nickname = self.nickname_var.get().strip()
        error = validate_nickname(nickname)
        if error is not None:
            self.status_var.set(error)
            return None

        return host, port, nickname

    def submit(self) -> None:
        """Validate inputs, lock the Connect button, and initiate connection."""
        if str(self.connect_button["state"]) == "disabled":
            return
        parsed = self.validate_inputs()
        if parsed is None:
            return
        host, port, nickname = parsed
        self.set_pending(True)
        self._on_connect(host, port, nickname)

    def set_pending(self, pending: bool) -> None:
        """Disable controls while a connection/join attempt is in flight."""
        state = "disabled" if pending else "normal"
        self.connect_button.configure(state=state)
        if pending:
            self.status_var.set("Connecting...")

    def show_error(self, message: str) -> None:
        """Re-enable the Connect button and display an inline error message."""
        self.set_pending(False)
        self.status_var.set(message)


class LobbyScreen(ttk.Frame):
    """Plain lobby waiting screen showing the live player roster and notices."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=16)
        self._players: list[str] = []

        self.header_var = tk.StringVar(value="Lobby")
        self.count_var = tk.StringVar(value="Players (0):")
        self.status_var = tk.StringVar(value="Waiting for host to start the game...")
        self.notice_var = tk.StringVar(value="")

        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        ttk.Label(self, textvariable=self.header_var).grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )
        ttk.Label(self, textvariable=self.count_var).grid(
            row=1, column=0, sticky="w", pady=(0, 4)
        )

        self.player_listbox = tk.Listbox(self, height=8, exportselection=False)
        self.player_listbox.grid(row=2, column=0, sticky="nsew", pady=(0, 8))

        ttk.Label(self, textvariable=self.status_var).grid(
            row=3, column=0, sticky="w", pady=(0, 4)
        )
        ttk.Label(self, textvariable=self.notice_var).grid(
            row=4, column=0, sticky="w"
        )

    def set_joined(self, nickname: str) -> None:
        """Reset lobby view for the newly joined session."""
        self.header_var.set(f"Lobby — joined as {nickname}")
        self.notice_var.set("")
        self.set_players([nickname] if nickname else [])

    def set_players(self, players: list[str]) -> None:
        """Replace the displayed player list from a ``lobby_update`` event."""
        self._players = [str(name) for name in players]
        self.count_var.set(f"Players ({len(self._players)}):")
        self.player_listbox.delete(0, tk.END)
        for name in self._players:
            self.player_listbox.insert(tk.END, name)

    def on_player_left(self, nickname: str, reason: str = "disconnected") -> None:
        """Update the roster and show a notice when another player leaves."""
        self.notice_var.set(f"{nickname} {reason}.")
        updated = [name for name in self._players if name != nickname]
        if len(updated) != len(self._players):
            self.set_players(updated)


class QuestionScreen(ttk.Frame):
    """Plain question screen with presentational countdown and one-shot answer lock."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_answer: Callable[[int, int], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(parent, padding=16)
        self._on_answer = on_answer
        self._clock = clock
        self._question_index = 0
        self._answered = False
        self._active = False
        self._deadline = 0.0
        self._countdown_after_id: str | None = None
        self.choices: list[str] = []

        self.progress_var = tk.StringVar(value="")
        self.countdown_var = tk.StringVar(value="")
        self.question_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="")
        self.choice_buttons: list[ttk.Button] = []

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

        ttk.Label(
            self, textvariable=self.question_var, wraplength=420
        ).grid(row=1, column=0, sticky="w", pady=(0, 12))

        self._choices_frame = ttk.Frame(self)
        self._choices_frame.grid(row=2, column=0, sticky="ew")
        self._choices_frame.columnconfigure(0, weight=1)

        ttk.Label(self, textvariable=self.status_var, wraplength=420).grid(
            row=3, column=0, sticky="w", pady=(12, 0)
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
        """Render a new question, reset choice buttons, and start the countdown."""
        self.cancel_countdown()
        self._question_index = index
        self._answered = False
        self._active = True
        self._deadline = self._clock() + max(0.0, float(time_limit))
        self.choices = list(choices)

        self.progress_var.set(f"Question {index + 1} of {total}")
        self.question_var.set(text)
        self.status_var.set("")

        for btn in self.choice_buttons:
            btn.destroy()
        self.choice_buttons = []

        for choice_idx, choice_text in enumerate(choices):
            btn = ttk.Button(
                self._choices_frame,
                text=choice_text,
                command=lambda idx=choice_idx: self.select_choice(idx),
            )
            btn.grid(row=choice_idx, column=0, sticky="ew", pady=4)
            self.choice_buttons.append(btn)

        remaining = self._refresh_countdown()
        if remaining > 0:
            self._schedule_countdown()

    def select_choice(self, choice_index: int) -> None:
        """Lock all choices and forward a single answer for the active question."""
        if not self._active or self._answered:
            return
        if not 0 <= choice_index < len(self.choice_buttons):
            return

        self._answered = True
        for btn in self.choice_buttons:
            btn.configure(state="disabled")

        choice_text = str(self.choice_buttons[choice_index].cget("text"))
        self.status_var.set(
            f"Answer submitted: {choice_text}. Waiting for results..."
        )
        self._on_answer(self._question_index, choice_index)

    def cancel_countdown(self) -> None:
        """Stop any pending countdown ``after`` callback and deactivate input."""
        self._active = False
        if self._countdown_after_id is not None:
            try:
                self.after_cancel(self._countdown_after_id)
            except tk.TclError:
                pass
            self._countdown_after_id = None

    def _remaining_seconds(self) -> int:
        return math.ceil(max(0.0, self._deadline - self._clock()))

    def _refresh_countdown(self) -> int:
        remaining = self._remaining_seconds()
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
        remaining = self._refresh_countdown()
        if remaining > 0:
            self._schedule_countdown()


def _render_standings(
    listbox: tk.Listbox,
    standings: list[dict[str, Any]],
) -> None:
    """Sort standings by score descending, nickname ascending, and populate ``listbox``."""
    ordered = sorted(
        standings,
        key=lambda row: (-int(row.get("score", 0)), str(row.get("nickname", ""))),
    )
    listbox.delete(0, tk.END)
    for idx, row in enumerate(ordered, start=1):
        rank = int(row.get("rank", idx))
        nickname = str(row.get("nickname", ""))
        score = int(row.get("score", 0))
        listbox.insert(tk.END, f"#{rank} {nickname} — {score}")


class ResultScreen(ttk.Frame):
    """Plain round result and leaderboard screen."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=16)
        self.outcome_var = tk.StringVar(value="")
        self.correct_choice_var = tk.StringVar(value="")

        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        ttk.Label(self, textvariable=self.outcome_var, wraplength=420).grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )
        ttk.Label(self, textvariable=self.correct_choice_var, wraplength=420).grid(
            row=1, column=0, sticky="w", pady=(0, 8)
        )
        ttk.Label(self, text="Leaderboard:").grid(
            row=2, column=0, sticky="w", pady=(0, 4)
        )

        self.standings_listbox = tk.Listbox(self, height=8, exportselection=False)
        self.standings_listbox.grid(row=3, column=0, sticky="nsew")

    def set_result(self, *, correct: bool, points: int, total_score: int) -> None:
        """Display the player's own round result and clear stale leaderboard state."""
        status = "Correct!" if correct else "Incorrect"
        self.outcome_var.set(
            f"{status} (+{points} pts, Total: {total_score})"
        )
        self.correct_choice_var.set("")
        self.standings_listbox.delete(0, tk.END)

    def set_leaderboard(
        self,
        *,
        correct_choice: int,
        choices: list[str],
        standings: list[dict[str, Any]],
    ) -> None:
        """Display the correct answer textually and render sorted standings."""
        if 0 <= correct_choice < len(choices):
            choice_text = choices[correct_choice]
        else:
            choice_text = f"Choice {correct_choice + 1}"
        self.correct_choice_var.set(f"Correct answer: {choice_text} [correct]")
        _render_standings(self.standings_listbox, standings)


class GameOverScreen(ttk.Frame):
    """Plain final standings screen with a local Back to lobby button."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_back_to_lobby: Callable[[], None],
    ) -> None:
        super().__init__(parent, padding=16)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        ttk.Label(self, text="Game Over — Final Standings").grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )

        self.standings_listbox = tk.Listbox(self, height=10, exportselection=False)
        self.standings_listbox.grid(row=1, column=0, sticky="nsew", pady=(0, 12))

        self.back_button = ttk.Button(
            self, text="Back to lobby", command=on_back_to_lobby
        )
        self.back_button.grid(row=2, column=0, sticky="ew")

    def set_standings(self, standings: list[dict[str, Any]]) -> None:
        """Populate final standings sorted by score."""
        _render_standings(self.standings_listbox, standings)

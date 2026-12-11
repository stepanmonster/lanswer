"""UPV-themed animated Tkinter screens for the LANswer client.

UI rules:
- Use ``grid`` layout; colors and fonts come from ``client.ui.theme``.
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
from client.ui import theme

COUNTDOWN_INTERVAL_MS = 50


class ConnectScreen(ttk.Frame):
    """UPV-styled join form with accent header bar and inline validation."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        default_host: str,
        default_port: int,
        on_connect: Callable[[str, int, str], None],
    ) -> None:
        super().__init__(parent, padding=24)
        self._on_connect = on_connect

        self.host_var = tk.StringVar(value=default_host)
        self.port_var = tk.StringVar(value=str(default_port))
        self.nickname_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="")

        self.columnconfigure(1, weight=1)

        # Top UPV Maroon + Gold Accent Banner
        banner = tk.Frame(self, bg=theme.UP_MAROON, height=6)
        banner.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        tk.Frame(banner, bg=theme.ACCENT, height=2).pack(side="bottom", fill="x")

        ttk.Label(self, text="LANswer", style="Title.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 2)
        )
        ttk.Label(
            self,
            text="University of the Philippines Visayas • LAN Quiz Arena",
            style="Subtitle.TLabel",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 18))

        ttk.Label(self, text="Server IP:", style="Bold.TLabel").grid(
            row=3, column=0, sticky="w", pady=6
        )
        self.host_entry = ttk.Entry(self, textvariable=self.host_var)
        self.host_entry.grid(row=3, column=1, sticky="ew", padx=(12, 0), pady=6)

        ttk.Label(self, text="Port:", style="Bold.TLabel").grid(
            row=4, column=0, sticky="w", pady=6
        )
        self.port_entry = ttk.Entry(self, textvariable=self.port_var)
        self.port_entry.grid(row=4, column=1, sticky="ew", padx=(12, 0), pady=6)

        ttk.Label(self, text="Nickname:", style="Bold.TLabel").grid(
            row=5, column=0, sticky="w", pady=6
        )
        self.nickname_entry = ttk.Entry(self, textvariable=self.nickname_var)
        self.nickname_entry.grid(row=5, column=1, sticky="ew", padx=(12, 0), pady=6)

        self.connect_button = ttk.Button(
            self, text="JOIN GAME", command=self.submit
        )
        self.connect_button.grid(
            row=6, column=0, columnspan=2, sticky="ew", pady=(18, 8)
        )

        self.status_label = ttk.Label(
            self, textvariable=self.status_var, wraplength=480, style="Muted.TLabel"
        )
        self.status_label.grid(row=7, column=0, columnspan=2, sticky="w", pady=4)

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
            self.status_var.set("Connecting to UPV arena...")

    def show_error(self, message: str) -> None:
        """Re-enable the Connect button and display an inline error message."""
        self.set_pending(False)
        self.status_var.set(message)


class LobbyScreen(ttk.Frame):
    """Animated lobby waiting screen showing the live player roster and pulse beacon."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=20)
        self._players: list[str] = []

        self.header_var = tk.StringVar(value="Lobby")
        self.count_var = tk.StringVar(value="Players (0):")
        self.status_var = tk.StringVar(value="Waiting for host to start the game...")
        self.notice_var = tk.StringVar(value="")

        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        ttk.Label(self, textvariable=self.header_var, style="Heading.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )
        ttk.Label(self, textvariable=self.count_var, style="Accent.TLabel").grid(
            row=1, column=0, sticky="w", pady=(0, 6)
        )

        self.player_listbox = tk.Listbox(self, height=8, exportselection=False)
        self.player_listbox.grid(row=2, column=0, sticky="nsew", pady=(0, 12))

        status_row = ttk.Frame(self)
        status_row.grid(row=3, column=0, sticky="w", pady=(0, 4))
        self.beacon = theme.PulseBeacon(status_row)
        self.beacon.grid(row=0, column=0, padx=(0, 8))
        ttk.Label(status_row, textvariable=self.status_var).grid(
            row=0, column=1, sticky="w"
        )

        ttk.Label(self, textvariable=self.notice_var, style="Muted.TLabel").grid(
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
        self.count_var.set(f"Players in Arena ({len(self._players)}):")
        self.player_listbox.delete(0, tk.END)
        for idx, name in enumerate(self._players, start=1):
            self.player_listbox.insert(tk.END, f"  {idx}.  {name}")

    def on_player_left(self, nickname: str, reason: str = "disconnected") -> None:
        """Update the roster and show a notice when another player leaves."""
        self.notice_var.set(f"{nickname} {reason}.")
        updated = [name for name in self._players if name != nickname]
        if len(updated) != len(self._players):
            self.set_players(updated)


class QuestionScreen(ttk.Frame):
    """Animated question screen with smooth countdown bar, hover highlights, and 2x2 UPV tiles."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_answer: Callable[[int, int], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(parent, padding=20)
        self._on_answer = on_answer
        self._clock = clock
        self._question_index = 0
        self._answered = False
        self._active = False
        self._deadline = 0.0
        self._countdown_after_id: str | None = None
        self._stagger_ids: list[str] = []
        self.choices: list[str] = []

        self.progress_var = tk.StringVar(value="")
        self.countdown_var = tk.StringVar(value="")
        self.question_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="")
        self.choice_buttons: list[tk.Button] = []

        self.columnconfigure(0, weight=1)

        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        header.columnconfigure(0, weight=1)

        ttk.Label(header, textvariable=self.progress_var, style="Accent.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(header, textvariable=self.countdown_var, style="Bold.TLabel").grid(
            row=0, column=1, sticky="e"
        )
        self._duration = 0.0
        self.countdown_bar = theme.CountdownBar(header)
        self.countdown_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        # Question card frame with maroon border
        q_card = tk.Frame(
            self,
            bg=theme.PANEL,
            highlightbackground=theme.UP_MAROON,
            highlightthickness=2,
            padx=16,
            pady=16,
        )
        q_card.grid(row=1, column=0, sticky="ew", pady=16)
        q_card.columnconfigure(0, weight=1)

        tk.Label(
            q_card,
            textvariable=self.question_var,
            wraplength=540,
            font=theme.HEADING,
            bg=theme.PANEL,
            fg=theme.TEXT,
            justify="center",
        ).grid(row=0, column=0)

        self._choices_frame = ttk.Frame(self)
        self._choices_frame.grid(row=2, column=0, sticky="nsew")
        self._choices_frame.columnconfigure((0, 1), weight=1, uniform="tile")
        self._choices_frame.rowconfigure((0, 1), weight=1, uniform="tile")
        self.rowconfigure(2, weight=1)
        self._tiles: list[tk.Frame] = []

        for number in range(1, 5):
            self.winfo_toplevel().bind(
                str(number),
                lambda _event, idx=number - 1: self.select_choice(idx),
                add="+",
            )

        ttk.Label(self, textvariable=self.status_var, wraplength=480, style="Accent.TLabel").grid(
            row=3, column=0, sticky="w", pady=(12, 0)
        )

    def _cancel_stagger(self) -> None:
        for aid in self._stagger_ids:
            try:
                self.after_cancel(aid)
            except tk.TclError:
                pass
        self._stagger_ids.clear()

    def set_question(
        self,
        *,
        index: int,
        total: int,
        text: str,
        choices: list[str],
        time_limit: int | float,
    ) -> None:
        """Render a new question, animate choice tiles in, and start countdown."""
        self.cancel_countdown()
        self._cancel_stagger()
        self._question_index = index
        self._answered = False
        self._active = True
        self._deadline = self._clock() + max(0.0, float(time_limit))
        self.choices = list(choices)
        self._duration = float(time_limit)

        self.progress_var.set(f"Question {index + 1} of {total}")
        self.question_var.set(text)
        self.status_var.set("")

        for tile in self._tiles:
            tile.destroy()
        self._tiles = []
        self.choice_buttons = []

        for choice_idx, choice_text in enumerate(choices):
            shape, base_color = theme.TILES[choice_idx % len(theme.TILES)]
            hover_color = theme.TILES_HOVER[choice_idx % len(theme.TILES_HOVER)]

            tile = tk.Frame(
                self._choices_frame,
                bg=base_color,
                highlightthickness=2,
                highlightbackground=base_color,
            )
            tile.columnconfigure(0, weight=1)
            tile.rowconfigure(1, weight=1)

            badge = tk.Label(
                tile,
                text=f"{shape}  [{choice_idx + 1}]",
                bg=base_color,
                fg=theme.ACCENT,
                font=theme.BOLD,
            )
            badge.grid(row=0, column=0, sticky="w", padx=12, pady=(8, 0))

            btn = tk.Button(
                tile,
                text=choice_text,
                font=theme.BOLD,
                wraplength=230,
                bg=base_color,
                fg=theme.TEXT,
                activebackground=hover_color,
                activeforeground=theme.ACCENT,
                disabledforeground=theme.TEXT,
                relief="flat",
                borderwidth=0,
                cursor="hand2",
                highlightthickness=0,
                command=lambda idx=choice_idx: self.select_choice(idx),
            )
            btn.grid(row=1, column=0, sticky="nsew", padx=6, pady=(2, 8))

            # Hover animation bindings
            def _on_enter(_e: Any, t: tk.Frame = tile, b: tk.Label = badge, bt: tk.Button = btn, hc: str = hover_color) -> None:
                if not self._answered and self._active:
                    t.configure(bg=hc, highlightbackground=theme.ACCENT)
                    b.configure(bg=hc)
                    bt.configure(bg=hc)

            def _on_leave(_e: Any, t: tk.Frame = tile, b: tk.Label = badge, bt: tk.Button = btn, bc: str = base_color) -> None:
                if not self._answered and self._active:
                    t.configure(bg=bc, highlightbackground=bc)
                    b.configure(bg=bc)
                    bt.configure(bg=bc)

            for widget in (tile, badge, btn):
                widget.bind("<Enter>", _on_enter)
                widget.bind("<Leave>", _on_leave)

            self._tiles.append(tile)
            self.choice_buttons.append(btn)

            # Staggered entrance animation (45ms per tile)
            def _place_tile(t: tk.Frame = tile, idx: int = choice_idx) -> None:
                if t.winfo_exists():
                    t.grid(
                        row=idx // 2,
                        column=idx % 2,
                        sticky="nsew",
                        padx=6,
                        pady=6,
                    )

            if choice_idx == 0:
                _place_tile()
            else:
                try:
                    aid = self.after(choice_idx * 45, _place_tile)
                    self._stagger_ids.append(aid)
                except tk.TclError:
                    _place_tile()

        remaining = self._refresh_countdown()
        if remaining > 0:
            self._schedule_countdown()

    def select_choice(self, choice_index: int) -> None:
        """Lock all choices, highlight the chosen tile in UP Gold, and forward the answer."""
        if not self._active or self._answered:
            return
        if not 0 <= choice_index < len(self.choice_buttons):
            return

        self._answered = True
        for idx, btn in enumerate(self.choice_buttons):
            btn.configure(state="disabled", cursor="")
            tile = self._tiles[idx]
            if idx == choice_index:
                _, chosen_color = theme.TILES[idx % len(theme.TILES)]
                tile.configure(bg=chosen_color, highlightbackground=theme.ACCENT)
                for widget in tile.winfo_children():
                    widget.configure(bg=chosen_color)
            else:
                tile.configure(bg=theme.DIMMED, highlightbackground=theme.DIMMED)
                for widget in tile.winfo_children():
                    widget.configure(bg=theme.DIMMED)

        choice_text = str(self.choice_buttons[choice_index].cget("text"))
        self.status_var.set(
            f"Locked in: {choice_text} — Waiting for other Iskolars..."
        )
        self._on_answer(self._question_index, choice_index)

    def cancel_countdown(self) -> None:
        """Stop any pending countdown ``after`` callback and deactivate input."""
        self._active = False
        self._cancel_stagger()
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
        remaining = self._refresh_countdown()
        if remaining > 0:
            self._schedule_countdown()


def _render_standings(
    listbox: tk.Listbox,
    standings: list[dict[str, Any]],
    animate: bool = True,
) -> None:
    """Sort standings and populate ``listbox`` with UPV Maroon/Gold 1st place styling."""
    ordered = sorted(
        standings,
        key=lambda row: (-int(row.get("score", 0)), str(row.get("nickname", ""))),
    )
    listbox.delete(0, tk.END)

    def _insert_row(idx: int, row: dict[str, Any]) -> None:
        if not listbox.winfo_exists():
            return
        rank = int(row.get("rank", idx))
        nickname = str(row.get("nickname", ""))
        score = int(row.get("score", 0))
        crown = "★ " if rank == 1 else "   "
        listbox.insert(tk.END, f"{crown}#{rank}   {nickname}   —   {score} pts")
        if rank == 1:
            listbox.itemconfigure(tk.END, bg=theme.UP_MAROON, fg=theme.ACCENT)

    for idx, row in enumerate(ordered, start=1):
        if animate and idx > 1:
            try:
                listbox.after((idx - 1) * 60, lambda i=idx, r=row: _insert_row(i, r))
            except tk.TclError:
                _insert_row(idx, row)
        else:
            _insert_row(idx, row)


class ResultScreen(ttk.Frame):
    """Animated round result and leaderboard screen with personal rank callout."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=20)
        self.outcome_var = tk.StringVar(value="")
        self.rank_callout_var = tk.StringVar(value="")
        self.correct_choice_var = tk.StringVar(value="")
        self._score_anim_id: str | None = None

        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)

        self.outcome_label = ttk.Label(
            self, textvariable=self.outcome_var, wraplength=540, style="Heading.TLabel"
        )
        self.outcome_label.grid(row=0, column=0, sticky="w", pady=(0, 4))

        ttk.Label(
            self, textvariable=self.rank_callout_var, wraplength=540, style="Accent.TLabel"
        ).grid(row=1, column=0, sticky="w", pady=(0, 6))

        ttk.Label(self, textvariable=self.correct_choice_var, wraplength=480).grid(
            row=2, column=0, sticky="w", pady=(0, 12)
        )
        ttk.Label(self, text="Leaderboard", style="Bold.TLabel").grid(
            row=3, column=0, sticky="w", pady=(0, 4)
        )

        self.standings_listbox = tk.Listbox(self, height=8, exportselection=False)
        self.standings_listbox.grid(row=4, column=0, sticky="nsew")

    def set_result(self, *, correct: bool, points: int, total_score: int) -> None:
        """Animate the player's earned points rolling up to total_score."""
        if self._score_anim_id is not None:
            try:
                self.after_cancel(self._score_anim_id)
            except tk.TclError:
                pass
            self._score_anim_id = None

        self.outcome_label.configure(
            style="Success.TLabel" if correct else "Heading.TLabel"
        )
        status = "Correct!" if correct else "Incorrect"
        self.rank_callout_var.set("")
        self.correct_choice_var.set("")
        self.standings_listbox.delete(0, tk.END)

        if points <= 0:
            self.outcome_var.set(f"{status} (+0 pts, Total: {total_score})")
            return

        start_score = max(0, total_score - points)
        steps = 14
        step_num = 0

        def _animate_score() -> None:
            nonlocal step_num
            self._score_anim_id = None
            step_num += 1
            t = min(1.0, step_num / steps)
            eased = 1.0 - (1.0 - t) ** 3  # Cubic ease-out
            cur_pts = int(round(points * eased))
            cur_tot = int(round(start_score + points * eased))
            self.outcome_var.set(f"{status} (+{cur_pts} pts, Total: {cur_tot})")
            if step_num < steps:
                try:
                    self._score_anim_id = self.after(25, _animate_score)
                except tk.TclError:
                    pass

        _animate_score()

    def set_leaderboard(
        self,
        *,
        correct_choice: int,
        choices: list[str],
        standings: list[dict[str, Any]],
        player_nickname: str = "",
    ) -> None:
        """Display the correct answer, personal rank gap, and sorted standings."""
        if 0 <= correct_choice < len(choices):
            choice_text = choices[correct_choice]
        else:
            choice_text = f"Choice {correct_choice + 1}"
        self.correct_choice_var.set(f"Correct answer: {choice_text} [correct]")

        ordered = sorted(
            standings,
            key=lambda row: (-int(row.get("score", 0)), str(row.get("nickname", ""))),
        )
        if player_nickname and ordered:
            top_score = int(ordered[0].get("score", 0))
            for idx, row in enumerate(ordered, start=1):
                if str(row.get("nickname", "")) == player_nickname:
                    rank = int(row.get("rank", idx))
                    my_score = int(row.get("score", 0))
                    if rank == 1:
                        self.rank_callout_var.set("You're #1 — Leading the arena!")
                    else:
                        gap = max(0, top_score - my_score)
                        self.rank_callout_var.set(
                            f"You're #{rank}, {gap} pts behind 1st"
                        )
                    break

        _render_standings(self.standings_listbox, ordered, animate=True)


class GameOverScreen(ttk.Frame):
    """UPV final standings screen with a local Back to lobby button."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_back_to_lobby: Callable[[], None],
    ) -> None:
        super().__init__(parent, padding=20)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        ttk.Label(self, text="Final Standings", style="Title.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 2)
        )
        ttk.Label(
            self,
            text="Padayon, mga Iskolar ng Bayan!",
            style="Subtitle.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(0, 12))

        self.standings_listbox = tk.Listbox(self, height=10, exportselection=False)
        self.standings_listbox.grid(row=2, column=0, sticky="nsew", pady=(0, 14))

        self.back_button = ttk.Button(
            self, text="Back to Lobby", command=on_back_to_lobby
        )
        self.back_button.grid(row=3, column=0, sticky="ew")

    def set_standings(self, standings: list[dict[str, Any]]) -> None:
        """Populate final standings sorted by score."""
        _render_standings(self.standings_listbox, standings, animate=True)
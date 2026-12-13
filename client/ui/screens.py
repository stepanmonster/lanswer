"""UPV-themed Tkinter screens for the LANswer client.

UI rules:
- Use ``grid`` layout; colors, fonts, and reusable widgets come from ``client.ui.theme``.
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


def _bind_wraplength(
    container: tk.Misc,
    label: tk.Label | ttk.Label,
    *,
    padding: int = 48,
    minimum: int = 200,
    maximum: int | None = None,
) -> None:
    """Keep ``label`` wraplength synced to ``container`` width on resize."""

    def _update(event: tk.Event[Any]) -> None:
        width = getattr(event, "width", 0)
        if width <= 1:
            return
        target = max(minimum, width - padding)
        if maximum is not None:
            target = min(target, maximum)
        try:
            label.configure(wraplength=target)
        except tk.TclError:
            pass

    container.bind("<Configure>", _update, add="+")


class ConnectScreen(ttk.Frame):
    """UPV-styled centered join card with inline validation and focus management."""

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

        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        card_border = tk.Frame(
            self,
            bg=theme.PANEL,
            highlightthickness=1,
            highlightbackground=theme.PANEL_ALT,
        )
        card_border.grid(row=1, column=0, sticky="ew", padx=24)
        card_border.columnconfigure(0, weight=1)

        theme.build_upv_ribbon(card_border, height=6).grid(
            row=0, column=0, sticky="ew"
        )

        card = ttk.Frame(card_border, style="Card.TFrame", padding=(28, 22, 28, 24))
        card.grid(row=1, column=0, sticky="nsew")
        card.columnconfigure(1, weight=1)

        ttk.Label(card, text="LANswer", style="CardTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 2)
        )
        ttk.Label(
            card,
            text="University of the Philippines Visayas • LAN Quiz Arena",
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

        ttk.Label(card, text="Nickname:", style="CardBold.TLabel").grid(
            row=4, column=0, sticky="w", pady=(7, 2)
        )
        self.nickname_entry = ttk.Entry(card, textvariable=self.nickname_var)
        self.nickname_entry.grid(
            row=4, column=1, sticky="ew", padx=(14, 0), pady=(7, 2)
        )

        ttk.Label(
            card,
            text="1–20 characters, unique in the lobby",
            style="CardSmallMuted.TLabel",
        ).grid(row=5, column=1, sticky="w", padx=(14, 0), pady=(0, 6))

        self.connect_button = ttk.Button(
            card, text="Join Game", command=self.submit, cursor="hand2"
        )
        self.connect_button.grid(
            row=6, column=0, columnspan=2, sticky="ew", pady=(14, 8)
        )

        # Reserve space so inline errors never shift the form layout.
        card.rowconfigure(7, minsize=40)
        self.status_label = ttk.Label(
            card,
            textvariable=self.status_var,
            wraplength=460,
            style="CardMuted.TLabel",
        )
        self.status_label.grid(
            row=7, column=0, columnspan=2, sticky="nw", pady=(4, 0)
        )
        _bind_wraplength(card, self.status_label, padding=56, minimum=240)

        for entry in (self.host_entry, self.port_entry, self.nickname_entry):
            entry.bind("<Return>", lambda _event: self.submit())

    def on_show(self) -> None:
        """Move keyboard focus to the first empty input when this screen opens."""
        target = self.nickname_entry if self.host_var.get().strip() else self.host_entry
        try:
            target.focus_set()
        except tk.TclError:
            pass

    def _set_status(self, message: str, *, is_error: bool) -> None:
        self.status_label.configure(
            style="CardError.TLabel" if is_error else "CardMuted.TLabel"
        )
        self.status_var.set(message)

    def validate_inputs(self) -> tuple[str, int, str] | None:
        """Validate host, port, and nickname; focus the invalid field on error."""
        host = self.host_var.get().strip()
        if not host:
            self._set_status("Server host must not be empty.", is_error=True)
            self.host_entry.focus_set()
            return None

        raw_port = self.port_var.get().strip()
        try:
            port = int(raw_port)
        except ValueError:
            self._set_status(
                "Port must be an integer between 1 and 65535.", is_error=True
            )
            self.port_entry.focus_set()
            return None
        if not 1 <= port <= 65535:
            self._set_status(
                "Port must be an integer between 1 and 65535.", is_error=True
            )
            self.port_entry.focus_set()
            return None

        nickname = self.nickname_var.get().strip()
        error = validate_nickname(nickname)
        if error is not None:
            self._set_status(error, is_error=True)
            self.nickname_entry.focus_set()
            return None

        return host, port, nickname

    def submit(self) -> None:
        """Validate inputs, lock controls, and initiate connection."""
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
        self.connect_button.configure(state=state, cursor="" if pending else "hand2")
        for entry in (self.host_entry, self.port_entry, self.nickname_entry):
            entry.configure(state=state)
        if pending:
            self._set_status("Connecting to UPV arena…", is_error=False)
        else:
            self._set_status("", is_error=False)

    def show_error(self, message: str) -> None:
        """Re-enable controls and display a high-contrast inline error message."""
        self.set_pending(False)
        self._set_status(message, is_error=True)


class LobbyScreen(ttk.Frame):
    """Lobby waiting screen showing the live scrollable player roster and pulse beacon."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=24)
        self._players: list[str] = []
        self._my_nickname: str = ""

        self.header_var = tk.StringVar(value="Lobby")
        self.count_var = tk.StringVar(value="Players in Arena (0):")
        self.status_var = tk.StringVar(value="Waiting for host to start the game…")
        self.notice_var = tk.StringVar(value="")

        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        theme.build_upv_ribbon(self, height=6).grid(
            row=0, column=0, sticky="ew", pady=(0, 14)
        )

        self._header_label = ttk.Label(
            self, textvariable=self.header_var, style="Heading.TLabel"
        )
        self._header_label.grid(row=1, column=0, sticky="w", pady=(0, 6))
        _bind_wraplength(self, self._header_label, padding=48, minimum=260)

        ttk.Label(self, textvariable=self.count_var, style="Accent.TLabel").grid(
            row=2, column=0, sticky="w", pady=(0, 8)
        )

        self._list_wrapper, self.player_listbox = theme.create_scrolled_listbox(
            self, height=8
        )
        self._list_wrapper.grid(row=3, column=0, sticky="nsew", pady=(0, 14))

        self._empty_label = tk.Label(
            self._list_wrapper,
            text="No players in the arena yet.",
            bg=theme.PANEL,
            fg=theme.MUTED,
            font=theme.SUBTITLE,
        )
        self._empty_label.place(relx=0.5, rely=0.5, anchor="center")

        status_row = ttk.Frame(self)
        status_row.grid(row=4, column=0, sticky="ew", pady=(0, 6))
        status_row.columnconfigure(1, weight=1)

        self.beacon = theme.PulseBeacon(status_row)
        self.beacon.grid(row=0, column=0, padx=(0, 8))
        self._status_label = ttk.Label(status_row, textvariable=self.status_var)
        self._status_label.grid(row=0, column=1, sticky="w")
        _bind_wraplength(status_row, self._status_label, padding=36, minimum=240)

        self.rowconfigure(5, minsize=24)
        self.notice_label = ttk.Label(
            self, textvariable=self.notice_var, style="Muted.TLabel"
        )
        self.notice_label.grid(row=5, column=0, sticky="w")
        _bind_wraplength(self, self.notice_label, padding=48, minimum=240)

    def set_notice(self, message: str, *, is_error: bool = False) -> None:
        """Show a status notice or error below the lobby waiting line."""
        self.notice_label.configure(
            style="Error.TLabel" if is_error else "Muted.TLabel"
        )
        self.notice_var.set(message)

    def stop_animations(self) -> None:
        """Stop the pulse beacon timer cleanly on shutdown."""
        self.beacon.stop()

    def set_joined(self, nickname: str) -> None:
        """Reset lobby view for the newly joined session."""
        self._my_nickname = nickname
        self.header_var.set(f"Lobby — joined as {nickname}")
        self.set_notice("", is_error=False)
        self.set_players([nickname] if nickname else [])

    def set_players(self, players: list[str]) -> None:
        """Replace the displayed player list from a ``lobby_update`` event."""
        self._players = [str(name) for name in players]
        self.count_var.set(f"Players in Arena ({len(self._players)}):")
        self.player_listbox.delete(0, tk.END)
        for idx, name in enumerate(self._players):
            self.player_listbox.insert(tk.END, name)
            if self._my_nickname and name == self._my_nickname:
                self.player_listbox.itemconfigure(
                    idx, bg=theme.UP_MAROON, fg=theme.ACCENT
                )
        if self._players:
            self._empty_label.place_forget()
        else:
            self._empty_label.place(relx=0.5, rely=0.5, anchor="center")

    def on_player_left(self, nickname: str, reason: str = "disconnected") -> None:
        """Update the roster and show a notice when another player leaves."""
        self.set_notice(f"{nickname} {reason}.", is_error=False)
        updated = [name for name in self._players if name != nickname]
        if len(updated) != len(self._players):
            self.set_players(updated)


class QuestionScreen(ttk.Frame):
    """Question screen with smooth countdown bar, instant 2x2 UPV tiles, and 1-4 shortcuts."""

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
        self._duration = 0.0
        self._countdown_after_id: str | None = None
        self.choices: list[str] = []

        self.progress_var = tk.StringVar(value="")
        self.countdown_var = tk.StringVar(value="")
        self.question_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="")
        self.choice_buttons: list[tk.Button] = []
        self._tiles: list[tk.Frame] = []
        self._badges: list[tk.Label] = []

        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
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

        # Question card with UPV Maroon border and dynamic wraplength
        self._q_card = tk.Frame(
            self,
            bg=theme.PANEL,
            highlightbackground=theme.UP_MAROON,
            highlightthickness=2,
            padx=18,
            pady=12,
        )
        self._q_card.grid(row=1, column=0, sticky="ew", pady=(8, 12))
        self._q_card.columnconfigure(0, weight=1)

        self._question_label = tk.Label(
            self._q_card,
            textvariable=self.question_var,
            wraplength=640,
            font=theme.HEADING,
            bg=theme.PANEL,
            fg=theme.TEXT,
            justify="center",
        )
        self._question_label.grid(row=0, column=0, sticky="ew")
        _bind_wraplength(self._q_card, self._question_label, padding=24, minimum=240)

        self._choices_frame = ttk.Frame(self)
        self._choices_frame.grid(row=2, column=0, sticky="nsew")
        self._choices_frame.columnconfigure((0, 1), weight=1, uniform="tile")
        self._choices_frame.bind("<Configure>", self._sync_tile_wraplength)

        # Reserved footer slot prevents layout shifts when locking an answer.
        self.rowconfigure(3, minsize=44)
        self._footer = ttk.Frame(self)
        self._footer.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self._footer.columnconfigure(0, weight=1)

        self._hint_label = ttk.Label(
            self._footer,
            text="Tip: Press keys 1–4 or click a tile to lock in your answer",
            style="SmallMuted.TLabel",
        )
        self._hint_label.grid(row=0, column=0, sticky="w")

        self._status_label = ttk.Label(
            self._footer,
            textvariable=self.status_var,
            wraplength=640,
            style="Accent.TLabel",
            font=theme.BODY_BOLD,
        )
        _bind_wraplength(self._footer, self._status_label, padding=16, minimum=240)

        toplevel = self.winfo_toplevel()
        for number in range(1, 5):
            toplevel.bind(
                str(number),
                lambda event, idx=number - 1: self._on_key_choice(event, idx),
                add="+",
            )

    def _on_key_choice(self, event: tk.Event[Any], choice_index: int) -> None:
        """Handle numeric 1-4 shortcuts only when this screen is visible and active."""
        if not self._active or self._answered:
            return
        if not self.winfo_ismapped():
            return
        if isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        self.select_choice(choice_index)

    def _sync_tile_wraplength(self, event: tk.Event[Any]) -> None:
        width = getattr(event, "width", 0)
        if width <= 1 or not self.choice_buttons:
            return
        cols = 1 if len(self.choice_buttons) == 1 else 2
        tile_wrap = max(140, (width // cols) - 32)
        for btn in self.choice_buttons:
            try:
                btn.configure(wraplength=tile_wrap)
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
        """Render a new question with immediate 2x2 choice tiles and start countdown."""
        self.cancel_countdown()
        self._question_index = index
        self._answered = False
        self._active = True
        self._deadline = self._clock() + max(0.0, float(time_limit))
        self._duration = float(time_limit)
        self.choices = list(choices)

        self.progress_var.set(f"Question {index + 1} of {total}")
        self.question_var.set(text)
        self._question_label.configure(
            font=theme.HEADING_COMPACT if len(text) > 95 else theme.HEADING
        )
        self.status_var.set("")
        self._status_label.grid_remove()
        self._hint_label.grid(row=0, column=0, sticky="w")

        for tile in self._tiles:
            tile.destroy()
        self._tiles = []
        self._badges = []
        self.choice_buttons = []

        # Balance row weights for 2-choice vs 3-4-choice questions.
        num_rows = 1 if len(choices) <= 2 else 2
        self._choices_frame.rowconfigure(0, weight=1, uniform="tile")
        self._choices_frame.rowconfigure(
            1, weight=1 if num_rows == 2 else 0, uniform="tile" if num_rows == 2 else ""
        )

        max_choice_len = max((len(c) for c in choices), default=0)
        if max_choice_len > 80:
            btn_font = (theme.FAMILY, 9, "bold")
            badge_pady = (5, 0)
            btn_pady = (0, 4)
        elif max_choice_len > 50:
            btn_font = theme.BOLD_COMPACT
            badge_pady = (6, 1)
            btn_pady = (0, 6)
        else:
            btn_font = theme.BOLD
            badge_pady = (8, 2)
            btn_pady = (0, 8)
        current_width = self._choices_frame.winfo_width()
        initial_wrap = (
            max(160, (current_width // 2) - 28) if current_width > 200 else 320
        )

        for choice_idx, choice_text in enumerate(choices):
            shape, base_color = theme.TILES[choice_idx % len(theme.TILES)]
            hover_color = theme.TILES_HOVER[choice_idx % len(theme.TILES_HOVER)]
            active_color = theme.TILES_ACTIVE[choice_idx % len(theme.TILES_ACTIVE)]

            tile = tk.Frame(
                self._choices_frame,
                bg=base_color,
                highlightthickness=2,
                highlightbackground=base_color,
                cursor="hand2",
            )
            tile.columnconfigure(0, weight=1)
            tile.rowconfigure(1, weight=1)

            # High-contrast dark pill badge guarantees AAA (>10:1) contrast across all tiles.
            badge = tk.Label(
                tile,
                text=f" {shape}  {choice_idx + 1} ",
                bg=theme.BG,
                fg=theme.ACCENT,
                font=theme.BADGE_FONT,
                padx=6,
                pady=1,
                cursor="hand2",
            )
            badge.grid(row=0, column=0, sticky="w", padx=10, pady=badge_pady)

            btn = tk.Button(
                tile,
                text=choice_text,
                font=btn_font,
                wraplength=initial_wrap,
                bg=base_color,
                fg=theme.TEXT,
                activebackground=active_color,
                activeforeground=theme.TEXT,
                disabledforeground=theme.TEXT,
                relief="flat",
                borderwidth=0,
                cursor="hand2",
                highlightthickness=0,
                command=lambda idx=choice_idx: self.select_choice(idx),
            )
            btn.grid(row=1, column=0, sticky="nsew", padx=8, pady=btn_pady)

            def _apply_surface(
                t: tk.Frame,
                bt: tk.Button,
                surface: str,
                border: str,
            ) -> None:
                t.configure(bg=surface, highlightbackground=border)
                bt.configure(bg=surface)

            def _on_enter(
                _e: Any,
                t: tk.Frame = tile,
                bt: tk.Button = btn,
                hc: str = hover_color,
            ) -> None:
                if not self._answered and self._active:
                    _apply_surface(t, bt, hc, theme.ACCENT)

            def _on_leave(
                _e: Any,
                t: tk.Frame = tile,
                bt: tk.Button = btn,
                bc: str = base_color,
            ) -> None:
                if not self._answered and self._active:
                    border = theme.ACCENT if bt.focus_get() is bt else bc
                    _apply_surface(t, bt, bc, border)

            def _on_press(
                _e: Any,
                t: tk.Frame = tile,
                bt: tk.Button = btn,
                ac: str = active_color,
            ) -> None:
                if not self._answered and self._active:
                    _apply_surface(t, bt, ac, theme.ACCENT)

            def _on_focus_in(
                _e: Any,
                t: tk.Frame = tile,
            ) -> None:
                if not self._answered and self._active:
                    t.configure(highlightbackground=theme.ACCENT)

            def _on_focus_out(
                _e: Any,
                t: tk.Frame = tile,
                bc: str = base_color,
            ) -> None:
                if not self._answered and self._active:
                    t.configure(highlightbackground=bc)

            for widget in (tile, badge, btn):
                widget.bind("<Enter>", _on_enter)
                widget.bind("<Leave>", _on_leave)
                widget.bind("<ButtonPress-1>", _on_press, add="+")

            # Eliminate dead zones: clicking the tile frame or pill badge selects the choice.
            tile.bind(
                "<ButtonRelease-1>",
                lambda _e, idx=choice_idx: self.select_choice(idx),
            )
            badge.bind(
                "<ButtonRelease-1>",
                lambda _e, idx=choice_idx: self.select_choice(idx),
            )
            btn.bind("<FocusIn>", _on_focus_in)
            btn.bind("<FocusOut>", _on_focus_out)

            # Place all tiles immediately so players can read every option without shift.
            tile.grid(
                row=choice_idx // 2,
                column=choice_idx % 2,
                sticky="nsew",
                padx=6,
                pady=6,
            )

            self._tiles.append(tile)
            self._badges.append(badge)
            self.choice_buttons.append(btn)

        remaining = self._refresh_countdown()
        if remaining > 0:
            self._schedule_countdown()

    def _show_footer_status(self, message: str, *, style: str = "Accent.TLabel") -> None:
        self._hint_label.grid_remove()
        self._status_label.configure(style=style)
        self.status_var.set(message)
        self._status_label.grid(row=0, column=0, sticky="w")

    def select_choice(self, choice_index: int) -> None:
        """Lock all choices, highlight the chosen tile in UP Gold, and forward the answer."""
        if not self._active or self._answered:
            return
        if not 0 <= choice_index < len(self.choice_buttons):
            return

        self._answered = True
        for idx, btn in enumerate(self.choice_buttons):
            tile = self._tiles[idx]
            badge = self._badges[idx]
            shape, chosen_color = theme.TILES[idx % len(theme.TILES)]
            tile.configure(cursor="")
            badge.configure(cursor="")
            if idx == choice_index:
                btn.configure(
                    state="disabled",
                    cursor="",
                    bg=chosen_color,
                    disabledforeground=theme.TEXT,
                )
                tile.configure(bg=chosen_color, highlightbackground=theme.ACCENT)
                badge.configure(
                    text=f" {shape}  {idx + 1}  ✓ ",
                    bg=theme.BG,
                    fg=theme.ACCENT,
                )
            else:
                btn.configure(
                    state="disabled",
                    cursor="",
                    bg=theme.DIMMED,
                    disabledforeground=theme.DIMMED_TEXT,
                )
                tile.configure(bg=theme.DIMMED, highlightbackground=theme.DIMMED)
                badge.configure(bg=theme.BG, fg=theme.DIMMED_TEXT)

        choice_text = str(self.choice_buttons[choice_index].cget("text"))
        self._show_footer_status(
            f"Locked in: {choice_text} — Waiting for other Iskolars…",
            style="Accent.TLabel",
        )
        self._on_answer(self._question_index, choice_index)

    def _lock_timeout(self) -> None:
        """Disable choices locally once the countdown reaches 0 without an answer."""
        if self._answered:
            return
        self._answered = True
        for idx, btn in enumerate(self.choice_buttons):
            tile = self._tiles[idx]
            badge = self._badges[idx]
            tile.configure(
                bg=theme.DIMMED, highlightbackground=theme.DIMMED, cursor=""
            )
            badge.configure(bg=theme.BG, fg=theme.DIMMED_TEXT, cursor="")
            btn.configure(
                state="disabled",
                cursor="",
                bg=theme.DIMMED,
                disabledforeground=theme.DIMMED_TEXT,
            )
        self._show_footer_status(
            "Time's up! Waiting for results…", style="Error.TLabel"
        )

    def cancel_countdown(self) -> None:
        """Stop any pending countdown ``after`` callbacks and deactivate input."""
        self._active = False
        self.countdown_bar.stop()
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
        remaining = self._refresh_countdown()
        if remaining > 0:
            self._schedule_countdown()
        else:
            self._lock_timeout()


def _sort_standings(standings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort standings by score descending, then nickname ascending."""
    return sorted(
        standings,
        key=lambda row: (-int(row.get("score", 0)), str(row.get("nickname", ""))),
    )


def _render_standings(
    listbox: tk.Listbox,
    standings: list[dict[str, Any]],
    *,
    player_nickname: str = "",
) -> list[dict[str, Any]]:
    """Synchronously populate ``listbox`` with UPV Maroon/Gold 1st place and self highlights."""
    ordered = _sort_standings(standings)
    listbox.delete(0, tk.END)
    for idx, row in enumerate(ordered, start=1):
        rank = int(row.get("rank", idx))
        nickname = str(row.get("nickname", ""))
        score = int(row.get("score", 0))
        crown = "★ " if rank == 1 else "    "
        you_tag = "  (you)" if player_nickname and nickname == player_nickname else ""
        listbox.insert(tk.END, f"{crown}#{rank}   {nickname}{you_tag}   —   {score} pts")
        if rank == 1:
            listbox.itemconfigure(tk.END, bg=theme.UP_MAROON, fg=theme.ACCENT)
        elif player_nickname and nickname == player_nickname:
            listbox.itemconfigure(tk.END, bg=theme.UP_GREEN, fg=theme.TEXT)
    return ordered


class ResultScreen(ttk.Frame):
    """Round result and leaderboard screen with semantic outcome card and rank callout."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=24)
        self.outcome_var = tk.StringVar(value="")
        self.rank_callout_var = tk.StringVar(value="")
        self.correct_choice_var = tk.StringVar(value="")

        self.columnconfigure(0, weight=1)
        self.rowconfigure(5, weight=1)

        theme.build_upv_ribbon(self, height=6).grid(
            row=0, column=0, sticky="ew", pady=(0, 14)
        )

        # Semantic outcome banner card
        self._outcome_card = tk.Frame(
            self,
            bg=theme.PANEL,
            highlightthickness=2,
            highlightbackground=theme.UP_MAROON,
            padx=16,
            pady=12,
        )
        self._outcome_card.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self._outcome_card.columnconfigure(0, weight=1)

        self.outcome_label = tk.Label(
            self._outcome_card,
            textvariable=self.outcome_var,
            wraplength=580,
            font=theme.HEADING,
            bg=theme.PANEL,
            fg=theme.TEXT,
            anchor="w",
            justify="left",
        )
        self.outcome_label.grid(row=0, column=0, sticky="w")
        _bind_wraplength(
            self._outcome_card, self.outcome_label, padding=40, minimum=240
        )

        # Personal rank callout (hidden automatically when empty, e.g. on Host Display)
        self._rank_label = ttk.Label(
            self,
            textvariable=self.rank_callout_var,
            wraplength=580,
            style="Accent.TLabel",
        )
        _bind_wraplength(self, self._rank_label, padding=48, minimum=240)

        # Correct answer reveal card (hidden until leaderboard arrives)
        self._correct_card = tk.Frame(
            self,
            bg=theme.UP_GREEN_SURFACE,
            highlightthickness=1,
            highlightbackground=theme.UP_GREEN_LIGHT,
            padx=14,
            pady=10,
        )
        self._correct_card.columnconfigure(0, weight=1)
        self._correct_label = tk.Label(
            self._correct_card,
            textvariable=self.correct_choice_var,
            wraplength=560,
            font=theme.BODY,
            bg=theme.UP_GREEN_SURFACE,
            fg=theme.TEXT,
            anchor="w",
            justify="left",
        )
        self._correct_label.grid(row=0, column=0, sticky="w")
        _bind_wraplength(
            self._correct_card, self._correct_label, padding=36, minimum=240
        )

        ttk.Label(self, text="Leaderboard", style="Bold.TLabel").grid(
            row=4, column=0, sticky="w", pady=(8, 6)
        )

        self._list_wrapper, self.standings_listbox = theme.create_scrolled_listbox(
            self, height=8
        )
        self._list_wrapper.grid(row=5, column=0, sticky="nsew")

        self._empty_label = tk.Label(
            self._list_wrapper,
            text="No scores recorded yet.",
            bg=theme.PANEL,
            fg=theme.MUTED,
            font=theme.SUBTITLE,
        )

    def _style_outcome(self, *, surface: str, border: str, fg: str) -> None:
        self._outcome_card.configure(bg=surface, highlightbackground=border)
        self.outcome_label.configure(bg=surface, fg=fg)

    def set_host_header(self, title: str) -> None:
        """Configure the banner for neutral host-display leaderboard reveals."""
        self._style_outcome(
            surface=theme.PANEL, border=theme.UP_MAROON, fg=theme.TEXT
        )
        self.outcome_var.set(title)
        self.rank_callout_var.set("")
        self._rank_label.grid_remove()

    def set_result(self, *, correct: bool, points: int, total_score: int) -> None:
        """Display the player's authoritative round result immediately."""
        if correct:
            self._style_outcome(
                surface=theme.UP_GREEN_SURFACE,
                border=theme.UP_GREEN_LIGHT,
                fg=theme.SUCCESS,
            )
            status = "Correct!"
        else:
            self._style_outcome(
                surface=theme.DANGER_SURFACE,
                border=theme.DANGER,
                fg=theme.DANGER,
            )
            status = "Incorrect"

        self.outcome_var.set(f"{status} (+{points} pts, Total: {total_score})")
        self.rank_callout_var.set("")
        self._rank_label.grid_remove()
        self.correct_choice_var.set("")
        self._correct_card.grid_remove()
        self.standings_listbox.delete(0, tk.END)
        self._empty_label.place_forget()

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
        self._correct_card.grid(row=3, column=0, sticky="ew", pady=(2, 8))

        ordered = _render_standings(
            self.standings_listbox,
            standings,
            player_nickname=player_nickname,
        )

        if ordered:
            self._empty_label.place_forget()
        else:
            self._empty_label.place(relx=0.5, rely=0.5, anchor="center")

        callout = ""
        if player_nickname and ordered:
            top_score = int(ordered[0].get("score", 0))
            for idx, row in enumerate(ordered, start=1):
                if str(row.get("nickname", "")) == player_nickname:
                    rank = int(row.get("rank", idx))
                    my_score = int(row.get("score", 0))
                    if rank == 1:
                        callout = "You're #1 — Leading the arena!"
                    else:
                        gap = max(0, top_score - my_score)
                        callout = f"You're #{rank} — {gap} pts behind 1st"
                    break

        self.rank_callout_var.set(callout)
        if callout:
            self._rank_label.grid(row=2, column=0, sticky="w", pady=(0, 6))
        else:
            self._rank_label.grid_remove()


class GameOverScreen(ttk.Frame):
    """UPV final standings screen with Champion spotlight and Back to Lobby button."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_back_to_lobby: Callable[[], None],
    ) -> None:
        super().__init__(parent, padding=24)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)

        theme.build_upv_ribbon(self, height=6).grid(
            row=0, column=0, sticky="ew", pady=(0, 14)
        )

        self.title_var = tk.StringVar(value="Final Standings")
        self.subtitle_var = tk.StringVar(value="Padayon, mga Iskolar ng Bayan!")

        ttk.Label(self, textvariable=self.title_var, style="Title.TLabel").grid(
            row=1, column=0, sticky="w", pady=(0, 2)
        )
        ttk.Label(
            self,
            textvariable=self.subtitle_var,
            style="Subtitle.TLabel",
        ).grid(row=2, column=0, sticky="w", pady=(0, 12))

        self.champion_var = tk.StringVar(value="")
        self._champion_card = tk.Frame(
            self,
            bg=theme.UP_MAROON,
            highlightthickness=2,
            highlightbackground=theme.ACCENT,
            padx=16,
            pady=12,
        )
        self._champion_card.columnconfigure(0, weight=1)
        self._champion_label = tk.Label(
            self._champion_card,
            textvariable=self.champion_var,
            font=theme.BOLD,
            bg=theme.UP_MAROON,
            fg=theme.ACCENT,
            anchor="w",
            justify="left",
            wraplength=560,
        )
        self._champion_label.grid(row=0, column=0, sticky="w")
        _bind_wraplength(
            self._champion_card, self._champion_label, padding=40, minimum=240
        )

        self._list_wrapper, self.standings_listbox = theme.create_scrolled_listbox(
            self, height=8
        )
        self._list_wrapper.grid(row=4, column=0, sticky="nsew", pady=(0, 14))

        self._empty_label = tk.Label(
            self._list_wrapper,
            text="No final standings recorded.",
            bg=theme.PANEL,
            fg=theme.MUTED,
            font=theme.SUBTITLE,
        )

        self.back_button = ttk.Button(
            self, text="Back to Lobby", command=on_back_to_lobby, cursor="hand2"
        )
        self.back_button.grid(row=5, column=0, sticky="ew")

    def set_standings(
        self,
        standings: list[dict[str, Any]],
        *,
        player_nickname: str = "",
        terminated: bool = False,
        reason: str = "",
    ) -> None:
        """Populate final standings sorted by score and update the spotlight banner."""
        ordered = _render_standings(
            self.standings_listbox,
            standings,
            player_nickname=player_nickname,
        )
        if terminated:
            self.title_var.set("Game Terminated")
            self.subtitle_var.set(reason or "The host ended this round early.")
            self._champion_card.configure(
                bg=theme.DANGER_SURFACE, highlightbackground=theme.DANGER
            )
            self._champion_label.configure(
                bg=theme.DANGER_SURFACE, fg=theme.DANGER
            )
            self.champion_var.set(
                "Round terminated by host — partial standings recorded below."
                if ordered
                else "Round terminated by host — no scores recorded."
            )
            self._champion_card.grid(row=3, column=0, sticky="ew", pady=(0, 12))
            if ordered:
                self._empty_label.place_forget()
            else:
                self._empty_label.place(relx=0.5, rely=0.5, anchor="center")
            return

        self.title_var.set("Final Standings")
        self.subtitle_var.set("Padayon, mga Iskolar ng Bayan!")
        self._champion_card.configure(
            bg=theme.UP_MAROON, highlightbackground=theme.ACCENT
        )
        self._champion_label.configure(bg=theme.UP_MAROON, fg=theme.ACCENT)

        if not ordered:
            self.champion_var.set("")
            self._champion_card.grid_remove()
            self._empty_label.place(relx=0.5, rely=0.5, anchor="center")
            return

        self._empty_label.place_forget()
        top_score = int(ordered[0].get("score", 0))
        winners = [
            str(row.get("nickname", ""))
            for row in ordered
            if int(row.get("score", 0)) == top_score
        ]
        if len(winners) == 1:
            self.champion_var.set(f"★ Champion: {winners[0]}  —  {top_score} pts")
        else:
            joined = ", ".join(winners)
            self.champion_var.set(f"★ Co-Champions: {joined}  —  {top_score} pts")
        self._champion_card.grid(row=3, column=0, sticky="ew", pady=(0, 12))

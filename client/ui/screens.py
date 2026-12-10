"""Plain functional Tkinter screens for the LANswer client.

UI rules:
- Use default ``ttk`` widgets and ``grid`` layout only (no custom theme/colors).
- Never import ``socket``, ``threading``, ``common.protocol``, or ``common.messages``.
- Call callbacks provided by ``QuizClientApp``; all updates arrive on the UI thread.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from client.network import validate_nickname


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

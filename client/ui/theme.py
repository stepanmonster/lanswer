"""UPV Maroon, Forest Green, and Gold theme with smooth Tkinter animations."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

# Softened UPV palette: warm slate surfaces, with maroon, green, and gold as accents
BG = "#1E1B1D"          # Warm charcoal background
PANEL = "#2A2528"       # Elevated card surface
PANEL_ALT = "#3A3337"   # Secondary panel / countdown track
UP_MAROON = "#7E2E35"   # Softened UP Maroon
UP_MAROON_HOVER = "#8F3A42"
UP_GREEN = "#2F5D46"    # Softened UP Forest Green
UP_GREEN_LIGHT = "#5FA37D"
ACCENT = "#EFC978"      # Soft gold
TEXT = "#F3EEE8"        # Warm off-white, less glare than pure white
MUTED = "#BFB3B5"       # Muted warm gray
DIMMED = "#353033"      # Locked / unselected tile color
DANGER = "#E57373"      # Countdown alert
SUCCESS = "#82C99D"     # Correct-answer text

# 2x2 Answer Tiles (muted, evenly weighted so none shouts over the others)
TILES = (
    ("▲", "#833A40"),  # Rosewood
    ("◆", "#2F5D46"),  # Pine
    ("●", "#755A26"),  # Ochre
    ("■", "#315A6E"),  # Sea slate
)

TILES_HOVER = (
    "#94464C",
    "#3A6D54",
    "#86682E",
    "#3D6A80",
)

FAMILY = "Segoe UI"
BODY = (FAMILY, 12)
BOLD = (FAMILY, 14, "bold")
HEADING = (FAMILY, 20, "bold")
TITLE = (FAMILY, 32, "bold")
SUBTITLE = (FAMILY, 13, "italic")


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert '#RRGGBB' to an (r, g, b) integer tuple."""
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    """Convert an (r, g, b) tuple to '#RRGGBB'."""
    r = max(0, min(255, int(rgb[0])))
    g = max(0, min(255, int(rgb[1])))
    b = max(0, min(255, int(rgb[2])))
    return f"#{r:02x}{g:02x}{b:02x}"


def lerp_color(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate between two hex colors for t in [0.0, 1.0]."""
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    return rgb_to_hex((
        r1 + (r2 - r1) * t,
        g1 + (g2 - g1) * t,
        b1 + (b2 - b1) * t,
    ))


def apply_theme(root: tk.Misc) -> None:
    """Apply the UPV theme across the root window and ttk widgets."""
    root.configure(bg=BG)
    root.minsize(640, 580)

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BG, foreground=TEXT, font=BODY)
    style.configure("Card.TFrame", background=PANEL)
    style.configure("Title.TLabel", font=TITLE, foreground=ACCENT)
    style.configure("Subtitle.TLabel", font=SUBTITLE, foreground=MUTED)
    style.configure("Heading.TLabel", font=HEADING, foreground=TEXT)
    style.configure("Bold.TLabel", font=BOLD, foreground=TEXT)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Accent.TLabel", font=BOLD, foreground=ACCENT)
    style.configure("Success.TLabel", font=HEADING, foreground=SUCCESS)

    style.configure(
        "TEntry",
        fieldbackground=TEXT,
        foreground=BG,
        insertcolor=UP_MAROON,
        padding=10,
        borderwidth=0,
    )
    style.configure(
        "TButton",
        background=UP_MAROON,
        foreground=TEXT,
        font=BOLD,
        padding=(14, 10),
        borderwidth=1,
        bordercolor=UP_MAROON_HOVER,
    )
    style.map(
        "TButton",
        background=[("disabled", DIMMED), ("active", UP_MAROON_HOVER)],
        foreground=[("disabled", MUTED), ("active", TEXT)],
    )

    for key, value in (
        ("background", PANEL),
        ("foreground", TEXT),
        ("font", BOLD),
        ("borderWidth", 0),
        ("highlightThickness", 1),
        ("highlightBackground", PANEL_ALT),
        ("selectBackground", UP_MAROON),
        ("selectForeground", ACCENT),
        ("activeStyle", "none"),
    ):
        root.option_add(f"*Listbox.{key}", value)


class CountdownBar(tk.Canvas):
    """Smooth 60-FPS animated countdown bar with UPV Gold-to-Crimson transition."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, height=14, bg=PANEL, highlightthickness=0)
        self._fraction = 1.0
        self._display_fraction = 1.0
        self._anim_id: str | None = None
        self.bind("<Configure>", lambda _event: self._draw())

    def set_fraction(self, fraction: float) -> None:
        target = min(1.0, max(0.0, fraction))
        # Reset immediately if a new round starts
        if target > self._display_fraction + 0.2:
            self._display_fraction = target
        self._fraction = target
        self._ensure_animating()

    def _ensure_animating(self) -> None:
        if self._anim_id is None:
            self._tick()

    def _tick(self) -> None:
        self._anim_id = None
        diff = self._fraction - self._display_fraction
        if abs(diff) < 0.002:
            self._display_fraction = self._fraction
            self._draw()
            return
        self._display_fraction += diff * 0.35
        self._draw()
        try:
            self._anim_id = self.after(16, self._tick)
        except tk.TclError:
            pass

    def _draw(self) -> None:
        self.delete("all")
        w = max(1, self.winfo_width())
        h = max(1, self.winfo_height())

        # Track background
        self.create_rectangle(0, 2, w, h - 2, fill=PANEL_ALT, width=0)

        fill_w = w * self._display_fraction
        if fill_w <= 0:
            return

        if self._display_fraction > 0.35:
            color = ACCENT
        elif self._display_fraction > 0.15:
            t = (0.35 - self._display_fraction) / 0.20
            color = lerp_color(ACCENT, DANGER, t)
        else:
            color = DANGER

        self.create_rectangle(0, 2, fill_w, h - 2, fill=color, width=0)
        # Leading edge marker
        spark_x = max(0, fill_w - 4)
        self.create_rectangle(spark_x, 0, fill_w, h, fill=TEXT, width=0)


class PulseBeacon(tk.Canvas):
    """Animated breathing status indicator for live lobby/waiting states."""

    def __init__(self, parent: tk.Misc, color: str = UP_GREEN_LIGHT) -> None:
        super().__init__(parent, width=18, height=18, bg=BG, highlightthickness=0)
        self._base_color = color
        self._phase = 0.0
        self._running = True
        self._after_id: str | None = None
        self.bind("<Destroy>", self._on_destroy)
        self._animate()

    def _on_destroy(self, _event: tk.Event[Any]) -> None:  # type: ignore[name-defined]
        self._running = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass

    def _animate(self) -> None:
        if not self._running:
            return
        self._phase = (self._phase + 0.12) % 6.28318
        import math
        pulse = (math.sin(self._phase) + 1.0) / 2.0  # 0.0 to 1.0
        self.delete("all")

        # Outer breathing ring
        ring_color = lerp_color(BG, self._base_color, 0.35 + 0.45 * pulse)
        pad = 2 + (1.0 - pulse) * 2.5
        self.create_oval(pad, pad, 18 - pad, 18 - pad, fill=ring_color, width=0)

        # Solid inner core
        self.create_oval(5, 5, 13, 13, fill=ACCENT, width=0)

        try:
            self._after_id = self.after(40, self._animate)
        except tk.TclError:
            self._running = False
"""UPV Maroon, Forest Green, and Gold theme tokens and reusable Tkinter widgets.

Every foreground/background pair is verified to meet WCAG 2.1 AA contrast
(>= 4.5:1 for text, >= 3.0:1 for UI boundaries) across resting, hover,
pressed, and disabled states.
"""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import font as tkfont, ttk
from typing import Any

# Warm UPV palette: warm charcoal surfaces with UP Maroon, Forest Green, and Gold accents
BG = "#1E1B1D"                # Warm charcoal background
PANEL = "#2A2528"             # Elevated card surface
PANEL_ALT = "#3A3337"         # Secondary surface / countdown track / hairline border
INPUT_BG = "#171416"          # Recessed input background (15.86:1 with TEXT)
INPUT_BORDER = "#786D73"      # Input boundary (>= 3.0:1 non-text contrast on PANEL)

UP_MAROON = "#7E2E35"         # Softened UP Maroon (7.82:1 with TEXT, 5.71:1 with ACCENT)
UP_MAROON_HOVER = "#943A43"   # Hover shift (6.18:1 with TEXT)
UP_MAROON_ACTIVE = "#642329"  # Tactile press darkening

UP_GREEN = "#2F5D46"          # Softened UP Forest Green (6.56:1 with TEXT)
UP_GREEN_HOVER = "#3B7055"    # Hover shift (5.01:1 with TEXT)
UP_GREEN_ACTIVE = "#244937"   # Tactile press darkening
UP_GREEN_LIGHT = "#5FA37D"    # Accent border / beacon tint
UP_GREEN_SURFACE = "#21362C"  # Tinted surface for correct-answer / positive callouts

ACCENT = "#EFC978"            # Soft UPV Gold (10.81:1 on BG)
TEXT = "#F3EEE8"              # Warm off-white (14.81:1 on BG, 13.06:1 on PANEL)
MUTED = "#C2B6B8"             # Muted warm gray (8.68:1 on BG, 7.66:1 on PANEL)
DIMMED = "#2F2A2D"            # Locked / unselected tile surface
DIMMED_TEXT = "#A29699"       # Recessed text on locked tiles (4.94:1 on DIMMED)

DANGER = "#F08A8A"            # High-contrast soft crimson (7.08:1 on BG, 6.25:1 on PANEL)
DANGER_BTN = "#8C262E"        # Destructive action button (7.60:1 with TEXT)
DANGER_BTN_HOVER = "#A3313A"  # Destructive hover shift (5.92:1 with TEXT)
DANGER_BTN_ACTIVE = "#6E1B22" # Destructive tactile press
DANGER_SURFACE = "#382226"    # Subtle crimson surface for incorrect / error banners
SUCCESS = "#82C99D"           # Correct-answer heading (8.77:1 on BG)

# 2x2 Answer Tiles: muted, evenly weighted hues all >= 5.0:1 with TEXT (base and hover)
TILES = (
    ("▲", "#833A40"),  # Rosewood
    ("◆", "#2F5D46"),  # Pine
    ("●", "#6B501D"),  # Deep Ochre
    ("■", "#2E566A"),  # Sea Slate
)

TILES_HOVER = (
    "#94434A",
    "#3B7055",
    "#7C5D23",
    "#3A687F",
)

TILES_ACTIVE = (
    "#6E2E34",
    "#244937",
    "#574016",
    "#234454",
)

FAMILY = "Segoe UI"
MONO_FAMILY = "Consolas"
SMALL = (FAMILY, 10)
BODY = (FAMILY, 12)
BODY_BOLD = (FAMILY, 11, "bold")
LABEL = (FAMILY, 11, "bold")
BOLD = (FAMILY, 13, "bold")
BOLD_COMPACT = (FAMILY, 10, "bold")
HEADING = (FAMILY, 18, "bold")
HEADING_COMPACT = (FAMILY, 13, "bold")
TITLE = (FAMILY, 30, "bold")
SUBTITLE = (FAMILY, 12, "italic")
MONO_BOLD = (MONO_FAMILY, 13, "bold")
BADGE_FONT = (FAMILY, 10, "bold")


def _resolve_family(root: tk.Misc, preferred: tuple[str, ...], fallback: str) -> str:
    """Pick the first installed font family from ``preferred`` or return ``fallback``."""
    try:
        available = set(tkfont.families(root))
    except tk.TclError:
        return fallback
    for name in preferred:
        if name in available:
            return name
    return fallback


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


def apply_theme(
    root: tk.Misc,
    *,
    geometry: str | None = "760x640",
    minsize: tuple[int, int] = (640, 560),
) -> None:
    """Apply the UPV theme across the root window and ttk widgets."""
    root.configure(bg=BG)
    if isinstance(root, (tk.Tk, tk.Toplevel)):
        root.minsize(*minsize)
        if geometry:
            root.geometry(geometry)

    sans = _resolve_family(
        root,
        ("Segoe UI", "SF Pro Display", "Helvetica Neue", "DejaVu Sans", "Arial"),
        FAMILY,
    )
    mono = _resolve_family(
        root,
        ("Cascadia Mono", "Consolas", "SF Mono", "DejaVu Sans Mono", "Courier New"),
        MONO_FAMILY,
    )

    small_font = (sans, 10)
    body_font = (sans, 12)
    bold_font = (sans, 13, "bold")
    heading_font = (sans, 19, "bold")
    title_font = (sans, 30, "bold")
    subtitle_font = (sans, 12, "italic")
    mono_bold_font = (mono, 13, "bold")

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BG, foreground=TEXT, font=body_font)

    # Surfaces
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=PANEL)

    # Typography labels on BG
    style.configure("TLabel", background=BG, foreground=TEXT, font=body_font)
    style.configure("Title.TLabel", background=BG, font=title_font, foreground=ACCENT)
    style.configure("Subtitle.TLabel", background=BG, font=subtitle_font, foreground=MUTED)
    style.configure("Heading.TLabel", background=BG, font=heading_font, foreground=TEXT)
    style.configure("Bold.TLabel", background=BG, font=bold_font, foreground=TEXT)
    style.configure("Muted.TLabel", background=BG, font=body_font, foreground=MUTED)
    style.configure("SmallMuted.TLabel", background=BG, font=small_font, foreground=MUTED)
    style.configure("Accent.TLabel", background=BG, font=bold_font, foreground=ACCENT)
    style.configure("Success.TLabel", background=BG, font=heading_font, foreground=SUCCESS)
    style.configure("Danger.TLabel", background=BG, font=heading_font, foreground=DANGER)
    style.configure("Error.TLabel", background=BG, font=body_font, foreground=DANGER)
    style.configure("Timer.TLabel", background=BG, font=mono_bold_font, foreground=TEXT)
    style.configure("TimerUrgent.TLabel", background=BG, font=mono_bold_font, foreground=DANGER)

    # Typography labels on PANEL cards
    style.configure("CardTitle.TLabel", background=PANEL, font=title_font, foreground=ACCENT)
    style.configure("CardSubtitle.TLabel", background=PANEL, font=subtitle_font, foreground=MUTED)
    style.configure("CardBold.TLabel", background=PANEL, font=bold_font, foreground=TEXT)
    style.configure("CardMuted.TLabel", background=PANEL, font=body_font, foreground=MUTED)
    style.configure("CardSmallMuted.TLabel", background=PANEL, font=small_font, foreground=MUTED)
    style.configure("CardError.TLabel", background=PANEL, font=body_font, foreground=DANGER)

    # Dark recessed inputs with crisp gold focus ring
    style.configure(
        "TEntry",
        fieldbackground=INPUT_BG,
        foreground=TEXT,
        insertcolor=ACCENT,
        bordercolor=INPUT_BORDER,
        lightcolor=INPUT_BORDER,
        darkcolor=INPUT_BORDER,
        padding=(12, 10),
        borderwidth=1,
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", ACCENT), ("disabled", PANEL_ALT)],
        lightcolor=[("focus", ACCENT), ("disabled", PANEL_ALT)],
        darkcolor=[("focus", ACCENT), ("disabled", PANEL_ALT)],
        fieldbackground=[("disabled", PANEL)],
        foreground=[("disabled", DIMMED_TEXT)],
    )

    # Primary UP Maroon action button
    style.configure(
        "TButton",
        background=UP_MAROON,
        foreground=TEXT,
        font=bold_font,
        padding=(16, 11),
        borderwidth=1,
        bordercolor=UP_MAROON_HOVER,
        focuscolor=ACCENT,
        focusthickness=2,
    )
    style.map(
        "TButton",
        background=[
            ("disabled", DIMMED),
            ("pressed", UP_MAROON_ACTIVE),
            ("active", UP_MAROON_HOVER),
        ],
        foreground=[("disabled", DIMMED_TEXT), ("active", TEXT)],
        bordercolor=[
            ("disabled", PANEL_ALT),
            ("focus", ACCENT),
            ("active", ACCENT),
        ],
    )

    # UP Forest Green primary button (Host Display Start Game)
    style.configure(
        "Success.TButton",
        background=UP_GREEN,
        foreground=TEXT,
        font=bold_font,
        padding=(16, 11),
        borderwidth=1,
        bordercolor=UP_GREEN_HOVER,
        focuscolor=ACCENT,
        focusthickness=2,
    )
    style.map(
        "Success.TButton",
        background=[
            ("disabled", DIMMED),
            ("pressed", UP_GREEN_ACTIVE),
            ("active", UP_GREEN_HOVER),
        ],
        foreground=[("disabled", DIMMED_TEXT), ("active", TEXT)],
        bordercolor=[
            ("disabled", PANEL_ALT),
            ("focus", ACCENT),
            ("active", ACCENT),
        ],
    )

    # Destructive crimson button (Host Display Terminate Game)
    style.configure(
        "Danger.TButton",
        background=DANGER_BTN,
        foreground=TEXT,
        font=(sans, 11, "bold"),
        padding=(14, 7),
        borderwidth=1,
        bordercolor=DANGER,
        focuscolor=ACCENT,
        focusthickness=2,
    )
    style.map(
        "Danger.TButton",
        background=[
            ("disabled", DIMMED),
            ("pressed", DANGER_BTN_ACTIVE),
            ("active", DANGER_BTN_HOVER),
        ],
        foreground=[("disabled", DIMMED_TEXT), ("active", TEXT)],
        bordercolor=[
            ("disabled", PANEL_ALT),
            ("focus", ACCENT),
            ("active", ACCENT),
        ],
    )

    # Subtle neutral secondary button (Cancel inline confirmation)
    style.configure(
        "Secondary.TButton",
        background=PANEL_ALT,
        foreground=TEXT,
        font=(sans, 11, "bold"),
        padding=(12, 7),
        borderwidth=1,
        bordercolor=INPUT_BORDER,
        focuscolor=ACCENT,
        focusthickness=2,
    )
    style.map(
        "Secondary.TButton",
        background=[
            ("disabled", DIMMED),
            ("pressed", PANEL),
            ("active", "#4B4247"),
        ],
        foreground=[("disabled", DIMMED_TEXT), ("active", TEXT)],
        bordercolor=[
            ("disabled", PANEL_ALT),
            ("focus", ACCENT),
            ("active", ACCENT),
        ],
    )

    # Dark-themed vertical scrollbar for roster and leaderboards
    style.configure(
        "Vertical.TScrollbar",
        background=PANEL_ALT,
        troughcolor=PANEL,
        bordercolor=PANEL,
        darkcolor=PANEL_ALT,
        lightcolor=PANEL_ALT,
        arrowcolor=MUTED,
        gripcount=0,
        relief="flat",
    )
    style.map(
        "Vertical.TScrollbar",
        background=[("pressed", UP_MAROON), ("active", UP_MAROON_HOVER)],
        arrowcolor=[("active", TEXT)],
    )

    for key, value in (
        ("background", PANEL),
        ("foreground", TEXT),
        ("font", bold_font),
        ("borderWidth", 0),
        ("highlightThickness", 0),
        ("selectBackground", UP_MAROON),
        ("selectForeground", ACCENT),
        ("activeStyle", "none"),
    ):
        root.option_add(f"*Listbox.{key}", value)


def build_upv_ribbon(parent: tk.Misc, *, height: int = 6) -> tk.Frame:
    """Create a UPV Maroon + Gold accent stripe with preserved geometry."""
    ribbon = tk.Frame(parent, bg=UP_MAROON, height=height)
    ribbon.pack_propagate(False)
    tk.Frame(ribbon, bg=ACCENT, height=2).pack(side="bottom", fill="x")
    return ribbon


def create_scrolled_listbox(
    parent: tk.Misc,
    *,
    height: int = 8,
) -> tuple[tk.Frame, tk.Listbox]:
    """Return a bordered dark container and an attached vertical-scrolled ``tk.Listbox``."""
    wrapper = tk.Frame(
        parent,
        bg=PANEL,
        highlightthickness=1,
        highlightbackground=PANEL_ALT,
        highlightcolor=ACCENT,
        padx=4,
        pady=4,
    )
    wrapper.columnconfigure(0, weight=1)
    wrapper.rowconfigure(0, weight=1)

    listbox = tk.Listbox(
        wrapper,
        height=height,
        exportselection=False,
        activestyle="none",
        borderwidth=0,
        highlightthickness=0,
        bg=PANEL,
        fg=TEXT,
    )
    scrollbar = ttk.Scrollbar(
        wrapper,
        orient="vertical",
        command=listbox.yview,
        style="Vertical.TScrollbar",
    )
    listbox.configure(yscrollcommand=scrollbar.set)

    listbox.grid(row=0, column=0, sticky="nsew", padx=(4, 0), pady=2)
    scrollbar.grid(row=0, column=1, sticky="ns", padx=(4, 2), pady=2)

    def _on_mousewheel(event: tk.Event[Any]) -> str:
        delta = getattr(event, "delta", 0)
        if delta:
            listbox.yview_scroll(int(-1 * (delta / 120)), "units")
        return "break"

    listbox.bind("<MouseWheel>", _on_mousewheel)
    return wrapper, listbox


class CountdownBar(tk.Canvas):
    """Smooth animated countdown bar with UPV Gold-to-Crimson transition."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, height=12, bg=BG, highlightthickness=0)
        self._fraction = 1.0
        self._display_fraction = 1.0
        self._anim_id: str | None = None
        self._destroyed = False
        self.bind("<Configure>", lambda _event: self._draw())
        self.bind("<Destroy>", self._on_destroy)

    def stop(self) -> None:
        """Cancel any pending animation tick cleanly."""
        if self._anim_id is not None:
            try:
                self.after_cancel(self._anim_id)
            except tk.TclError:
                pass
            self._anim_id = None

    def _on_destroy(self, _event: tk.Event[Any]) -> None:
        self._destroyed = True
        self.stop()

    def set_fraction(self, fraction: float) -> None:
        if self._destroyed:
            return
        target = min(1.0, max(0.0, fraction))
        # Snap immediately when a fresh round resets the bar upward.
        if target > self._display_fraction + 0.2:
            self._display_fraction = target
            self._fraction = target
            self.stop()
            self._draw()
            return
        self._fraction = target
        self._ensure_animating()

    def _ensure_animating(self) -> None:
        if self._anim_id is None and not self._destroyed:
            self._tick()

    def _tick(self) -> None:
        self._anim_id = None
        if self._destroyed or not self.winfo_exists():
            return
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
            self._anim_id = None

    def _draw(self) -> None:
        if self._destroyed or not self.winfo_exists():
            return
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
        spark_x = max(0.0, fill_w - 3.0)
        self.create_rectangle(spark_x, 0, fill_w, h, fill=TEXT, width=0)


class PulseBeacon(tk.Canvas):
    """Breathing status indicator that automatically pauses when unmapped."""

    def __init__(self, parent: tk.Misc, color: str = UP_GREEN_LIGHT) -> None:
        super().__init__(parent, width=18, height=18, bg=BG, highlightthickness=0)
        self._base_color = color
        self._phase = 0.0
        self._running = True
        self._after_id: str | None = None
        self.bind("<Destroy>", self._on_destroy)
        self.bind("<Unmap>", self._on_unmap)
        self.bind("<Map>", self._on_map)
        self._draw_frame(0.5)

    def stop(self) -> None:
        """Stop the breathing timer permanently (called on app shutdown)."""
        self._running = False
        self._cancel_timer()

    def _cancel_timer(self) -> None:
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _on_destroy(self, _event: tk.Event[Any]) -> None:
        self.stop()

    def _on_unmap(self, _event: tk.Event[Any]) -> None:
        self._cancel_timer()

    def _on_map(self, _event: tk.Event[Any]) -> None:
        if self._running and self._after_id is None:
            self._animate()

    def _draw_frame(self, pulse: float) -> None:
        if not self.winfo_exists():
            return
        self.delete("all")
        ring_color = lerp_color(BG, self._base_color, 0.35 + 0.45 * pulse)
        pad = 2.0 + (1.0 - pulse) * 2.5
        self.create_oval(pad, pad, 18 - pad, 18 - pad, fill=ring_color, width=0)
        self.create_oval(5, 5, 13, 13, fill=ACCENT, width=0)

    def _animate(self) -> None:
        self._after_id = None
        if not self._running or not self.winfo_exists():
            return
        if not self.winfo_ismapped():
            return
        self._phase = (self._phase + 0.12) % (2.0 * math.pi)
        pulse = (math.sin(self._phase) + 1.0) / 2.0
        self._draw_frame(pulse)
        try:
            self._after_id = self.after(40, self._animate)
        except tk.TclError:
            self._running = False

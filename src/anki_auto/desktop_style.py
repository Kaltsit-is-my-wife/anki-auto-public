"""Shared presentation styles for the Anki Auto desktop windows."""

from __future__ import annotations

import tkinter as tk
from tkinter import font, ttk

BACKGROUND = "#eef2f8"
PAPER = "#ffffff"
INK = "#192640"
MUTED = "#52637e"
LINE = "#dce4f1"
WASH = "#f5f7fc"
NAVY = "#172540"
ON_NAVY = "#c2d0eb"
ACCENT = "#334ed1"
ACCENT_WASH = "#eaf0ff"
SUCCESS = "#11674b"
SUCCESS_WASH = "#e6f5ed"
CAUTION = "#855018"
CAUTION_WASH = "#fff2df"
DANGER = "#a53747"


def configure(window: tk.Misc) -> str:
    families = set(font.families(window))
    family = next(
        (name for name in ("Microsoft YaHei UI", "Noto Sans CJK SC", "PingFang SC") if name in families),
        font.nametofont("TkDefaultFont", root=window).actual("family"),
    )
    style = ttk.Style(window)
    theme = "anki-auto"
    if theme in style.theme_names():
        style.theme_use(theme)
        return family
    style.theme_create(theme, parent="clam")
    style.theme_use(theme)

    for kind, fill, ink, hover, edge in (
        ("Primary", ACCENT, PAPER, "#293fb2", ACCENT),
        ("Quiet", PAPER, INK, ACCENT_WASH, LINE),
        ("Header", "#253858", PAPER, "#33496b", "#405473"),
    ):
        name = f"Anki.{kind}.TButton"
        style.configure(
            name, background=fill, foreground=ink, bordercolor=edge,
            lightcolor=fill, darkcolor=fill, relief="flat", padding=(13, 8),
            font=(family, 10, "bold" if kind == "Primary" else "normal"),
        )
        style.map(
            name, background=[("disabled", WASH), ("pressed", hover), ("active", hover)],
            foreground=[("disabled", "#6b7890")],
            bordercolor=[("disabled", LINE), ("focus", ACCENT)],
            lightcolor=[("disabled", WASH), ("active", hover)],
            darkcolor=[("disabled", WASH), ("active", hover)],
        )
    style.configure(
        "Anki.TEntry", fieldbackground=PAPER, foreground=INK, bordercolor=LINE,
        lightcolor=LINE, darkcolor=LINE, padding=(9, 8), insertcolor=INK,
    )
    style.map(
        "Anki.TEntry", fieldbackground=[("disabled", WASH)], foreground=[("disabled", MUTED)],
        bordercolor=[("focus", ACCENT)],
    )
    style.configure(
        "Anki.TCheckbutton", background=PAPER, foreground=MUTED, font=(family, 10),
    )
    style.map("Anki.TCheckbutton", background=[("active", PAPER)], foreground=[("disabled", MUTED)])
    style.configure(
        "Anki.Vertical.TScrollbar", background=LINE, troughcolor=WASH, bordercolor=WASH,
        arrowcolor=MUTED, arrowsize=10,
    )
    style.configure(
        "Anki.Horizontal.TProgressbar", background=ACCENT, troughcolor=ACCENT_WASH,
        bordercolor=ACCENT_WASH, lightcolor=ACCENT, darkcolor=ACCENT, thickness=4,
    )
    return family


def panel(parent: tk.Misc) -> tk.Frame:
    return tk.Frame(parent, background=PAPER, highlightthickness=1, highlightbackground=LINE)


def label(
    parent: tk.Frame,
    family: str,
    text: str = "",
    *,
    size: int = 10,
    color: str = INK,
    bold: bool = False,
    **options,
) -> tk.Label:
    return tk.Label(
        parent, text=text, background=parent.cget("background"), foreground=color,
        font=(family, size, "bold" if bold else "normal"), anchor="w", justify="left",
        padx=0, pady=0, **options,
    )


def header(window: tk.Misc, family: str, title: str, subtitle: str) -> tk.Frame:
    bar = tk.Frame(window, background=NAVY)
    bar.pack(fill="x")
    mark = tk.Canvas(bar, width=42, height=42, background=NAVY, highlightthickness=0)
    mark.pack(side="left", padx=(24, 13), pady=21)
    mark.create_rectangle(1, 1, 41, 41, fill=ACCENT, width=0)
    mark.create_line(10, 15, 10, 31, 27, 31, fill="#a7b8ff", width=2)
    mark.create_rectangle(14, 10, 32, 27, outline=PAPER, width=2)
    mark.create_line(18, 16, 28, 16, fill=PAPER, width=2)
    mark.create_line(18, 21, 25, 21, fill=PAPER, width=2)

    identity = tk.Frame(bar, background=NAVY)
    identity.pack(side="left", pady=13)
    label(identity, family, title, size=21, color=PAPER, bold=True).pack(anchor="w")
    label(identity, family, subtitle, color=ON_NAVY).pack(anchor="w", pady=(1, 0))
    return bar

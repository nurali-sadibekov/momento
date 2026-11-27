"""Animated building blocks for the step-by-step flow."""

from __future__ import annotations

import math
import tkinter as tk
from collections.abc import Callable

import customtkinter as ctk

from . import theme
from .motion import Tween, ease_in_out, lerp, lerp_color

_DOT_IDLE, _DOT_ACTIVE = 18, 44


class StepDots(ctk.CTkFrame):
    """Row of pills; the current one stretches and every reached one fills with the accent."""

    def __init__(self, master: tk.Misc, count: int) -> None:
        super().__init__(master, fg_color="transparent")
        self._pills = [
            ctk.CTkFrame(self, width=_DOT_IDLE, height=4, corner_radius=2, fg_color=theme.FIELD) for _ in range(count)
        ]
        self._widths = [float(_DOT_IDLE)] * count
        self._colors = [theme.FIELD] * count
        self._tweens: list[Tween | None] = [None] * count
        for pill in self._pills:
            pill.pack(side="left", padx=3)

    def set_step(self, index: int) -> None:
        for i, pill in enumerate(self._pills):
            width_to = _DOT_ACTIVE if i == index else _DOT_IDLE
            color_to = theme.ACCENT if i <= index else theme.FIELD
            width_from, color_from = self._widths[i], self._colors[i]
            if (width_from, color_from) == (width_to, color_to):
                continue
            if self._tweens[i]:
                self._tweens[i].cancel()  # type: ignore[union-attr]

            def update(
                t: float,
                i: int = i,
                pill: ctk.CTkFrame = pill,
                wf: float = width_from,
                cf: str = color_from,
                wt: int = width_to,
                ct: str = color_to,
            ) -> None:
                self._widths[i] = lerp(wf, wt, t)
                self._colors[i] = lerp_color(cf, ct, t)
                pill.configure(width=round(self._widths[i]), fg_color=self._colors[i])

            self._tweens[i] = Tween(self, 320, update)


class Badge(tk.Canvas):
    """64px canvas icon: idle ring, spinner, or an animated check mark."""

    def __init__(self, master: tk.Misc, background: str) -> None:
        scale = _scale(master)
        self._s = scale
        size = round(64 * scale)
        super().__init__(master, width=size, height=size, bg=background, highlightthickness=0, bd=0)
        self._tween: Tween | None = None
        self._spin_id: str | None = None
        self._angle = 0.0
        self.show_idle()

    def _p(self, value: float) -> float:
        return value * self._s

    def _reset(self) -> None:
        if self._tween:
            self._tween.cancel()
            self._tween = None
        if self._spin_id:
            self.after_cancel(self._spin_id)
            self._spin_id = None
        self.delete("all")

    def _ring(self, color: str) -> None:
        self.create_oval(self._p(6), self._p(6), self._p(58), self._p(58), outline=color, width=self._p(2))

    def show_idle(self, hot: bool = False) -> None:
        self._reset()
        self._ring(theme.ACCENT if hot else theme.HOVER)
        for a, b in (((32, 22), (32, 42)), ((22, 32), (42, 32))):
            self.create_line(
                self._p(a[0]),
                self._p(a[1]),
                self._p(b[0]),
                self._p(b[1]),
                fill=theme.MUTED,
                width=self._p(2),
                capstyle="round",
            )

    def show_spinner(self) -> None:
        self._reset()
        self._ring(theme.FIELD)
        arc = self.create_arc(
            self._p(6),
            self._p(6),
            self._p(58),
            self._p(58),
            start=90,
            extent=110,
            style="arc",
            outline=theme.ACCENT,
            width=self._p(3),
        )

        def spin() -> None:
            self._angle = (self._angle - 9) % 360
            self.itemconfigure(arc, start=self._angle)
            self._spin_id = self.after(16, spin)

        spin()

    def show_check(self) -> None:
        self._reset()
        points: list[tuple[float, float]] = [(20.0, 33.0), (28.0, 41.0), (44.0, 24.0)]

        def update(t: float) -> None:
            self.delete("all")
            grow = min(1.0, t / 0.55)
            radius = 26 * (1 - (1 - grow) ** 3) * (1 + 0.08 * math.sin(grow * math.pi))
            self.create_oval(
                self._p(32 - radius),
                self._p(32 - radius),
                self._p(32 + radius),
                self._p(32 + radius),
                fill=theme.ACCENT,
                outline="",
            )
            draw = max(0.0, (t - 0.45) / 0.55)
            if draw <= 0:
                return
            first = math.dist(points[0], points[1])
            total = first + math.dist(points[1], points[2])
            reach = draw * total
            path = [points[0]]
            if reach <= first:
                f = reach / first
                path.append((lerp(points[0][0], points[1][0], f), lerp(points[0][1], points[1][1], f)))
            else:
                f = (reach - first) / (total - first)
                path += [points[1], (lerp(points[1][0], points[2][0], f), lerp(points[1][1], points[2][1], f))]
            flat = [c * self._s for point in path for c in point]
            self.create_line(*flat, fill="#ffffff", width=self._p(3), capstyle="round", joinstyle="round")

        self._tween = Tween(self, 520, update, ease=ease_in_out)


def _scale(widget: tk.Misc) -> float:
    try:
        return float(ctk.ScalingTracker.get_window_scaling(widget.winfo_toplevel()))
    except Exception:  # noqa: BLE001 - cosmetic only
        return 1.0


class PickPanel(ctk.CTkFrame):
    """A large click target that shows idle, busy and done states."""

    def __init__(self, master: tk.Misc, fonts: theme.Fonts, title: str, hint: str, command: Callable[[], None]) -> None:
        super().__init__(master, fg_color=theme.CARD, corner_radius=20)
        self._command = command
        self._enabled = True
        self._count_tween: Tween | None = None
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.place(relx=0.5, rely=0.5, anchor="center")
        self.badge = Badge(inner, theme.CARD)
        self.badge.pack()
        self.title = ctk.CTkLabel(inner, text=title, font=fonts.strong, text_color=theme.TEXT)
        self.title.pack(pady=(14, 2))
        self.detail = ctk.CTkLabel(inner, text=hint, font=fonts.small, text_color=theme.MUTED)
        self.detail.pack()
        for widget in (self, inner, self.badge, self.title, self.detail):
            widget.bind("<Button-1>", self._clicked)
            widget.bind("<Enter>", self._enter)
            widget.bind("<Leave>", self._leave)
        self._state = "idle"

    def _clicked(self, _event: object) -> None:
        if self._enabled:
            self._command()

    def _enter(self, _event: object) -> None:
        if self._enabled and self._state == "idle":
            self.badge.show_idle(hot=True)

    def _leave(self, _event: object) -> None:
        if self._enabled and self._state == "idle":
            self.badge.show_idle()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled

    def set_idle(self, title: str, hint: str) -> None:
        self._state = "idle"
        self._stop_count()
        self.badge.show_idle()
        self.title.configure(text=title)
        self.detail.configure(text=hint, text_color=theme.MUTED)

    def set_busy(self, title: str, hint: str = "") -> None:
        self._state = "busy"
        self._stop_count()
        self.badge.show_spinner()
        self.title.configure(text=title)
        self.detail.configure(text=hint, text_color=theme.MUTED)

    def set_done(self, title: str, detail: str, count: int | None = None, unit: str = "") -> None:
        self._state = "done"
        self._stop_count()
        self.badge.show_check()
        self.title.configure(text=title)
        self.detail.configure(text=detail, text_color=theme.MUTED)
        if count is not None:
            self._count_tween = Tween(
                self, 700, lambda t: self.detail.configure(text=f"{round(count * t)} {unit}"), ease=ease_in_out
            )

    def set_error(self, title: str, hint: str) -> None:
        self._state = "error"
        self._stop_count()
        self.badge.show_idle()
        self.title.configure(text=title)
        self.detail.configure(text=hint, text_color=theme.DANGER)

    def _stop_count(self) -> None:
        if self._count_tween:
            self._count_tween.cancel()
            self._count_tween = None

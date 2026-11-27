"""Tiny animation toolkit built on Tk's ``after`` loop."""

from __future__ import annotations

import contextlib
import time
import tkinter as tk
from collections.abc import Callable

FRAME_MS = 16


def ease_out_cubic(t: float) -> float:
    return 1 - (1 - t) ** 3


def ease_in_out(t: float) -> float:
    return 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_color(a: str, b: str, t: float) -> str:
    """Blend two ``#rrggbb`` colours."""
    ca = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(lerp(x, y, t)):02x}" for x, y in zip(ca, cb, strict=True))


class Tween:
    """Run ``update(progress)`` from 0 to 1 over ``duration_ms`` using an easing curve."""

    def __init__(
        self,
        widget: tk.Misc,
        duration_ms: int,
        update: Callable[[float], None],
        done: Callable[[], None] | None = None,
        ease: Callable[[float], float] = ease_out_cubic,
    ) -> None:
        self._widget = widget
        self._duration = max(1, duration_ms)
        self._update = update
        self._done = done
        self._ease = ease
        self._start = time.monotonic()
        self._after_id: str | None = None
        self._finished = False
        self._tick()

    def cancel(self) -> None:
        self._finished = True
        if self._after_id is not None:
            with contextlib.suppress(tk.TclError):
                self._widget.after_cancel(self._after_id)
            self._after_id = None

    def _tick(self) -> None:
        if self._finished:
            return
        progress = min(1.0, (time.monotonic() - self._start) * 1000 / self._duration)
        try:
            self._update(self._ease(progress))
            if progress < 1.0:
                self._after_id = self._widget.after(FRAME_MS, self._tick)
                return
        except tk.TclError:  # widget destroyed mid-animation
            self._finished = True
            return
        self._finished = True
        if self._done:
            self._done()

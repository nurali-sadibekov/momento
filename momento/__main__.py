"""Launch Momento."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from .app import MomentoApp


def main() -> None:
    """Create and run the desktop application."""
    root = tk.Tk()
    try:
        MomentoApp(root)
    except Exception as exc:
        root.destroy()
        messagebox.showerror("Momento could not start", str(exc))
        raise
    root.mainloop()


if __name__ == "__main__":
    main()


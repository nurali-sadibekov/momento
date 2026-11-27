"""Step-by-step CustomTkinter interface and background-render coordination."""

from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import theme
from .config import APP_NAME, DEFAULT_DIMENSIONS, MAX_FPS, MIN_FPS
from .domain import RenderRequest, ValidationError, orientation_for_resolution
from .media import MediaToolError, discover_tools
from .motion import Tween, ease_in_out
from .renderer import RenderError, VideoRenderer
from .thumbnails import discover_images
from .widgets import Badge, PickPanel, StepDots

log = logging.getLogger(__name__)

_POLL_MS = 60
_RATIOS = {"16:9": 16 / 9, "4:3": 4 / 3}
_AUDIO_TYPES = "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma *.aiff *.aif"
_PHOTOS, _MUSIC, _FORMAT, _SAVE, _RENDER = range(5)
_ADVANCE_DELAY_MS = 1100


class MomentoApp(ctk.CTk):
    """Asks for photos, music, format and destination one step at a time."""

    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=theme.BG)
        self.title(APP_NAME)
        self.geometry("640x480")
        self.minsize(640, 480)
        self.fonts = theme.Fonts(self)

        self.images: tuple[Path, ...] = ()
        self.audio_path: Path | None = None
        self.output_path: Path | None = None
        self._auto_output = True
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.worker: threading.Thread | None = None
        self.renderer: VideoRenderer | None = None
        self._operation: str | None = None
        self._closing = False
        self._updating_size = False
        self._step = _PHOTOS
        self._transition: Tween | None = None
        self._advance_job: str | None = None
        self._shown = 0.0
        self._target = 0.0
        self._finished = False
        self._smooth_job: str | None = None

        self.width_var = tk.StringVar(value=str(DEFAULT_DIMENSIONS["16:9"][0]))
        self.height_var = tk.StringVar(value=str(DEFAULT_DIMENSIONS["16:9"][1]))
        self.fps_var = tk.StringVar(value="60")
        self._settings_ok = True
        for var in (self.width_var, self.height_var, self.fps_var):
            var.trace_add("write", self._on_settings_changed)

        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(_POLL_MS, self._drain_events)

    # ------------------------------------------------------------------ layout

    def _build(self) -> None:
        f = self.fonts
        shell = ctk.CTkFrame(self, fg_color="transparent")
        shell.pack(fill="both", expand=True, padx=28, pady=(24, 24))

        header = ctk.CTkFrame(shell, fg_color="transparent")
        header.pack(fill="x")
        ctk.CTkLabel(header, text=APP_NAME, font=f.strong, text_color=theme.TEXT).pack(side="left")
        self.dots = StepDots(header, 4)
        self.dots.pack(side="right")

        self.footer = ctk.CTkFrame(shell, fg_color="transparent")
        self.footer.pack(side="bottom", fill="x")
        self.back_button = ctk.CTkButton(
            self.footer, text="Back", font=f.body, width=84, height=48, corner_radius=12,
            fg_color="transparent", hover_color=theme.CARD, text_color=theme.MUTED, command=self._back,
        )  # fmt: skip
        self.next_button = ctk.CTkButton(
            self.footer, text="Continue", font=f.strong, height=48, corner_radius=12,
            fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER, text_color="#ffffff",
            text_color_disabled="#5b6070", command=self._next,
        )  # fmt: skip
        self.next_button.pack(side="right", fill="x", expand=True)

        self.stage = ctk.CTkFrame(shell, fg_color="transparent")
        self.stage.pack(fill="both", expand=True, pady=(28, 20))
        self.pages = [
            self._build_photos(),
            self._build_music(),
            self._build_format(),
            self._build_save(),
            self._build_render(),
        ]
        self.pages[_PHOTOS].place(relx=0, rely=0, relwidth=1, relheight=1)
        self.dots.set_step(_PHOTOS)
        self._sync_footer()

    def _heading(self, page: ctk.CTkFrame, title: str, hint: str) -> None:
        ctk.CTkLabel(page, text=title, font=self.fonts.title, text_color=theme.TEXT, anchor="w").pack(fill="x")
        ctk.CTkLabel(page, text=hint, font=self.fonts.small, text_color=theme.MUTED, anchor="w").pack(
            fill="x", pady=(2, 20)
        )

    def _page(self) -> ctk.CTkFrame:
        return ctk.CTkFrame(self.stage, fg_color="transparent")

    def _build_photos(self) -> ctk.CTkFrame:
        page = self._page()
        self._heading(page, "Your photos", "Pick a folder of images.")
        self.photos_panel = PickPanel(page, self.fonts, "Choose folder", "Click to browse", self._choose_folder)
        self.photos_panel.pack(fill="both", expand=True)
        return page

    def _build_music(self) -> ctk.CTkFrame:
        page = self._page()
        self._heading(page, "Your music", "Pick a song to cut to.")
        self.music_panel = PickPanel(page, self.fonts, "Choose track", "Click to browse", self._choose_audio)
        self.music_panel.pack(fill="both", expand=True)
        return page

    def _build_format(self) -> ctk.CTkFrame:
        f = self.fonts
        page = self._page()
        self._heading(page, "Format", "Shape and frame rate.")
        card = ctk.CTkFrame(page, fg_color=theme.CARD, corner_radius=20)
        card.pack(fill="x")
        self.ratio = ctk.CTkSegmentedButton(
            card, values=list(_RATIOS), command=self._on_ratio, font=f.body, height=40, corner_radius=12,
            fg_color=theme.FIELD, unselected_color=theme.FIELD, unselected_hover_color=theme.HOVER,
            selected_color=theme.ACCENT, selected_hover_color=theme.ACCENT_HOVER, text_color=theme.TEXT,
        )  # fmt: skip
        self.ratio.set("16:9")
        self.ratio.pack(fill="x", padx=20, pady=(20, 16))
        fields = ctk.CTkFrame(card, fg_color="transparent")
        fields.pack(fill="x", padx=20, pady=(0, 20))
        self.width_entry = self._field(fields, self.width_var, 0, "Width")
        self.height_entry = self._field(fields, self.height_var, 1, "Height")
        self.fps_entry = self._field(fields, self.fps_var, 2, "FPS")
        return page

    def _field(self, parent: ctk.CTkFrame, variable: tk.StringVar, column: int, label: str) -> ctk.CTkEntry:
        cell = ctk.CTkFrame(parent, fg_color="transparent")
        cell.grid(row=0, column=column, sticky="ew", padx=(0, 10) if column < 2 else 0)
        parent.columnconfigure(column, weight=1, uniform="field")
        ctk.CTkLabel(cell, text=label, font=self.fonts.small, text_color=theme.MUTED, anchor="w").pack(fill="x")
        entry = ctk.CTkEntry(
            cell, textvariable=variable, font=self.fonts.body, height=40, corner_radius=10, fg_color=theme.FIELD,
            border_width=1, border_color=theme.FIELD, text_color=theme.TEXT, justify="center",
        )  # fmt: skip
        entry.pack(fill="x", pady=(4, 0))
        return entry

    def _build_save(self) -> ctk.CTkFrame:
        page = self._page()
        self._heading(page, "Save video", "Where should it go?")
        self.save_panel = PickPanel(page, self.fonts, "", "", self._choose_output)
        self.save_panel.pack(fill="both", expand=True)
        return page

    def _build_render(self) -> ctk.CTkFrame:
        f = self.fonts
        page = self._page()
        centre = ctk.CTkFrame(page, fg_color="transparent")
        centre.place(relx=0.5, rely=0.42, anchor="center", relwidth=1)
        self.render_badge = Badge(centre, theme.BG)
        self.render_badge.pack()
        self.percent = ctk.CTkLabel(centre, text="0%", font=f.title, text_color=theme.TEXT)
        self.percent.pack(pady=(16, 0))
        self.status = ctk.CTkLabel(centre, text="", font=f.small, text_color=theme.MUTED)
        self.status.pack(pady=(0, 20))
        self.progress = ctk.CTkProgressBar(
            centre, height=6, corner_radius=3, fg_color=theme.FIELD, progress_color=theme.ACCENT
        )
        self.progress.set(0)
        self.progress.pack(fill="x", padx=8)

        self.render_actions = ctk.CTkFrame(page, fg_color="transparent")
        self.render_actions.pack(side="bottom", fill="x")
        self.cancel_button = self._action_button("Cancel", self._cancel_render, primary=False)
        self.reveal_button = self._action_button("Show in folder", self._reveal_output, primary=True)
        self.again_button = self._action_button("New video", self._reset, primary=False)
        return page

    def _action_button(self, text: str, command: object, *, primary: bool) -> ctk.CTkButton:
        return ctk.CTkButton(
            self.render_actions, text=text, font=self.fonts.strong if primary else self.fonts.body, height=48,
            corner_radius=12, fg_color=theme.ACCENT if primary else theme.CARD,
            hover_color=theme.ACCENT_HOVER if primary else theme.HOVER,
            text_color="#ffffff" if primary else theme.TEXT, command=command,
        )  # fmt: skip

    def _show_actions(self, *buttons: ctk.CTkButton) -> None:
        for button in (self.cancel_button, self.reveal_button, self.again_button):
            button.pack_forget()
        for button in buttons:
            button.pack(fill="x", pady=(0, 8))

    # -------------------------------------------------------------- navigation

    def _can_advance(self) -> bool:
        return (
            bool(self.images),
            bool(self.audio_path),
            self._settings_ok,
            self.output_path is not None,
        )[self._step]

    def _sync_footer(self) -> None:
        if self._step == _RENDER:
            self.footer.pack_forget()
            return
        if not self.footer.winfo_ismapped():
            self.footer.pack(side="bottom", fill="x", before=self.stage)
        if self._step > _PHOTOS:
            self.back_button.pack(side="left", padx=(0, 10), before=self.next_button)
        else:
            self.back_button.pack_forget()
        enabled = self._can_advance() and not self._operation
        self.next_button.configure(
            text="Create" if self._step == _SAVE else "Continue",
            state="normal" if enabled else "disabled",
            fg_color=theme.ACCENT if enabled else theme.CARD,
            text_color=theme.TEXT if enabled else theme.MUTED,
        )

    def _next(self) -> None:
        if not self._can_advance() or self._operation:
            return
        if self._step == _SAVE:
            self._start_render()
        else:
            self._go(self._step + 1)

    def _back(self) -> None:
        if self._step > _PHOTOS and not self._operation:
            self._go(self._step - 1)

    def _go(self, target: int) -> None:
        """Slide from the current page to ``target``."""
        self._cancel_advance()
        if self._transition:
            self._transition.cancel()
            self._settle()
        old, new = self._step, target
        if old == new:
            return
        direction = 1 if new > old else -1
        self._step = new
        old_page, new_page = self.pages[old], self.pages[new]
        new_page.place(relx=direction, rely=0, relwidth=1, relheight=1)
        new_page.lift()

        def update(t: float) -> None:
            new_page.place_configure(relx=direction * (1 - t))
            old_page.place_configure(relx=-direction * t)

        self._transition = Tween(self, 340, update, done=self._settle, ease=ease_in_out)
        if new < _RENDER:
            self.dots.set_step(new)
        self._sync_footer()
        if new == _SAVE:
            self._refresh_save()

    def _settle(self) -> None:
        current = self.pages[self._step]
        for page in self.pages:
            if page is not current:
                page.place_forget()
        current.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._transition = None

    def _schedule_advance(self, step: int) -> None:
        self._cancel_advance()

        def advance() -> None:
            self._advance_job = None
            if self._step == step and not self._operation and self._can_advance():
                self._go(step + 1)

        self._advance_job = self.after(_ADVANCE_DELAY_MS, advance)

    def _cancel_advance(self) -> None:
        if self._advance_job:
            self.after_cancel(self._advance_job)
            self._advance_job = None

    # ---------------------------------------------------------------- choosing

    def _choose_folder(self) -> None:
        self._cancel_advance()
        selected = filedialog.askdirectory(parent=self, title="Choose a folder of photos")
        if not selected:
            return
        self.photos_panel.set_busy("Checking photos")
        self._set_busy("scan")
        self.worker = threading.Thread(target=self._scan_worker, args=(Path(selected),), daemon=True)
        self.worker.start()

    def _scan_worker(self, folder: Path) -> None:
        try:
            self.events.put(("scan", (folder, tuple(discover_images(folder)), None)))
        except Exception as exc:  # noqa: BLE001 - reported to the user
            log.exception("Folder scan failed")
            self.events.put(("scan", (folder, (), str(exc))))

    def _on_scan(self, payload: tuple[Path, tuple[Path, ...], str | None]) -> None:
        folder, images, error = payload
        self._set_busy(None)
        if error:
            self.images = ()
            self.photos_panel.set_error("Could not read that folder", "Click to try another")
        elif not images:
            self.images = ()
            self.photos_panel.set_error("No photos found", "Click to try another folder")
        else:
            self.images = images
            self.photos_panel.set_done(folder.name or str(folder), "", count=len(images), unit="photos")
            self._schedule_advance(_PHOTOS)
        self._sync_footer()

    def _choose_audio(self) -> None:
        self._cancel_advance()
        selected = filedialog.askopenfilename(
            parent=self, title="Choose a music track", filetypes=[("Audio", _AUDIO_TYPES), ("All files", "*.*")]
        )
        if not selected:
            return
        self.audio_path = Path(selected)
        if self._auto_output:
            self.output_path = self.audio_path.with_name(f"{self.audio_path.stem}-video.mp4")
        self.music_panel.set_busy("Loading")
        self.after(450, self._audio_ready)

    def _audio_ready(self) -> None:
        if self.audio_path is None:
            return
        self.music_panel.set_done(self.audio_path.name, "Ready")
        self._sync_footer()
        self._schedule_advance(_MUSIC)

    def _choose_output(self) -> None:
        selected = filedialog.asksaveasfilename(
            parent=self,
            title="Save video",
            defaultextension=".mp4",
            filetypes=[("MP4 video", "*.mp4")],
            initialfile=self.output_path.name if self.output_path else "momento.mp4",
            initialdir=str(self.output_path.parent) if self.output_path else None,
        )
        if selected:
            self.output_path = Path(selected)
            self._auto_output = False
            self._refresh_save()

    def _refresh_save(self) -> None:
        if self.output_path:
            self.save_panel.set_done(self.output_path.name, "Click to change")
        self._sync_footer()

    # ---------------------------------------------------------------- settings

    def _on_ratio(self, value: str) -> None:
        try:
            height = int(self.height_var.get())
        except ValueError:
            height = DEFAULT_DIMENSIONS[value][1]
        self._updating_size = True
        self.width_var.set(str(round(height * _RATIOS[value] / 2) * 2))
        self.height_var.set(str(height))
        self._updating_size = False
        self._on_settings_changed()

    def _on_settings_changed(self, *_args: object) -> None:
        if self._updating_size:
            return
        valid_size = False
        try:
            orientation = orientation_for_resolution(int(self.width_var.get()), int(self.height_var.get()))
            valid_size = orientation is not None
            if orientation:
                self.ratio.set(orientation)
        except ValueError:
            pass
        fps = self.fps_var.get().strip()
        valid_fps = fps.isdecimal() and MIN_FPS <= int(fps) <= MAX_FPS
        for entry, ok in ((self.width_entry, valid_size), (self.height_entry, valid_size), (self.fps_entry, valid_fps)):
            entry.configure(border_color=theme.FIELD if ok else theme.DANGER)
        self._settings_ok = valid_size and valid_fps
        self._sync_footer()

    # ------------------------------------------------------------------ render

    def _make_request(self) -> RenderRequest:
        if self.audio_path is None or self.output_path is None:
            raise ValidationError("Choose a music track and a destination.")
        try:
            width, height = int(self.width_var.get()), int(self.height_var.get())
            fps = int(self.fps_var.get())
        except ValueError as exc:
            raise ValidationError("Width, height and FPS must be whole numbers.") from exc
        return RenderRequest(self.images, self.audio_path, self.output_path, width, height, fps)

    def _start_render(self) -> None:
        try:
            request = self._make_request()
            request.validate()
            tools = discover_tools()
        except (ValidationError, MediaToolError, OSError) as exc:
            messagebox.showerror("Cannot create video", str(exc), parent=self)
            return
        if request.output.exists() and not messagebox.askyesno(
            "Replace video?", f"Replace {request.output.name}?", parent=self
        ):
            return
        self.renderer = VideoRenderer(tools)
        self._shown = self._target = 0.0
        self._finished = False
        self.progress.set(0)
        self.percent.configure(text="0%")
        self.status.configure(text="Finding the beat…", text_color=theme.MUTED)
        self.render_badge.show_spinner()
        self._show_actions(self.cancel_button)
        self._set_busy("render")
        self._go(_RENDER)
        self._smooth()
        self.worker = threading.Thread(target=self._render_worker, args=(request,), daemon=True)
        self.worker.start()

    def _render_worker(self, request: RenderRequest) -> None:
        assert self.renderer is not None
        try:
            output = self.renderer.render(request, lambda v, label: self.events.put(("progress", (v, label))))
            self.events.put(("done", output))
        except (RenderError, ValidationError, MediaToolError) as exc:
            self.events.put(("failed", str(exc)))
        except Exception as exc:  # noqa: BLE001 - never leave the UI stuck busy
            log.exception("Render failed unexpectedly")
            self.events.put(("failed", f"Unexpected error ({type(exc).__name__}): {exc}"))

    def _cancel_render(self) -> None:
        self.status.configure(text="Cancelling…")
        if self.renderer:
            self.renderer.cancel()

    def _smooth(self) -> None:
        """Ease the shown percentage toward the real one so the bar glides."""
        self._smooth_job = None
        self._shown += (self._target - self._shown) * 0.12
        if self._target - self._shown < 0.15:
            self._shown = self._target
        self.progress.set(self._shown / 100)
        self.percent.configure(text=f"{round(self._shown)}%")
        if self._finished and self._shown >= 100:
            self._celebrate()
        elif self._operation == "render" or self._finished:
            self._smooth_job = self.after(16, self._smooth)

    def _celebrate(self) -> None:
        self.render_badge.show_check()
        self.percent.configure(text="Done")
        self.status.configure(text=self.output_path.name if self.output_path else "")
        self._show_actions(self.reveal_button, self.again_button)

    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                getattr(self, f"_on_{kind}")(payload)
        except queue.Empty:
            pass
        if not self._closing:
            self.after(_POLL_MS, self._drain_events)

    def _on_progress(self, payload: tuple[float, str]) -> None:
        value, label = payload
        self._target = max(self._target, min(value, 99.0))
        self.status.configure(text=label)

    def _on_done(self, _output: Path) -> None:
        self._operation = None
        self._finished = True
        self._target = 100.0
        self.status.configure(text="Finishing…")
        if self._smooth_job is None:
            self._smooth()

    def _on_failed(self, message: str) -> None:
        self._set_busy(None)
        self._finished = False
        cancelled = "cancel" in message.casefold()
        self._go(_SAVE)
        if not cancelled:
            messagebox.showerror("Could not create video", message, parent=self)

    def _reveal_output(self) -> None:
        if not self.output_path or not self.output_path.exists():
            return
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(self.output_path)])  # noqa: S603, S607
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(self.output_path)])  # noqa: S603, S607
        else:
            subprocess.Popen(["xdg-open", str(self.output_path.parent)])  # noqa: S603, S607

    def _reset(self) -> None:
        """Start over with a fresh project."""
        self.images = ()
        self.audio_path = None
        self.output_path = None
        self._auto_output = True
        self.photos_panel.set_idle("Choose folder", "Click to browse")
        self.music_panel.set_idle("Choose track", "Click to browse")
        self._go(_PHOTOS)

    # ------------------------------------------------------------------- state

    def _set_busy(self, operation: str | None) -> None:
        self._operation = operation
        self.photos_panel.set_enabled(operation != "scan")
        self._sync_footer()

    def _on_close(self) -> None:
        if self._operation == "render" and self.worker and self.worker.is_alive():
            if not messagebox.askyesno("Stop rendering?", "Stop and close Momento?", parent=self):
                return
            self._closing = True
            if self.renderer:
                self.renderer.cancel()
            self.after(100, self._finish_close)
            return
        self._closing = True
        self.destroy()

    def _finish_close(self) -> None:
        if self.worker and self.worker.is_alive():
            self.after(100, self._finish_close)
        else:
            self.destroy()


def run() -> None:
    """Create and run the application."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    os.environ.setdefault("TK_SILENCE_DEPRECATION", "1")
    MomentoApp().mainloop()

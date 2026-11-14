"""Minimal Tkinter interface and background-render coordination."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .config import APP_NAME, DEFAULT_DIMENSIONS
from .domain import RenderRequest, ValidationError, orientation_for_resolution
from .media import MediaToolError, discover_tools
from .renderer import RenderError, VideoRenderer
from .thumbnails import discover_images

_POLL_MS = 100
_BG = "#f4f6f8"
_PANEL = "#ffffff"
_INK = "#17212b"
_MUTED = "#718096"
_ACCENT = "#2878f0"


class MomentoApp:
    """Single-window app with a small input form and responsive rendering."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_NAME)
        # The packed form is taller than 580 px on some Tk themes and DPI
        # settings. Start with enough room for the footer and prevent resizing
        # below the height needed to keep Create visible.
        self.root.geometry("620x660")
        self.root.minsize(540, 620)
        self.root.configure(bg=_BG)

        self.images: tuple[Path, ...] = ()
        self.event_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.worker: threading.Thread | None = None
        self.renderer: VideoRenderer | None = None
        self._closing = False
        self._operation: str | None = None

        self.folder_var = tk.StringVar()
        self.audio_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.photo_summary_var = tk.StringVar(value="No photos selected")
        self.width_var = tk.StringVar(value=str(DEFAULT_DIMENSIONS["16:9"][0]))
        self.height_var = tk.StringVar(value=str(DEFAULT_DIMENSIONS["16:9"][1]))
        self.fps_var = tk.StringVar(value="60")
        self.orientation_var = tk.StringVar(value="16:9")
        self.export_details_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Choose photos and music to begin.")
        self.progress_var = tk.DoubleVar(value=0.0)
        self.width_var.trace_add("write", self._resolution_changed)
        self.height_var.trace_add("write", self._resolution_changed)
        self.fps_var.trace_add("write", self._resolution_changed)

        self._configure_styles()
        self._build_ui()
        self._update_export_details()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(_POLL_MS, self._drain_events)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Root.TFrame", background=_BG)
        style.configure("Panel.TFrame", background=_PANEL)
        style.configure("Title.TLabel", background=_BG, foreground=_INK, font=("Segoe UI", 25, "bold"))
        style.configure("Hint.TLabel", background=_BG, foreground=_MUTED, font=("Segoe UI", 10))
        style.configure("PanelTitle.TLabel", background=_PANEL, foreground=_INK, font=("Segoe UI", 11, "bold"))
        style.configure("PanelHint.TLabel", background=_PANEL, foreground=_MUTED, font=("Segoe UI", 9))
        style.configure("TLabel", foreground=_INK, font=("Segoe UI", 9))
        style.configure("TButton", padding=(10, 7), font=("Segoe UI", 9))
        style.configure("Create.TButton", background=_ACCENT, foreground="#ffffff", padding=(17, 9), font=("Segoe UI", 10, "bold"))
        style.map("Create.TButton", background=[("active", "#1668df"), ("disabled", "#a9b7c8")])
        style.configure("TEntry", fieldbackground="#ffffff", foreground=_INK, padding=7)
        style.configure("TCombobox", fieldbackground="#ffffff", foreground=_INK, padding=6)
        style.configure("TSpinbox", fieldbackground="#ffffff", foreground=_INK, padding=6)
        style.configure("Horizontal.TProgressbar", background=_ACCENT, troughcolor="#e5eaf0", bordercolor="#e5eaf0")

    def _build_ui(self) -> None:
        shell = ttk.Frame(self.root, style="Root.TFrame", padding=(26, 22, 26, 22))
        shell.pack(fill="both", expand=True)

        ttk.Label(shell, text="Momento", style="Title.TLabel").pack(anchor="w")
        ttk.Label(shell, text="Photos + music, made into a video.", style="Hint.TLabel").pack(anchor="w", pady=(2, 18))

        panel = ttk.Frame(shell, style="Panel.TFrame", padding=17)
        panel.pack(fill="x")
        self._build_file_picker(panel, 0, "Photos", self.photo_summary_var, self._choose_folder, "Choose folder")
        self._build_file_picker(panel, 1, "Music", self.audio_var, self._choose_audio, "Choose audio")

        settings = ttk.Frame(panel, style="Panel.TFrame")
        settings.pack(fill="x", pady=(14, 0))
        ttk.Label(settings, text="Video shape", style="PanelTitle.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Label(settings, text="Orientation", style="PanelHint.TLabel").grid(row=1, column=0, sticky="w")
        ttk.Label(settings, textvariable=self.orientation_var, style="PanelTitle.TLabel").grid(
            row=1, column=1, sticky="w", padx=(7, 14)
        )
        ttk.Label(settings, text="Resolution", style="PanelHint.TLabel").grid(row=1, column=2, sticky="w")
        resolution = ttk.Frame(settings, style="Panel.TFrame")
        resolution.grid(row=1, column=3, sticky="ew", padx=(7, 0))
        self.width_entry = ttk.Entry(resolution, textvariable=self.width_var, width=7, justify="center")
        self.width_entry.pack(side="left")
        ttk.Label(resolution, text=" x ", style="PanelHint.TLabel").pack(side="left")
        self.height_entry = ttk.Entry(resolution, textvariable=self.height_var, width=7, justify="center")
        self.height_entry.pack(side="left")
        ttk.Label(settings, text="FPS", style="PanelHint.TLabel").grid(row=2, column=2, sticky="w", pady=(10, 0))
        self.fps_entry = ttk.Spinbox(
            settings, from_=1, to=120, increment=1, textvariable=self.fps_var, width=5, justify="center"
        )
        self.fps_entry.grid(row=2, column=3, sticky="w", padx=(7, 0), pady=(10, 0))
        settings.columnconfigure(1, weight=1)
        settings.columnconfigure(3, weight=1)

        ttk.Label(settings, text="Music sync", style="PanelHint.TLabel").grid(row=3, column=0, sticky="w", pady=(10, 0))
        ttk.Label(settings, text="Beat-aware cuts", style="PanelHint.TLabel").grid(row=3, column=1, sticky="w", padx=(7, 0), pady=(10, 0))

        output = ttk.Frame(shell, style="Root.TFrame")
        output.pack(fill="x", pady=(13, 0))
        output.columnconfigure(0, weight=1)
        ttk.Label(output, text="Save as", style="Hint.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 5))
        self.output_browse_button = ttk.Button(output, text="Browse", command=self._choose_output)
        self.output_browse_button.grid(row=0, column=1, sticky="e", pady=(0, 5))
        self.output_entry = ttk.Entry(output, textvariable=self.output_var)
        self.output_entry.grid(row=1, column=0, columnspan=2, sticky="ew")

        self.export_details_label = ttk.Label(
            output,
            textvariable=self.export_details_var,
            style="PanelHint.TLabel",
            wraplength=560,
            justify="left",
        )
        self.export_details_label.grid(row=2, column=0, columnspan=2, sticky="w", pady=(9, 0))

        footer = ttk.Frame(shell, style="Root.TFrame")
        footer.pack(fill="x", side="bottom", pady=(16, 0))
        status_row = ttk.Frame(footer, style="Root.TFrame")
        status_row.pack(fill="x", pady=(0, 7))
        ttk.Label(status_row, textvariable=self.status_var, style="Hint.TLabel").pack(side="left", fill="x", expand=True)
        self.percent_label = ttk.Label(status_row, text="0%", style="Hint.TLabel")
        self.percent_label.pack(side="right")
        self.progress = ttk.Progressbar(footer, variable=self.progress_var, maximum=100, mode="determinate")
        self.progress.pack(fill="x", pady=(0, 12))
        self.create_button = ttk.Button(footer, text="Create", style="Create.TButton", command=self._start_render)
        self.create_button.pack(fill="x")

    def _build_file_picker(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        variable: tk.StringVar,
        command: object,
        button_text: str,
    ) -> None:
        if row:
            ttk.Separator(parent).pack(fill="x", pady=12)
        line = ttk.Frame(parent, style="Panel.TFrame")
        line.pack(fill="x")
        details = ttk.Frame(line, style="Panel.TFrame")
        details.pack(side="left", fill="x", expand=True)
        ttk.Label(details, text=label, style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(details, textvariable=variable, style="PanelHint.TLabel").pack(anchor="w", pady=(3, 0))
        button = ttk.Button(line, text=button_text, command=command)  # type: ignore[arg-type]
        button.pack(side="right", padx=(12, 0))
        if label == "Photos":
            self.folder_button = button
        else:
            self.audio_button = button

    def _choose_folder(self) -> None:
        selected = filedialog.askdirectory(parent=self.root, title="Choose a folder of photos")
        if not selected:
            return
        folder = Path(selected)
        self.status_var.set("Checking photos…")
        self._set_busy("scan")
        self.worker = threading.Thread(target=self._scan_folder_worker, args=(folder,), daemon=True)
        self.worker.start()

    def _scan_folder_worker(self, folder: Path) -> None:
        try:
            images = discover_images(folder)
            self.event_queue.put(("folder_scan_complete", (folder, tuple(images), None)))
        except Exception as exc:
            self.event_queue.put(("folder_scan_complete", (folder, (), str(exc))))

    def _choose_audio(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Choose a music track",
            filetypes=[("Audio files", "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma *.aiff *.aif"), ("All files", "*.*")],
        )
        if not selected:
            return
        self.audio_var.set(Path(selected).name)
        if self.output_var.get().endswith("momento-video.mp4") or not self.output_var.get():
            audio_path = Path(selected)
            self.output_var.set(str(audio_path.with_name(f"{audio_path.stem}-video.mp4")))
        self._audio_path = Path(selected)
        if self.images:
            self.status_var.set("Ready to create.")

    def _choose_output(self) -> None:
        selected = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save video",
            defaultextension=".mp4",
            filetypes=[("MP4 video", "*.mp4")],
            initialfile=Path(self.output_var.get()).name if self.output_var.get() else "momento-video.mp4",
        )
        if selected:
            self.output_var.set(selected)

    def _resolution_changed(self, *_args: object) -> None:
        try:
            width, height = int(self.width_var.get()), int(self.height_var.get())
        except ValueError:
            self.orientation_var.set("Set a valid resolution")
            return
        orientation = orientation_for_resolution(width, height)
        self.orientation_var.set(orientation or "Use 16:9 or 4:3")
        self._update_export_details()

    def _update_export_details(self) -> None:
        """Keep the output specification summary in sync with chosen dimensions."""
        try:
            width, height = int(self.width_var.get()), int(self.height_var.get())
        except ValueError:
            self.export_details_var.set("MP4 · H.264 · CRF 18 · constant frame rate · AAC audio")
            return
        orientation = orientation_for_resolution(width, height)
        if orientation is None:
            self.export_details_var.set("Choose a 16:9 or 4:3 resolution · MP4 · H.264 · constant frame rate · AAC audio")
            return
        fps = self.fps_var.get().strip()
        fps_text = f"{fps} fps CFR" if fps.isdecimal() and 1 <= int(fps) <= 120 else "set FPS (1–120)"
        self.export_details_var.set(
            f"{width} × {height} ({orientation})  ·  MP4 / H.264, CRF 18, {fps_text}  ·  AAC 192 kb/s"
        )

    def _start_render(self) -> None:
        try:
            request = self._make_request()
            request.validate()
            tools = discover_tools()
        except (ValidationError, MediaToolError, OSError, ValueError) as exc:
            messagebox.showerror("Cannot create video", str(exc), parent=self.root)
            return
        if request.output.exists() and not messagebox.askyesno(
            "Replace video?", f"Replace {request.output.name} after the new video is ready?", parent=self.root
        ):
            return
        self.renderer = VideoRenderer(tools)
        self.progress_var.set(0)
        self.percent_label.configure(text="0%")
        self.status_var.set("Preparing video…")
        self._set_busy("render")
        self.worker = threading.Thread(target=self._render_worker, args=(request,), daemon=True)
        self.worker.start()

    def _make_request(self) -> RenderRequest:
        if not self.output_var.get().strip():
            raise ValidationError("Choose where to save the video.")
        audio = getattr(self, "_audio_path", None)
        if audio is None:
            raise ValidationError("Choose a music track.")
        try:
            width, height = int(self.width_var.get()), int(self.height_var.get())
        except ValueError as exc:
            raise ValidationError("Enter a valid resolution.") from exc
        try:
            fps = int(self.fps_var.get())
        except ValueError as exc:
            raise ValidationError("Enter a valid frame rate between 1 and 120 FPS.") from exc
        return RenderRequest(
            images=self.images,
            audio=audio,
            output=Path(self.output_var.get()).expanduser(),
            width=width,
            height=height,
            fps=fps,
        )

    def _render_worker(self, request: RenderRequest) -> None:
        assert self.renderer is not None
        try:
            output = self.renderer.render(
                request,
                lambda value, label: self.event_queue.put(("progress", (value, label))),
            )
            self.event_queue.put(("success", output))
        except (RenderError, ValidationError, MediaToolError) as exc:
            self.event_queue.put(("error", str(exc)))
        except Exception as exc:
            self.event_queue.put(("error", f"Unexpected error ({type(exc).__name__}): {exc}"))

    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self.event_queue.get_nowait()
                if kind == "progress":
                    value, label = payload  # type: ignore[misc]
                    self.progress_var.set(value)
                    self.percent_label.configure(text=f"{value:.0f}%")
                    self.status_var.set(label)
                elif kind == "folder_scan_complete":
                    folder, images, error = payload  # type: ignore[misc]
                    self._set_busy(None)
                    if error:
                        self.status_var.set("Could not read the photo folder.")
                        messagebox.showerror("Could not read folder", str(error), parent=self.root)
                        continue
                    self.images = tuple(images)
                    self.folder_var.set(str(folder))
                    if images:
                        self.photo_summary_var.set(f"{len(images)} photos · filename order")
                    else:
                        self.photo_summary_var.set("No supported photos found")
                    self.status_var.set(
                        "Ready to create." if images else "Choose a folder with supported image files."
                    )
                    if not self.output_var.get():
                        self.output_var.set(str(folder / "momento-video.mp4"))
                elif kind == "success":
                    self._set_busy(None)
                    self.progress_var.set(100)
                    self.percent_label.configure(text="100%")
                    self.status_var.set(f"Saved to {Path(payload).name}")
                elif kind == "error":
                    self._set_busy(None)
                    self.status_var.set("Cancelled." if "cancel" in str(payload).casefold() else "Could not create video.")
                    if "cancel" not in str(payload).casefold():
                        messagebox.showerror("Could not create video", str(payload), parent=self.root)
        except queue.Empty:
            pass
        if not self._closing:
            self.root.after(_POLL_MS, self._drain_events)

    def _set_busy(self, operation: str | None) -> None:
        self._operation = operation
        state = "disabled" if operation else "normal"
        self.create_button.configure(
            state=state,
            text="Creating…" if operation == "render" else "Create",
        )
        for widget in (
            self.folder_button,
            self.audio_button,
            self.width_entry,
            self.height_entry,
            self.fps_entry,
            self.output_browse_button,
            self.output_entry,
        ):
            widget.configure(state=state)
        if operation == "scan":
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate")

    def _on_close(self) -> None:
        if self._operation == "render" and self.worker and self.worker.is_alive():
            if not messagebox.askyesno("Cancel rendering?", "A video is being created. Stop and close Momento?", parent=self.root):
                return
            self._closing = True
            if self.renderer:
                self.renderer.cancel()
            self.root.after(150, self._finish_close)
            return
        self.root.destroy()

    def _finish_close(self) -> None:
        if self.worker and self.worker.is_alive():
            self.root.after(150, self._finish_close)
        else:
            self.root.destroy()


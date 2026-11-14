# Momento

**Turn a folder of photos and a song into an MP4 slideshow.** Momento is a
small desktop application built with Python and Tkinter. It orders images by
filename and can place clean cuts near estimated rhythmic pulses and attacks.

## Features

- Select a folder of JPEG, PNG, WebP, GIF, BMP, or TIFF images; unsupported
  files are ignored. Images are sorted by filename (natural order).
- Choose any audio file supported by FFmpeg, including MP3, WAV, AAC, M4A, FLAC,
  and OGG.
- Set a custom resolution. Orientation is inferred from the
  resolution and locked to a matching 16:9 or 4:3 ratio. Images are centered and
  letterboxed to preserve their aspect ratio.
- Generate H.264 MP4 with AAC audio at a selectable constant frame rate (1–120
  fps; defaults to 60). The music sets the total duration; photo
  timing varies slightly around even shares to align some cuts with estimated
  rhythmic pulses and audio attacks.
- No visual filters, overlays, or transitions are applied. Photos are centered
  and letterboxed to preserve their aspect ratio. Images smaller than the video
  canvas keep their source pixel dimensions; larger images are reduced
  proportionally to fit. The MP4 uses H.264 CRF 18 with 4:2:0 chroma for broad
  player compatibility. The selected resolution is enforced on the final video;
  source photos larger than the video
  frame must be downscaled, and low-resolution or already-compressed originals
  cannot gain detail from rendering.
- Timing analysis uses a lightweight audio-energy and waveform-edge heuristic.
  It does not identify notes, instruments, chords, or reliably detect every
  beat. Piano, guitar, percussion, and other sounds are analyzed through the
  same signal-level features, so timing alignment is approximate.
- Every valid image in the selected folder is included in filename order.
- Monitor background rendering with a percentage progress indicator.
- FFmpeg is discovered on `PATH`, or provided by the optional
  `imageio-ffmpeg` package.

## Requirements

- Python 3.10 or newer (usually includes Tk with python.org's Windows
  installer; Linux distributions may package Tk separately).
- Pillow 10 or newer.
- FFmpeg with `ffmpeg` and `ffprobe` on `PATH`, or the optional
  `imageio-ffmpeg` Python package for a bundled FFmpeg executable.

On Windows, double-click `Run-Momento.bat`. It creates a project-local virtual
environment, installs Momento and its dependencies if needed, and launches the
app. The first run needs an internet connection to download Python packages.

The optional `imageio-ffmpeg` distribution includes FFmpeg, but not FFprobe.
Momento can read audio duration from FFmpeg's output in that configuration. For
the broadest format support, install FFmpeg and FFprobe from your OS package
manager or [ffmpeg.org](https://ffmpeg.org/), and add their `bin` directory to
`PATH`.

## Run from source

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[ffmpeg,dev]"
python -m momento
```

To use an FFmpeg installation already on `PATH`, use
`python -m pip install -e .` instead of the `[ffmpeg]` extra.

On macOS or Linux, replace `.venv\Scripts\Activate.ps1` with
`source .venv/bin/activate`.

## Use

1. Select an image folder. Supported photos are sorted by natural filename order
   and included in the video.
2. Select a music file.
3. Set the output file and resolution. The orientation label follows
   the resolution; dimensions must match 16:9 or 4:3.
4. Select **Create**. The application validates inputs, renders in the
   background, and writes to a temporary file before replacing the destination.
   Every selected photo appears in filename order. Cut points are placed near
   estimated rhythmic pulses and signal attacks; the photos themselves receive
   no visual effects. Timing shifts are limited around each even-share boundary
   so all photos remain in the final video.

## Project layout

```text
momento/
  __init__.py
  __main__.py
  app.py                 Tkinter window, events, and worker coordination
  config.py              UI defaults and allowed image formats
  domain.py              Immutable render request and validation
  media.py               FFmpeg discovery, probing, and command construction
  renderer.py            Render lifecycle, progress, cleanup, and cancellation
  sorting.py             Stable natural filename sorting
  thumbnails.py          Image validation and discovery
tests/
  test_audio_analysis.py
  test_domain.py
  test_media.py
  test_sorting.py
```

## Development

```powershell
python -m pip install -e ".[ffmpeg,dev]"
python -m pytest
python -m ruff check .
python -m mypy
```

The repository includes a Windows `.bat` launcher for source checkouts. For
release builds, publish a wheel with `python -m build` and validate it with
`python -m twine check dist/*` before uploading it to a package index.

## Notes

- FFmpeg is a separate project. If you redistribute a build that includes
  FFmpeg, follow the license terms for the exact FFmpeg build and codecs you
  distribute. See [FFmpeg's legal notices](https://ffmpeg.org/legal.html).
- Rendering speed depends on the image count and output resolution,
  CPU, and FFmpeg build. The interface remains responsive while rendering.
- Momento does not upload or transmit the selected images or audio.

## License

MIT. See [LICENSE](LICENSE).


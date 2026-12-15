# Cutrange

Check whether a local video edit touched frames outside the approved ranges. Inspect a single export for black frames, exact frame holds and audio/video boundary offsets. Compare two exports for unintended changes, including a shift in the audio content even when both tracks are the same length.

[Windows x64 executable](https://github.com/pengy0537-pixel/cutrange/releases/download/v0.2.0/Cutrange-0.2.0-Windows-x64.exe) · [28-second demo](https://github.com/pengy0537-pixel/cutrange/releases/download/v0.2.0/Cutrange-0.2.0-Demo.mp4) · [中文](README.md) · [Sample report](docs/example.json)

The desktop UI is in Chinese. Click **试用合成样片** at the top right to generate a four-second fixture. Expect black frames 24–25, a nine-frame hold at 54–62 and an estimated audio delay of 160 ms. No footage leaves your machine. The unsigned Windows binary can fetch a checksum-pinned FFmpeg package from PyPI with your permission, or use an existing FFmpeg installation.

## CLI

Use Python 3.10+ with FFmpeg 7.1 on PATH, or set the FFMPEG environment variable. Tkinter is only needed for the desktop UI.

```sh
python cutrange.py final.mp4 --min-repeat 3 --sync-ms 80
python cutrange.py original.mp4 final.mp4 --allow 12:23 --allow 40:42
python cutrange.py final.mp4 --strict-qc
python -m unittest -v
```

Ranges are zero-based and inclusive. Allowing pixel changes never permits timing, frame count or audio packet changes. Exit 0 means no failing checks, 1 means a comparison failed or strict QC flagged a review item, and 2 means processing failed. Review `quality.needs_review` separately unless strict mode is on.

Only the first non-cover video stream and first audio stream are inspected. Whole-file lossy re-encoding may change almost every decoded frame. A static title or fade can intentionally trigger a review. The audio comparison estimates a global shift using the first 90 seconds of signal energy with a search radius of up to one second. Positive means later. It is not a lip-reading test. Ambiguous matches are reported as unreliable.

[MIT](LICENSE) covers Cutrange. FFmpeg is supplied separately under its own license. See [releases](https://github.com/pengy0537-pixel/cutrange/releases) for checksums. Please use synthetic material when [reporting an issue](https://github.com/pengy0537-pixel/cutrange/issues).

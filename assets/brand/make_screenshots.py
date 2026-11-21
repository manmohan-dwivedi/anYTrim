"""Render the README screenshots from synthetic data.

    .venv\\Scripts\\python.exe assets\\brand\\make_screenshots.py

Why generate them instead of taking real ones:

* No real video, channel or URL appears anywhere, so the documentation
  never looks like it is advertising somebody's content.
* They can be regenerated after a UI change without anyone having to
  reproduce a particular app state by hand.
* Nothing touches the network, and nothing touches your real settings or
  history — APPDATA is redirected to a temporary folder before anytrim is
  imported, and JobManager.pump is stubbed out so no download can start.

Outputs: docs/images/{download,clips,queue,history}.png
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Redirect app data BEFORE anytrim.core.settings computes its paths.
_SANDBOX = Path(tempfile.mkdtemp(prefix="anytrim_shots_"))
os.environ["APPDATA"] = str(_SANDBOX)

from PySide6.QtCore import Qt                                   # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

from anytrim.core.downloader import Progress                    # noqa: E402
from anytrim.core.formats import parse_formats                  # noqa: E402
from anytrim.core.history import Entry                          # noqa: E402
from anytrim.core.probe import MediaInfo                        # noqa: E402
from anytrim.ui import jobs as uijobs                           # noqa: E402
from anytrim.ui.main_window import MainWindow                   # noqa: E402

OUT = ROOT / "docs" / "images"
SIZE = (1280, 840)

# Nothing may actually run. The queue page is populated by hand below.
uijobs.JobManager.pump = lambda self: None                      # type: ignore

DEMO_URL = "https://www.youtube.com/watch?v=EXAMPLE12345"
# A neutral folder: the real one would put the machine's user name in every
# screenshot, which has no business being in public documentation.
DEMO_DIR = r"D:\Videos"
DEMO_TITLE = "Open Movie — Sample Footage in 4K60 [demo]"


def demo_formats() -> list:
    """A believable YouTube format list: no H.264 above 1080p, as in life."""
    raw = [
        dict(format_id="701", ext="mp4", vcodec="av01.0.12M.08", acodec="none",
             width=3840, height=2160, fps=60, tbr=19800, vbr=19800,
             filesize=4_980_000_000, dynamic_range="SDR", protocol="https"),
        dict(format_id="315", ext="webm", vcodec="vp09.00.51.08", acodec="none",
             width=3840, height=2160, fps=60, tbr=22400, vbr=22400,
             filesize=5_630_000_000, dynamic_range="SDR", protocol="https"),
        dict(format_id="699", ext="mp4", vcodec="av01.0.09M.08", acodec="none",
             width=2560, height=1440, fps=60, tbr=9100, vbr=9100,
             filesize=2_290_000_000, dynamic_range="SDR", protocol="https"),
        dict(format_id="698", ext="mp4", vcodec="av01.0.08M.08", acodec="none",
             width=1920, height=1080, fps=60, tbr=4600, vbr=4600,
             filesize=1_160_000_000, dynamic_range="SDR", protocol="https"),
        dict(format_id="299", ext="mp4", vcodec="avc1.64002A", acodec="none",
             width=1920, height=1080, fps=60, tbr=5400, vbr=5400,
             filesize=1_360_000_000, dynamic_range="SDR", protocol="https"),
        dict(format_id="136", ext="mp4", vcodec="avc1.4d401f", acodec="none",
             width=1280, height=720, fps=30, tbr=2300, vbr=2300,
             filesize=580_000_000, dynamic_range="SDR", protocol="https"),
        dict(format_id="251", ext="webm", vcodec="none", acodec="opus",
             abr=129, asr=48000, audio_channels=2,
             filesize=32_500_000, protocol="https"),
        dict(format_id="140", ext="m4a", vcodec="none", acodec="mp4a.40.2",
             abr=129, asr=44100, audio_channels=2,
             filesize=32_900_000, protocol="https"),
        dict(format_id="250", ext="webm", vcodec="none", acodec="opus",
             abr=70, asr=48000, audio_channels=2,
             filesize=17_600_000, protocol="https"),
    ]
    return parse_formats(raw)


def demo_info() -> MediaInfo:
    return MediaInfo(
        url=DEMO_URL, video_id="EXAMPLE12345", title=DEMO_TITLE,
        uploader="Sample Channel", duration=4_092.0, thumbnail="",
        formats=demo_formats(), extractor="youtube",
    )


def _thumb_placeholder(w: int = 208, h: int = 117):
    """A neutral 16:9 tile standing in for the video thumbnail.

    A real one would mean a real video, which is exactly what these
    screenshots are meant to avoid.
    """
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QPainter, QPixmap

    from anytrim.ui.resources import asset

    pix = QPixmap(w, h)
    pix.fill(QColor("#1b1f2a"))
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    mark = QPixmap(asset("mark-256.png"))
    if not mark.isNull():
        side = int(h * 0.46)
        painter.setOpacity(0.55)
        painter.drawPixmap(
            int((w - side) / 2), int((h - side) / 2), side, side,
            mark.scaled(side, side, Qt.KeepAspectRatio,
                        Qt.SmoothTransformation))
    painter.setOpacity(1.0)
    painter.setPen(QColor("#242836"))
    painter.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    painter.end()
    return pix


def fill_download(win: MainWindow) -> None:
    win.download_page.url_input.setText(DEMO_URL)
    win.download_page._on_single(demo_info())
    win.download_page.thumb.setPixmap(_thumb_placeholder())


def fill_clips(win: MainWindow) -> None:
    """Three ranges, deliberately overlapping — that is a supported case."""
    page = win.clips_page
    from anytrim.core.clips import ClipPlan

    page.plan = ClipPlan(title=DEMO_TITLE, url=DEMO_URL, duration=4_092.0,
                         out_dir=DEMO_DIR)
    page.src_lab.setText(DEMO_TITLE)
    page.mode_lab.setText(
        "Downloading only the selected ranges — the rest is never fetched.")
    page.remote_row.show()
    page._reset_ranges(3)
    for rng, (a, b) in zip(page.plan.ranges,
                           [(312.0, 886.0), (700.0, 1_500.0), (1_804.0, 2_600.0)]):
        rng.start, rng.end = a, b
    page.count.blockSignals(True)
    page.count.setValue(3)
    page.count.blockSignals(False)
    page.prev_note.setText(
        "Preview is a throwaway low-res render — the clip itself is a "
        "lossless copy.")
    page._sync_all()


def fill_queue(win: MainWindow) -> None:
    rows = [
        ("Open Movie — Sample Footage in 4K60 [demo]", "running", 46.0,
         4_980_000_000, 12_400_000),
        ("Conference Talk — Sample Recording [demo]", "running", 12.0,
         1_160_000_000, 8_900_000),
        ("Sample Footage 00:05:12-00:06:26 (clip 1)", "completed", 100.0,
         181_000_000, 0),
        ("Tutorial Series — Episode 4 [demo]", "paused", 68.0,
         860_000_000, 0),
        ("Album Sampler — Audio only [demo]", "queued", 0.0, 0, 0),
    ]
    for title, state, pct, total, speed in rows:
        entry = Entry(url=DEMO_URL, title=title, uploader="Sample Channel",
                      duration=4_092.0, quality="best", spec_label="Best · AV1",
                      state="queued", out_dir=DEMO_DIR)
        if state == "completed":
            entry.filepath = f"{DEMO_DIR}\\{title}.mkv"
            entry.filesize = total
        job = win.manager.enqueue(entry, autostart=False)
        entry.state = state
        entry.downloaded = int(total * pct / 100)
        job.last = Progress(status="downloading", downloaded=entry.downloaded,
                            total=total or None, speed=speed or None,
                            eta=int((total - entry.downloaded) / speed)
                            if speed else None)
        win.queue_page._on_changed(job.id)
    win._refresh_nav()


def fill_history(win: MainWindow) -> None:
    """Six finished items, distinct from the queue's, with real files.

    The files are empty placeholders inside the sandbox: without them every
    row would render as "File missing", which is a true state of the app but
    a misleading screenshot.
    """
    now = time.time()
    folder = _SANDBOX / "Videos"
    folder.mkdir(parents=True, exist_ok=True)

    rows = [
        ("Nature Reel — Sample Footage in 4K60 [demo]", "completed",
         4_980_000_000, 3.2, "download"),
        ("Nature Reel 00-12-40_00-14-02 (clip 1)", "completed",
         181_000_000, 3.1, "clip_local"),
        ("Nature Reel 00-31-05_00-32-18 (clip 2)", "completed",
         219_000_000, 3.0, "clip_local"),
        ("Keynote Recording — Sample [demo]", "completed",
         1_160_000_000, 26.0, "download"),
        ("Podcast Episode 12 — Audio only [demo]", "completed",
         32_500_000, 51.0, "download"),
        ("Short Film — Sample [demo]", "failed", 0, 74.0, "download"),
    ]
    for title, state, size, hours_ago, kind in rows:
        path = ""
        if size:
            path = folder / f"{title}.mkv"
            path.touch()
            path = str(path)
        entry = Entry(
            url=DEMO_URL, title=title, uploader="Sample Channel",
            kind=kind, state=state, filesize=size, filepath=path,
            spec_label="Best · AV1" if kind == "download" else "Lossless copy",
            error="" if state == "completed" else
                  "Requested format is not available (yt-dlp is out of date)",
            added_at=now - hours_ago * 3600,
            finished_at=now - hours_ago * 3600 + 420,
        )
        if kind.startswith("clip"):
            entry.clip_start, entry.clip_end = 760.0, 842.0
            entry.clip_of = "Nature Reel — Sample Footage in 4K60 [demo]"
        win.history.add(entry)
    win.history_page.reload()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)

    win = MainWindow()
    win.st.download_dir = DEMO_DIR
    win.download_page.st.download_dir = DEMO_DIR
    win.download_page.dest_edit.setText(DEMO_DIR)
    win.clips_page.dest_edit.setText(DEMO_DIR)
    win.resize(*SIZE)
    win.show()

    fill_download(win)
    fill_clips(win)
    fill_queue(win)
    fill_history(win)

    pages = {"download": 0, "clips": 1, "queue": 2, "history": 3}
    for name, index in pages.items():
        win.go(index)
        for _ in range(12):            # let layouts settle and art paint
            app.processEvents()
            time.sleep(0.04)
        if name == "clips":
            # The timeline is the point of this page and it sits below the
            # fold at this window size, so scroll to it before grabbing.
            bar = win.clips_page.scroll.verticalScrollBar()
            bar.setValue(bar.maximum())
            for _ in range(10):
                app.processEvents()
                time.sleep(0.04)
        path = OUT / f"{name}.png"
        win.grab().save(str(path))
        print(f"  docs/images/{name}.png  "
              f"{path.stat().st_size / 1024:.0f} KB")

    win.manager.shutdown(500)
    app.quit()


if __name__ == "__main__":
    main()

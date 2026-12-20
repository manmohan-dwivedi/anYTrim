"""Background threads for metadata fetching and self-update."""

from __future__ import annotations

import urllib.request
import warnings

from PySide6.QtCore import QThread, Signal

from ..core.probe import (
    MediaInfo, ProbeError, probe, probe_playlist,
)
from ..core import updater
from ..core.tools import Toolchain, YtDlpUpdateError, update_ytdlp

_retired: set[QThread] = set()


def retire(worker: QThread | None) -> None:
    """Let go of a worker the page no longer wants, without crashing.

    A QThread whose last Python reference disappears while it runs takes
    the whole process down -- measured: the app just exits. Its late result
    also belongs to whatever the page showed before. So stop listening to
    it, and hold on to it until it ends by itself.
    """
    if worker is None or not worker.isRunning():
        return
    for name in ("done", "failed", "loaded", "progress"):
        signal = getattr(worker, name, None)
        if signal is None:
            continue
        with warnings.catch_warnings():      # nothing connected is fine
            warnings.simplefilter("ignore")
            try:
                signal.disconnect()
            except (RuntimeError, TypeError):
                pass
    _retired.add(worker)
    worker.finished.connect(lambda w=worker: _retired.discard(w))


class ProbeWorker(QThread):
    """Full metadata (every format) for one video."""

    done = Signal(object)        # MediaInfo
    failed = Signal(str)

    def __init__(self, tools: Toolchain, url: str, cookies: str = ""):
        super().__init__()
        self.tools, self.url, self.cookies = tools, url, cookies

    def run(self) -> None:
        try:
            self.done.emit(probe(self.tools, self.url, self.cookies))
        except ProbeError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:                        # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class PlaylistWorker(QThread):
    """Cheap flat listing of a playlist or channel."""

    done = Signal(object)        # list[PlaylistEntry]
    failed = Signal(str)

    def __init__(self, tools: Toolchain, url: str, cookies: str = "",
                 limit: int = 500):
        super().__init__()
        self.tools, self.url, self.cookies, self.limit = tools, url, cookies, limit

    def run(self) -> None:
        try:
            self.done.emit(
                probe_playlist(self.tools, self.url, self.cookies, self.limit)
            )
        except ProbeError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:                        # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class RowProbeWorker(QThread):
    """Probe one playlist row on demand, so exact formats can be chosen."""

    done = Signal(int, object)   # row index, MediaInfo
    failed = Signal(int, str)

    def __init__(self, tools: Toolchain, row: int, url: str, cookies: str = ""):
        super().__init__()
        self.tools, self.row, self.url, self.cookies = tools, row, url, cookies

    def run(self) -> None:
        try:
            self.done.emit(self.row, probe(self.tools, self.url, self.cookies))
        except Exception as exc:                        # noqa: BLE001
            self.failed.emit(self.row, str(exc))


class ThumbWorker(QThread):
    loaded = Signal(bytes)

    def __init__(self, url: str):
        super().__init__()
        self.url = url

    def run(self) -> None:
        try:
            req = urllib.request.Request(
                self.url, headers={"User-Agent": "anYTrim/1.0"}
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                self.loaded.emit(resp.read())
        except Exception:                               # noqa: BLE001
            pass


class UpdateCheckWorker(QThread):
    """Is there a newer release than this build?"""

    done = Signal(object)        # updater.Release, or None when up to date
    failed = Signal(str)

    def run(self) -> None:
        try:
            self.done.emit(updater.check())
        except updater.UpdateError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:                        # noqa: BLE001
            self.failed.emit(f"Could not check for updates ({exc}).")


class UpdateDownloadWorker(QThread):
    """Fetch and verify a release's installer."""

    progress = Signal(int, int)  # bytes so far, total (0 if unknown)
    done = Signal(str)           # path to the verified installer
    failed = Signal(str)

    def __init__(self, release: "updater.Release"):
        super().__init__()
        self.release = release
        self._stop = False

    def cancel(self) -> None:
        self._stop = True

    def run(self) -> None:
        try:
            path = updater.download(self.release, progress=self.progress.emit,
                                    cancelled=lambda: self._stop)
            self.done.emit(str(path))
        except updater.UpdateError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:                        # noqa: BLE001
            self.failed.emit(f"The update could not be downloaded ({exc}).")


class YtDlpUpdateWorker(QThread):
    """Run the bundled yt-dlp's own updater off the UI thread."""

    done = Signal(str)           # version now installed
    failed = Signal(str)

    def __init__(self, tools: Toolchain):
        super().__init__()
        self.tools = tools

    def run(self) -> None:
        try:
            self.done.emit(update_ytdlp(self.tools))
        except YtDlpUpdateError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:                        # noqa: BLE001
            self.failed.emit(f"yt-dlp could not be updated ({exc}).")

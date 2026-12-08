"""Background threads for metadata fetching and self-update."""

from __future__ import annotations

import urllib.request

from PySide6.QtCore import QThread, Signal

from ..core.probe import (
    MediaInfo, ProbeError, probe, probe_playlist,
)
from ..core import updater
from ..core.tools import Toolchain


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

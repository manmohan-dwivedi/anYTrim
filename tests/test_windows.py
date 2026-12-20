"""Window and single-instance checks.

Separate from ``test_core.py`` on purpose. Those checks never touch Qt, which
is what keeps the core testable in a second with nothing installed. These
ones have to build real widgets, so they need PySide6 and they are slower —
about three seconds, most of it waiting on a second process.

    .venv\\Scripts\\python.exe tests\\test_windows.py

Nothing here touches your real settings or history: ``APPDATA`` is pointed at
a throwaway folder before anything is imported, and Qt runs offscreen, so no
window ever appears.

Two internal modes let the file test itself across process boundaries:

    --serve <logfile>   act as the copy that is already running
    --launch            act as a second launch and hand over

That matters because the interesting failure only happens between two real
processes: the second one exits, Windows takes its end of the pipe with it,
and a message nobody has read yet dies in the buffer. In-process checks
cannot see that at all.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_SANDBOX = Path(tempfile.mkdtemp(prefix="anytrim_tests_"))
os.environ["APPDATA"] = str(_SANDBOX)
# A new window checks GitHub for updates a moment after it opens. These
# checks run offline, so that one is switched off in the sandbox settings.
(_SANDBOX / "anYTrim").mkdir()
(_SANDBOX / "anYTrim" / "settings.json").write_text(
    '{"check_updates": false}', encoding="utf-8")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QTimer                                  # noqa: E402
from PySide6.QtNetwork import QLocalSocket                         # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton            # noqa: E402

from anytrim.ui.instance import _ACK, _HELLO, SingleInstance       # noqa: E402

FAILED: list[str] = []


def check(label: str, got, want) -> None:
    ok = got == want
    if not ok:
        FAILED.append(label)
    print(f"  {'pass' if ok else 'FAIL'}  {label}"
          + ("" if ok else f"   got {got!r}, wanted {want!r}"))


def section(name: str) -> None:
    print(f"\n{name}")


# =====================================================================
# the two helper modes, which run instead of the checks
# =====================================================================
def serve(log: str) -> int:
    """Be the copy that is already running: note every launch handed over."""
    app = QApplication([])
    guard = SingleInstance(app)
    if not guard.claim():
        print("nothing to do: another copy already holds the socket")
        return 2
    Path(log).write_text("", encoding="utf-8")       # 'ready' for the parent
    print(f"listening on {guard.name}", flush=True)

    def note() -> None:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write("launch\n")

    guard.activation_requested.connect(note)
    QTimer.singleShot(20_000, app.quit)              # never hang a test run
    return app.exec()


def launch() -> int:
    """Be a second launch: refuse to start, hand over, exit."""
    app = QApplication([])
    guard = SingleInstance(app)
    if guard.claim():
        print("FAIL: claimed the socket, so nothing was listening")
        return 1
    return 0 if guard.hand_over() else 1


if "--serve" in sys.argv:
    raise SystemExit(serve(sys.argv[sys.argv.index("--serve") + 1]))
if "--launch" in sys.argv:
    raise SystemExit(launch())


# =====================================================================
# the checks
# =====================================================================
from anytrim.core.history import Entry                             # noqa: E402
from anytrim.ui import jobs as uijobs                              # noqa: E402
from anytrim.ui import main_window as mw                           # noqa: E402

# Nothing may actually start downloading.
uijobs.JobManager.pump = lambda self: None              # type: ignore

app = QApplication(sys.argv)


def spin(until, ms: int = 2000) -> None:
    """Run the event loop until *until* is true, or time runs out.

    The real app always sits inside ``app.exec()``; a test has to pump by
    hand or a socket message is never delivered at all.
    """
    deadline = time.monotonic() + ms / 1000
    while time.monotonic() < deadline and not until():
        app.processEvents()
        time.sleep(0.01)


section("The socket guard")
first = SingleInstance(app)
check("the first copy claims the app", first.claim(), True)
second = SingleInstance(app)
check("a second copy is refused", second.claim(), False)

seen: list[int] = []
first.activation_requested.connect(lambda: seen.append(1))

# hand_over() cannot be exercised from inside one process: it blocks in
# waitForReadyRead, which pumps only its own socket, so the server half --
# living here too -- never gets to accept the connection and acknowledge it.
# The two-process section at the bottom covers that. What is checked here is
# the server half: a message arriving is acknowledged and announced once.
wire = QLocalSocket()
wire.connectToServer(first.name)
check("a launch can connect", wire.waitForConnected(500), True)
wire.write(_HELLO)
wire.flush()
spin(lambda: bool(seen))
check("the running copy is told once", len(seen), 1)
check("and acknowledges it", bytes(wire.readAll().data()).strip(), _ACK)
wire.abort()


section("A second window is a second view, not a second app")
w1 = mw.MainWindow()
check("one window open", len(mw.MainWindow.windows), 1)

# Something in flight, so seeding and the shutdown rule can both be checked.
entry = Entry(url="https://example.invalid/watch?v=demo", title="In flight")
job = w1.manager.adopt(entry)
job.entry.state = "running"             # Job.state reads through to the entry

w2 = w1.open_window()
check("two windows open", len(mw.MainWindow.windows), 2)
check("the settings object is shared", w2.st is w1.st, True)
check("the history object is shared", w2.history is w1.history, True)
check("the download queue is shared", w2.manager is w1.manager, True)
check("a new window shows what is already running",
      list(w2.queue_page.rows), [entry.id])


section("One remembered destination folder")
from anytrim.core.settings import Settings, default_download_dir  # noqa: E402
check("a fresh install saves to Downloads",
      default_download_dir(), str(Path.home() / "Downloads"))
w1.download_page.dest_edit.setText(r"X:\\picked here")
w1.download_page.dest_edit.editingFinished.emit()
check("the Download page's Save to is saved",
      Settings.load().download_dir, r"X:\\picked here")
check("the Clips page follows", w1.clips_page.dest_edit.text(), r"X:\\picked here")
check("the clips themselves go there", w1.clips_page.plan.out_dir, r"X:\\picked here")
check("Settings follows", w1.settings_page.dir_input.text(), r"X:\\picked here")
check("the other window follows", w2.download_page.dest_edit.text(), r"X:\\picked here")
w2.clips_page.dest_edit.setText("")
w2.clips_page.dest_edit.editingFinished.emit()
check("an emptied box puts the saved folder back, not \"\"",
      (w2.clips_page.dest_edit.text(), Settings.load().download_dir),
      (r"X:\\picked here", r"X:\\picked here"))
w1.settings_page.dest_changed.emit(r"Y:\\from settings")
check("a new window opens on the remembered folder",
      mw.MainWindow().download_page.dest_edit.text(), r"Y:\\from settings")
mw.MainWindow.windows[-1].close()


section("Choosing the audio language of a dubbed video")
from anytrim.core.formats import parse_formats  # noqa: E402
from anytrim.core.probe import MediaInfo  # noqa: E402
_dub = MediaInfo(url="https://example.invalid/watch?v=dub", video_id="dub",
                 title="Dubbed", uploader="", duration=60.0, thumbnail="",
                 formats=parse_formats([
    {"format_id": "137", "vcodec": "avc1", "acodec": "none", "height": 1080},
    {"format_id": "251-0", "vcodec": "none", "acodec": "opus", "language": "de",
     "format_note": "German, medium", "abr": 130},
    {"format_id": "251-1", "vcodec": "none", "acodec": "opus", "language": "en",
     "format_note": "English original (default), medium", "abr": 120},
]))
dp = w1.download_page
dp._on_single(_dub)
check("the language box lists the original first",
      [dp.lang_combo.itemData(i) for i in range(dp.lang_combo.count())], ["en", "de"])
check("the audio table starts on the original track",
      dp.audio_table.selected_format().format_id, "251-1")
dp.lang_combo.setCurrentIndex(1)
check("picking German swaps the audio track",
      dp.audio_table.selected_format().format_id, "251-0")
_got = []
dp.queue_requested.connect(_got.extend)
dp._queue_single()
check("the queued download carries the German track",
      _got[0].selector.split("/")[0], "137+251-0")
check("and says so", "German" in _got[0].spec_label, True)
check("and is named as a dub", _got[0].audio_lang, "de")
dp.lang_combo.setCurrentIndex(0)
dp._queue_single()
check("the original audio is not marked as a dub", _got[-1].audio_lang, "")
dp.queue_requested.disconnect(_got.extend)
dp.lang_combo.setCurrentIndex(1)
w1._clip_remote(_dub)
check("Clip instead keeps German", w1.clips_page.lang.currentData(), "de")
_single = MediaInfo(url="https://example.invalid/x", video_id="x", title="One",
                    uploader="", duration=60.0, thumbnail="",
                    formats=parse_formats([
    {"format_id": "251", "vcodec": "none", "acodec": "opus", "language": "en"}]))
dp._on_single(_single)
check("a one-language video shows no language box",
      dp.lang_combo.isHidden(), True)


section("Loading a new source while a worker still runs")
from PySide6.QtCore import QThread, Signal  # noqa: E402


class _SlowUrl(QThread):
    done = Signal(str)
    failed = Signal(str)

    def run(self):
        time.sleep(0.6)
        self.done.emit("https://stale.invalid/old-video")


cp = w1.clips_page
from anytrim.ui.workers import retire  # noqa: E402
retire(cp._url_worker)                  # the earlier load may still be resolving
cp._url_worker = _SlowUrl()
cp._url_worker.done.connect(cp._on_stream_url)
cp._url_worker.start()
cp.load_remote(_dub)                    # replaces the running worker
import gc  # noqa: E402
gc.collect()
_end = time.time() + 1.5
while time.time() < _end:
    app.processEvents()
    time.sleep(0.02)
check("the app survives replacing a running worker", True, True)
check("the old video's late preview URL is ignored",
      cp.preview_source == "https://stale.invalid/old-video", False)


section("Enter in the link box while a fetch is still running")
# The button is greyed out, but returnPressed still fires. A second fetch
# used to replace the running worker, and a QThread collected mid-run
# takes the whole app down.
from anytrim.core.tools import Toolchain  # noqa: E402
_saved_tools = dp.tools
dp.tools = Toolchain("yt-dlp", None)    # so the fetch gets past "not found"
dp.url_input.setText("https://example.invalid/watch?v=busy")
_busy = _SlowUrl()
dp._probe = _busy
_busy.start()
dp.url_input.returnPressed.emit()
check("a second fetch does not replace the running one", dp._probe is _busy, True)
gc.collect()
spin(lambda: not _busy.isRunning(), 2000)
check("the app survives Enter mid-fetch", True, True)
dp.tools = _saved_tools


section("A theme change reaches every window")
w2._set_theme("light")
check("the other window's header button flips", w1.theme_btn.text(), "Dark")
check("its Settings page agrees",
      w1.settings_page.theme_combo.currentText(), "light")
w2._set_theme("dark")


section("A found update shows in the header")
from anytrim.core.updater import Release                           # noqa: E402

check("no update button until there is an update", w1.update_pill.isHidden(), True)
w1.settings_page._update_checked(Release(
    "9.9.9", "https://example.invalid/r", "https://example.invalid/a.exe",
    "a.exe", 1, None))
check("one appears once an update is found", w1.update_pill.isHidden(), False)
check("and names the version", w1.update_pill.text(), "Update to 9.9.9")
check("the Settings page offers the same update",
      w1.settings_page.update_btn.text(), "Update to 9.9.9")


section("Closing one window leaves the shared queue alone")
w2.close()
check("one window left", len(mw.MainWindow.windows), 1)
check("the download is still running", job.state, "running")


section("The 'open another window?' question")


class FakeBox:
    """Stands in for QMessageBox, because exec() would block the test."""

    instances: list["FakeBox"] = []
    pick = "stay"               # which button the user 'clicks'
    reentrant = False           # whether a further launch lands mid-question

    Question = AcceptRole = RejectRole = object()

    def __init__(self, parent=None):
        self.parent = parent
        self.buttons: dict[str, QPushButton] = {}
        FakeBox.instances.append(self)

    def setIcon(self, _):            pass            # noqa: E704,N802
    def setWindowTitle(self, _):     pass            # noqa: E704,N802
    def setText(self, _):            pass            # noqa: E704,N802
    def setInformativeText(self, _): pass            # noqa: E704,N802
    def setDefaultButton(self, _):   pass            # noqa: E704,N802

    def addButton(self, label, _role):               # noqa: N802
        self.buttons[label] = QPushButton(label)
        return self.buttons[label]

    def exec(self):
        # A real modal dialog keeps the event loop turning, so another
        # launch can arrive while it is up. The stand-in has to allow that.
        if FakeBox.reentrant:
            FakeBox.reentrant = False
            self.parent.on_second_launch()

    labels = {"open": "Open another window", "stay": "Use this window",
              "close": "Close anyway", "minimise": "Minimise instead"}

    def clickedButton(self):                         # noqa: N802
        return self.buttons[FakeBox.labels[FakeBox.pick]]


mw.QMessageBox = FakeBox                             # type: ignore

FakeBox.pick = "stay"
w1.on_second_launch()
check("asked once", len(FakeBox.instances), 1)
check("'use this window' opens nothing", len(mw.MainWindow.windows), 1)

FakeBox.instances.clear()
FakeBox.pick = "open"
w1.on_second_launch()
check("'open another window' opens exactly one",
      len(mw.MainWindow.windows), 2)
mw.MainWindow.windows[-1].close()

FakeBox.instances.clear()
FakeBox.pick = "stay"
FakeBox.reentrant = True
w1.on_second_launch()
check("a burst of launches asks once, not once per click",
      len(FakeBox.instances), 1)


section("Closing mid-download asks first")
# Reaching for the X with a download running is almost always a mistake,
# so the last window out offers to minimise and keep going instead.
FakeBox.instances.clear()
FakeBox.pick = "minimise"
w1.close()
check("a live download is worth a question", len(FakeBox.instances), 1)
check("minimise leaves the window open", len(mw.MainWindow.windows), 1)
check("and the download untouched", job.state, "running")


section("The last window out stops the queue")
FakeBox.instances.clear()
FakeBox.pick = "close"
w1.close()
check("no windows left", len(mw.MainWindow.windows), 0)
check("the download was paused so it can resume", job.state, "paused")


section("Starting an update closes every window, without asking")
# The download question is put before the update begins. Asking it again
# as setup starts would leave a window open holding the very files the
# installer is about to replace.
w3 = mw.MainWindow()
w3.open_window()
job3 = w3.manager.adopt(Entry(url="https://example.invalid/watch?v=up",
                              title="Mid-update"))
job3.entry.state = "running"
FakeBox.instances.clear()
w3.settings_page.update_launched.emit()
check("nothing is asked", len(FakeBox.instances), 0)
check("both windows close", len(mw.MainWindow.windows), 0)
check("the download is paused, to resume in the new version",
      job3.state, "paused")
mw.MainWindow.updating = False


section("Two real processes")
# Give up the socket first, or the child cannot claim it.
first._server.close()                                       # noqa: SLF001

LOG = _SANDBOX / "launches.log"
env = dict(os.environ, PYTHONIOENCODING="utf-8")
server = subprocess.Popen(
    [sys.executable, __file__, "--serve", str(LOG)],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
try:
    for _ in range(100):                                    # up to 10 seconds
        if LOG.is_file():
            break
        time.sleep(0.1)
    check("the first process is listening", LOG.is_file(), True)

    codes = [subprocess.call([sys.executable, __file__, "--launch"],
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, env=env)
             for _ in range(3)]
    check("three more launches all hand over and exit cleanly",
          codes, [0, 0, 0])

    for _ in range(50):
        if LOG.read_text(encoding="utf-8").count("launch") == 3:
            break
        time.sleep(0.1)
    check("all three arrived",
          LOG.read_text(encoding="utf-8").count("launch"), 3)
    check("the first process is still running", server.poll(), None)
finally:
    server.terminate()
    server.wait(timeout=10)

print("\n" + "=" * 62)
if FAILED:
    print(f"{len(FAILED)} FAILED: " + "; ".join(FAILED))
    raise SystemExit(1)
print("All window checks passed.")

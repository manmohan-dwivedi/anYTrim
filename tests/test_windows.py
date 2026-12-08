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
_real_pump = uijobs.JobManager.pump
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


section("A theme change reaches every window")
w2._set_theme("light")
check("the other window's header button flips", w1.theme_btn.text(), "Dark")
check("its Settings page agrees",
      w1.settings_page.theme_combo.currentText(), "light")
w2._set_theme("dark")


section("Scrolling a page does not change the boxes it passes over")
from PySide6.QtCore import QPoint, QPointF, Qt                      # noqa: E402
from PySide6.QtGui import QWheelEvent                               # noqa: E402
from PySide6.QtWidgets import QAbstractScrollArea                   # noqa: E402
_combo = w1.settings_page.cookie_combo
_before = _combo.currentIndex()
_area = _combo.parent()
while not isinstance(_area, QAbstractScrollArea):
    _area = _area.parent()
_bar = _area.verticalScrollBar()
_bar.setMaximum(max(_bar.maximum(), 1000))
_bar.setValue(0)
_combo.clearFocus()
QApplication.sendEvent(_combo, QWheelEvent(
    QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120),
    Qt.NoButton, Qt.NoModifier, Qt.ScrollUpdate, False))
check("a wheel over an unfocused combo leaves it alone",
      _combo.currentIndex(), _before)
check("...and scrolls the page instead", _bar.value() > 0, True)
# A real wheel focuses a WheelFocus box before any filter runs.
check("the wheel cannot focus a box by itself",
      (_combo.focusPolicy() & Qt.WheelFocus) == Qt.WheelFocus, False)
check("...the clip count either",
      (w1.clips_page.count.focusPolicy() & Qt.WheelFocus) == Qt.WheelFocus,
      False)
check("...and the cookie setting is untouched",
      w1.st.cookies_from_browser, _combo.itemText(_before))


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


section("Clips page: as in 1.0.6, plus a link box")
from anytrim.ui.pages import clips as clips_mod                    # noqa: E402
from anytrim.ui.pages import vertical as vertical_mod              # noqa: E402
from anytrim.core.probe import MediaInfo                           # noqa: E402


class _NoStream:
    """Stands in for the yt-dlp stream lookup: these checks run offline."""
    def __init__(self, *a, **k):
        from PySide6.QtCore import QObject, Signal

        class _S(QObject):
            done = Signal(str)
            failed = Signal(str)
        self._s = _S()
        self.done, self.failed = self._s.done, self._s.failed

    def start(self):
        pass

    def isRunning(self):
        return False


clips_mod.StreamUrlWorker = _NoStream                              # type: ignore
cp, vp = w1.clips_page, w1.vertical_page
check("the Clips page is not vertical and adds nothing to an entry",
      (cp.vertical, cp._entry_extras(), cp.snap_btn.isHidden()),
      (False, {}, False))
check("one Clips tab: no separate Vertical tab",
      [b.text().split(" (")[0] for b in w1.nav], ["Download", "Clips", "Queue",
                                                  "History", "Settings"])
check("the Clips tab opens in lossless mode",
      (w1.clips_stack.currentWidget() is cp, cp.mode_seg.value()),
      (True, "lossless"))

_info = MediaInfo(url="https://example.invalid/watch?v=abc", video_id="abc",
                  title="Linked video", uploader="", duration=600.0,
                  thumbnail="")
cp._on_link_probed(_info)
check("a pasted link loads as a remote clip source",
      (cp.plan.url, cp.plan.title, cp.remote_row.isHidden(),
       cp.link_edit.text()),
      (_info.url, "Linked video", False, _info.url))
_live = MediaInfo(url="https://example.invalid/live", video_id="l",
                  title="Live now", uploader="", duration=None, thumbnail="",
                  is_live=True)
cp._on_link_probed(_live)
check("a live stream is refused, the loaded video stays",
      (cp.plan.title, "Live" in cp.mode_lab.text()), ("Linked video", True))
cp.link_edit.setText("not a link")
cp._load_link()
check("text that is not a link is not sent to yt-dlp",
      (cp._link_probe, "link" in cp.mode_lab.text()), (None, True))

_resolves: list = []
cp._resolve_stream = _resolves.append                       # type: ignore
cp._queue_thumbs = lambda: None                             # type: ignore
cp._on_stream_url("https://example.invalid/stream.mp4")
check("Play is ready as soon as a link's stream arrives",
      cp.play_btn.isEnabled(), True)
_403 = "Error opening input files: Server returned 403 Forbidden"
cp._on_frame_failed(0, _403)
cp._on_frame_failed(1, _403)
check("a refused stream link is fetched again, once", _resolves, [_info.url])
cp._on_frame_failed(0, _403)
check("...and a second refusal shows 'no frame'", cp.in_thumb.text, "no frame")
del cp._resolve_stream, cp._queue_thumbs


w1.download_page.url_input.setText("https://example.invalid/synced")
check("a link pasted on Download shows in both clip modes",
      (cp.link_edit.text(), vp.link_edit.text()),
      ("https://example.invalid/synced",) * 2)
vp.link_edit.setText(_info.url)
check("...and one typed in a clip mode shows on Download",
      (w1.download_page.url_input.text(), cp.link_edit.text()),
      (_info.url, _info.url))
cp.link_edit.clear()
check("clearing one box (loading a file) leaves the others",
      w1.download_page.url_input.text(), _info.url)

_blocked: list = []
clips_mod.QMessageBox = type("Box", (), {"warning": staticmethod(
    lambda parent, title, text: _blocked.append(text))})
_sent0: list = []
cp.queue_requested.connect(_sent0.append)
_keep = cp.plan.out_dir
cp.plan.out_dir = str(_SANDBOX / "file.txt")
(_SANDBOX / "file.txt").write_text("x")      # a file where a folder must go
cp._enqueue()
check("a folder Windows will not create is explained, not swallowed",
      (len(_sent0), len(_blocked), "Ransomware protection" in "".join(_blocked)),
      (0, 1, True))
cp.plan.out_dir = _keep
cp.queue_requested.disconnect(_sent0.append)

section("Mode switch: Vertical keeps the video, warning shown, crop editor")
cp.plan.ranges = [clips_mod.ClipRange(10 * i, 10 * i + 5) for i in range(5)]
cp._sync_all()
cp.mode_seg.set_value("vertical")
cp._on_mode("vertical")
check("flipping the switch shows the vertical page and fades it in",
      (w1.pages.currentWidget() is w1.clips_stack,
       w1.clips_stack.currentWidget() is vp, vp.graphicsEffect() is not None,
       vp.mode_seg.value(), cp.mode_seg.value()),
      (True, True, True, "vertical", "lossless"))
check("...the video comes along, trimmed to 3 clips, with a note",
      (vp.plan.url, vp.plan.title, len(vp.plan.ranges), vp.count.value(),
       "3" in vp.note_lab.text()),
      (_info.url, "Linked video", 3, 3, True))
check("...as copies, not shared with the lossless page",
      vp.plan.ranges[0] is not cp.plan.ranges[0], True)
spin(lambda: vp.graphicsEffect() is None, 1500)
check("the fade is removed once done", vp.graphicsEffect(), None)
check("vertical, crop always on, keyframe check hidden",
      (vp.vertical, vp.screen.interactive, vp.snap_btn.isHidden(),
       vp.screen.rect_f is not None), (True, True, True, True))
check("Standard PC by default: 3 clips at most",
      (vp.power_seg.value(), vp.count.maximum(), vp.gen_count.maximum()),
      ("standard", 3, 3))

from PySide6.QtGui import QImage                                   # noqa: E402
_img = QImage(480, 270, QImage.Format_RGB32)
_img.fill(0xFFFFFF)
vp.screen.set_image(_img)
vp.screen.resize(640, 360)


def _px_aspect(r, src=16 / 9):
    return round(r[2] * src / r[3], 3)


check("default is a centred, full-height 9:16: click and go",
      (_px_aspect(vp.crop_rect), round(vp.crop_rect[3], 3),
       round(vp.crop_rect[0] + vp.crop_rect[2] / 2, 3)), (0.562, 1.0, 0.5))
check("every frame view shows the same crop",
      (vp.in_thumb.rect_f, vp.out_thumb.rect_f),
      (vp.crop_rect, vp.crop_rect))
vp.crop_zoom.setValue(200)
check("zoom 200% halves the window and keeps 9:16",
      (round(vp.crop_rect[3], 3), _px_aspect(vp.crop_rect)), (0.5, 0.562))
vp.screen._emit(vp.screen._moved(vp.crop_rect, -1.0, -1.0))
check("dragging past the corner stops at the frame edge",
      (round(vp.crop_rect[0], 3), round(vp.crop_rect[1], 3)), (0.0, 0.0))
check("a locked corner drag keeps 9:16",
      _px_aspect(vp.screen._resized(vp.crop_rect, "br", 0.2, 0.05)), 0.562)
vp.aspect_seg.set_value("1:1")
vp._on_aspect("1:1")
check("switching to 1:1 reshapes the window", _px_aspect(vp.crop_rect), 1.0)
vp.aspect_seg.set_value("Free")
vp._on_aspect("Free")
_r = vp.screen._resized(vp.crop_rect, "r", 0.1, 0.0)
check("Free: an edge drag changes only that side",
      (round(_r[2] - vp.crop_rect[2], 3), _r[3] == vp.crop_rect[3]),
      (0.1, True))
vp.aspect_seg.set_value("9:16")
vp._reset_crop()
check("Reset goes back to the full-height 9:16",
      (_px_aspect(vp.crop_rect), round(vp.crop_rect[3], 3)), (0.562, 1.0))

vp.preview_source = "portrait.mp4"
vp._on_size("portrait.mp4", (1080, 1920))
check("a portrait source: 9:16 is the whole frame, drawn inside the bars",
      (tuple(round(v, 3) for v in vp.crop_rect), vp.screen.content_aspect),
      ((0.0, 0.0, 1.0, 1.0), 0.5625))
_f, _i = vp.screen.frame_rect(), vp.screen.image_rect()
check("...the picture is the middle of the letterboxed frame",
      (round(_f.width() / _f.height(), 3), _f.center() == _i.center()),
      (0.562, True))
vp._on_size("stale.mp4", (1920, 1080))
check("a measurement for an old source is ignored", vp.src_aspect, 0.5625)
vp._on_size("portrait.mp4", (1920, 1080))
vp.screen._emit(vp.screen._moved(vp.crop_rect, -1.0, 0.0))

_sent: list = []
for page in (cp, vp):
    page.queue_requested.connect(_sent.append)
_src = _SANDBOX / "local.mkv"
_src.write_bytes(b"x")
vp.plan = clips_mod.ClipPlan(title="Local", source_path=str(_src),
                             out_dir=str(_SANDBOX), duration=60.0,
                             ranges=[clips_mod.ClipRange(5, 15)])
vp._create()                                    # must not wait on keyframes
check("Create queues straight away, without a keyframe check",
      len(_sent), 1)
_e = _sent[0][0] if _sent else None
check("the queued clip carries the crop rectangle",
      _e and (_e.vertical, round(_e.crop_x, 3), round(_e.crop_y, 3),
              round(_e.crop_w, 3), round(_e.crop_h, 3)),
      (True, 0.0, 0.0, round(vp.crop_rect[2], 3), 1.0))

vp.count.setValue(3)
vp.power_seg.set_value("powerful")
vp._on_power("powerful")
check("Powerful PC allows 8 and is remembered",
      (vp.count.maximum(), w1.st.vertical_powerful), (8, True))
vp.count.setValue(6)
vp.power_seg.set_value("standard")
vp._on_power("standard")
check("back to Standard trims the batch to 3",
      (vp.count.value(), len(vp.plan.ranges)), (3, 3))

vp.scroll.verticalScrollBar().setValue(0)
vp._show_requirements()
check("'Check minimum requirements' scrolls to the bottom",
      vp.scroll.verticalScrollBar().value(),
      vp.scroll.verticalScrollBar().maximum())
for page in (cp, vp):
    page.queue_requested.disconnect(_sent.append)

vp.mode_seg.set_value("lossless")
vp._on_mode("lossless")
check("flipping back shows lossless with the vertical page's clips",
      (w1.clips_stack.currentWidget() is cp, cp.plan.source_path,
       len(cp.plan.ranges), cp.snap_btn.isHidden()),
      (True, str(_src), len(vp.plan.ranges), False))
w1._vertical_remote(_info)
check("Download page -> Vertical clip opens Clips in vertical mode",
      (w1.pages.currentWidget() is w1.clips_stack,
       w1.clips_stack.currentWidget() is vp, vp.plan.url),
      (True, True, _info.url))
w1._clip_remote(_info)
check("Download page -> Clip instead opens Clips in lossless mode",
      (w1.clips_stack.currentWidget() is cp, cp.plan.url), (True, _info.url))


section("A fresh stream link is held back until it serves")
import http.server, threading as _th                                # noqa: E401,E402
from anytrim.ui.preview import _wait_until_served                   # noqa: E402
_hits: list = []


class _Cold(http.server.BaseHTTPRequestHandler):
    def do_GET(self):                                               # noqa: N802
        _hits.append(1)
        self.send_response(403 if len(_hits) <= 2 else 206)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


_srv = http.server.HTTPServer(("127.0.0.1", 0), _Cold)
_th.Thread(target=_srv.serve_forever, daemon=True).start()
_wait_until_served(f"http://127.0.0.1:{_srv.server_port}/v", limit=5)
check("it waits out the 403s and stops at the first answer", len(_hits), 3)
_srv.shutdown()
from anytrim.ui.preview import _net                                 # noqa: E402
check("a stalled link read gives up and reconnects",
      "-rw_timeout" in _net("https://x/v") and "-reconnect" in _net("https://x/v"), True)
check("a local file gets no network options", _net("C:/v.mp4"), [])


section("Queue: vertical renders are capped, downloads are not")
_mgr = uijobs.JobManager(w1.tools, w1.st, w1.history)
_started: list = []


def _fake_start(job):
    job.entry.state = "running"
    _started.append(job.entry.title)


_mgr._start = _fake_start                                          # type: ignore
w1.st.max_parallel_jobs = 4
for n, vert in (("v1", True), ("v2", True), ("v3", True), ("d1", False)):
    _mgr.adopt(Entry(url="https://example.invalid/" + n, title=n,
                     kind="clip_local" if vert else "download",
                     vertical=vert)).entry.state = "queued"
w1.st.vertical_powerful = False
_real_pump(_mgr)
check("Standard PC: one render at a time, the download still starts",
      sorted(_started), ["d1", "v1"])
w1.st.vertical_powerful = True
_real_pump(_mgr)
check("Powerful PC: a second render starts", sorted(_started),
      ["d1", "v1", "v2"])
w1.st.vertical_powerful = False
w1.st.max_parallel_jobs = 3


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

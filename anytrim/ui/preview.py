"""Low-resolution clip preview with audio, powered by ffmpeg.

The Windows media backend decodes neither AV1 nor VP9, which is most of what
YouTube serves above 1080p, so ffmpeg does the decoding and Qt only plays
the results: raw RGB frames into a QLabel, raw PCM into a QAudioSink.

MEASURED, not assumed: 3 s of 4K60 AV1 scaled to 480x270 decodes in ~0.65 s
in software here (4.6x real time). Routing it through av1_cuvid measured
*slower* (dav1d is already heavily threaded, and the GPU path adds setup
cost), so there is deliberately no hardware-decode path.

Audio is the master clock. Video frames wait on the audio position rather
than on a wall clock, which is what keeps long clips in sync; with no audio
track, playback falls back to the wall clock. Silence the sink is fed while
the audio pipe is empty (start-up, a slow network) is not counted as
playback, so the picture never runs ahead of the sound, and a frame that is
already late is skipped rather than shown, so a slow PC stays in sync
instead of drifting into slow motion.
"""

from __future__ import annotations

import subprocess
import threading
import time
import urllib.error
import urllib.request

from PySide6.QtCore import QIODevice, QObject, QThread, QTimer, Signal
from PySide6.QtGui import QImage

from ..core.clips import _ffprobe_path
from ..core.settings import cookie_failure, without_cookies
from ..core.tools import CREATE_NO_WINDOW, Toolchain

PREVIEW_W, PREVIEW_H = 480, 270
THUMB_H = 150
PLAY_FPS = 24
# Preview only: skip the deblocking filter and allow non-bit-exact speed-ups.
# Measurably cheaper on a slow CPU; every decoder accepts the options.
FAST_DECODE = ["-skip_loop_filter", "all", "-flags2", "fast"]


def _net(source: str) -> list[str]:
    """MEASURED: about 1 in 4 YouTube reads stalls and ffmpeg waits ~53 s
    (or never) for it. Give up on a silent read after 2 s and reconnect."""
    if not source.startswith(("http://", "https://")):
        return []
    return ["-rw_timeout", "2000000", "-reconnect", "1",
            "-reconnect_on_network_error", "1", "-reconnect_streamed", "1",
            "-reconnect_delay_max", "2"]

AUDIO_RATE = 48000
AUDIO_CH = 2
AUDIO_BYTES_PER_FRAME = AUDIO_CH * 2        # s16le stereo

try:
    from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
    AUDIO_AVAILABLE = True
except ImportError:                          # PySide6-Addons not installed
    AUDIO_AVAILABLE = False

_audio_cache: dict[str, bool] = {}
_warm: list[threading.Thread] = []


def _pcm_format():
    fmt = QAudioFormat()
    fmt.setSampleRate(AUDIO_RATE)
    fmt.setChannelCount(AUDIO_CH)
    fmt.setSampleFormat(QAudioFormat.Int16)
    return fmt


def warm_audio() -> None:
    """Ask the sound device its first question off the UI thread.

    MEASURED: Windows takes ~1.9 s to answer the first format query, and
    every later one is instant. Done here at start-up, the first Play no
    longer freezes the window for two seconds.
    """
    if not AUDIO_AVAILABLE or _warm:
        return

    def run() -> None:
        try:
            dev = QMediaDevices.defaultAudioOutput()
            if not dev.isNull():
                dev.isFormatSupported(_pcm_format())
        except Exception:                    # noqa: BLE001
            pass

    _warm.append(threading.Thread(target=run, daemon=True))
    _warm[0].start()


def _scale_pad(w: int, h: int, fast: bool = False) -> str:
    flags = ":flags=fast_bilinear" if fast else ""
    return (f"scale={w}:{h}:force_original_aspect_ratio=decrease{flags},"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black")


def _probe(tools: Toolchain, source: str, args: list[str]) -> str:
    probe = _ffprobe_path(tools)
    if not probe:
        return ""
    try:
        r = subprocess.run([probe, "-v", "error", *args, source],
                           capture_output=True, text=True, timeout=45,
                           creationflags=CREATE_NO_WINDOW)
        return (r.stdout or "").strip()
    except Exception:                        # noqa: BLE001
        return ""


def has_audio(tools: Toolchain, source: str) -> bool:
    """Whether the source carries an audio stream worth opening a sink for."""
    if source in _audio_cache:
        return _audio_cache[source]
    out = _probe(tools, source, ["-select_streams", "a:0", "-show_entries",
                                 "stream=codec_type", "-of", "csv=p=0"])
    found = "audio" in out
    _audio_cache[source] = found
    return found


# --------------------------------------------------------------------------
# Stills
# --------------------------------------------------------------------------

class FrameWorker(QThread):
    done = Signal(int, float, QImage)
    failed = Signal(int, str)

    def __init__(self, tools: Toolchain, source: str, when: float,
                 slot: int, height: int = THUMB_H):
        super().__init__()
        self.tools, self.source, self.when = tools, source, when
        self.slot, self.height = slot, height

    def run(self) -> None:
        if not self.tools.ffmpeg:
            self.failed.emit(self.slot, "ffmpeg not found")
            return
        width = int(self.height * 16 / 9) // 2 * 2
        cmd = [self.tools.ffmpeg, "-hide_banner", "-loglevel", "error",
               "-nostdin", *_net(self.source),
               "-ss", f"{max(0.0, self.when):.3f}",
               "-i", self.source, "-frames:v", "1", "-an",
               "-vf", _scale_pad(width, self.height),
               "-f", "image2", "-vcodec", "mjpeg", "-q:v", "4", "pipe:1"]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=90,
                               creationflags=CREATE_NO_WINDOW)
        except Exception as exc:             # noqa: BLE001
            self.failed.emit(self.slot, str(exc))
            return
        img = QImage.fromData(r.stdout, "JPG") if r.stdout else QImage()
        if img.isNull():
            # ffmpeg's last line says why (a 403 makes the page re-link).
            err = (r.stderr or b"").decode("utf-8", "replace").strip()
            self.failed.emit(self.slot, err.splitlines()[-1] if err
                             else "could not decode a frame")
            return
        self.done.emit(self.slot, self.when, img)


class StreamUrlWorker(QThread):
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, tools: Toolchain, url: str, cookies: str = ""):
        super().__init__()
        self.tools, self.url, self.cookies = tools, url, cookies

    def run(self) -> None:
        if not self.tools.ytdlp:
            self.failed.emit("yt-dlp not found")
            return
        cmd = [self.tools.ytdlp, "--no-warnings", "-g",
               "-f", "best[height<=?480][acodec!=none]/best[height<=?720]/best"]
        if self.cookies:
            cmd += ["--cookies-from-browser", self.cookies]
        cmd.append(self.url)
        try:
            r = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=120, creationflags=CREATE_NO_WINDOW,
                               env=self.tools.child_env())
            if r.returncode and self.cookies and cookie_failure(r.stderr or ""):
                r = subprocess.run(without_cookies(cmd), capture_output=True,
                                   text=True, timeout=120,
                                   creationflags=CREATE_NO_WINDOW,
                                   env=self.tools.child_env())
        except Exception as exc:             # noqa: BLE001
            self.failed.emit(str(exc))
            return
        urls = [l.strip() for l in (r.stdout or "").splitlines() if l.strip()]
        if not urls:
            tail = (r.stderr or "").strip().splitlines()
            self.failed.emit(tail[-1] if tail else "no stream URL returned")
            return
        _wait_until_served(urls[0])
        self.done.emit(urls[0])


def _wait_until_served(url: str, limit: float = 10.0) -> None:
    """A fresh YouTube stream link answers 403 for a second or two. Play or
    a thumbnail in that window fails, so wait (asking for one byte) until
    it serves; anything but a 403 ends the wait at once."""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        try:
            req = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
            urllib.request.urlopen(req, timeout=10).close()
            return
        except urllib.error.HTTPError as exc:
            if exc.code != 403:
                return
        except Exception:                    # noqa: BLE001 (not http, offline)
            return
        time.sleep(0.4)


# --------------------------------------------------------------------------
# Audio
# --------------------------------------------------------------------------

class _PcmDevice(QIODevice):
    """Pull-mode PCM source for QAudioSink, fed by a reader thread.

    QAudioSink calls readData() from its own thread, so the buffer is
    guarded by a lock. Running dry returns silence rather than nothing: an
    empty read makes the sink go idle and it then needs restarting.
    """

    def __init__(self, pipe, parent: QObject | None = None):
        super().__init__(parent)
        self._pipe = pipe
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._eof = False
        self.underruns = 0
        self.silence = 0                     # bytes of padding handed out
        threading.Thread(target=self._fill, daemon=True).start()

    def _fill(self) -> None:
        try:
            while True:
                chunk = self._pipe.read(16384)
                if not chunk:
                    break
                with self._lock:
                    self._buf.extend(chunk)
        except Exception:                    # noqa: BLE001
            pass
        self._eof = True

    # -- QIODevice ---------------------------------------------------------
    def isSequential(self) -> bool:          # noqa: N802
        return True

    def bytesAvailable(self) -> int:         # noqa: N802
        with self._lock:
            return len(self._buf) + super().bytesAvailable()

    def readData(self, maxlen: int) -> bytes:        # noqa: N802
        with self._lock:
            take = bytes(self._buf[:maxlen])
            del self._buf[:len(take)]
        if take:
            return take
        if self._eof:
            return b""
        self.underruns += 1
        pad = min(maxlen, 4096) // AUDIO_BYTES_PER_FRAME * AUDIO_BYTES_PER_FRAME
        self.silence += pad
        return b"\x00" * pad

    def writeData(self, _data) -> int:       # noqa: N802
        return 0

    @property
    def drained(self) -> bool:
        with self._lock:
            return self._eof and not self._buf


class AudioTrack(QObject):
    """ffmpeg -> QAudioSink, with live volume and a playback clock."""

    def __init__(self, tools: Toolchain, source: str, start: float,
                 duration: float, volume: float, parent: QObject | None = None):
        super().__init__(parent)
        self.ok = False
        self._proc: subprocess.Popen | None = None
        self._sink = None
        self._dev: _PcmDevice | None = None
        self.position = 0.0                  # seconds, read by the video thread
        self._stamp = time.monotonic()       # when position was last read
        self._suspended = False
        self._byte_rate = AUDIO_RATE * AUDIO_BYTES_PER_FRAME

        if not AUDIO_AVAILABLE or not tools.ffmpeg:
            return
        dev = QMediaDevices.defaultAudioOutput()
        if dev is None or dev.isNull():
            return

        fmt = _pcm_format()
        if not dev.isFormatSupported(fmt):
            fmt = dev.preferredFormat()
            if fmt.sampleFormat() != QAudioFormat.Int16:
                return

        cmd = [tools.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
               *_net(source),
               "-ss", f"{max(0.0, start):.3f}", "-i", source,
               "-t", f"{max(0.05, duration):.3f}",
               "-vn", "-sn", "-f", "s16le",
               "-ar", str(fmt.sampleRate()), "-ac", str(fmt.channelCount()),
               "pipe:1"]
        try:
            self._proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW)
        except Exception:                    # noqa: BLE001
            return

        self._byte_rate = fmt.sampleRate() * fmt.channelCount() * 2
        self._dev = _PcmDevice(self._proc.stdout, self)
        self._dev.open(QIODevice.ReadOnly)
        self._sink = QAudioSink(dev, fmt, self)
        self._sink.setVolume(max(0.0, min(1.0, volume)))
        self._sink.start(self._dev)

        self._timer = QTimer(self)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.ok = True

    def _tick(self) -> None:
        if self._sink is not None and self._dev is not None:
            # processedUSecs() is the authoritative "how much audio has
            # actually reached the device" figure, minus the padding we
            # inserted while the pipe was empty.
            played = self._sink.processedUSecs() / 1_000_000.0
            self.position = max(0.0, played - self._dev.silence / self._byte_rate)
            self._stamp = time.monotonic()

    def now(self) -> float | None:
        """The playback clock for the video thread; None once audio ended.

        Between 25 ms ticks it extrapolates, so frames are paced smoothly
        rather than in tick-sized steps.
        """
        dev = self._dev
        if dev is None or dev.drained:
            return None
        if self._suspended or self.position <= 0.0:
            return self.position
        return self.position + min(0.1, time.monotonic() - self._stamp)

    def set_volume(self, v: float) -> None:
        if self._sink is not None:
            self._sink.setVolume(max(0.0, min(1.0, v)))

    def suspend(self) -> None:
        self._suspended = True
        if self._sink is not None:
            self._sink.suspend()

    def resume(self) -> None:
        if self._sink is not None:
            self._sink.resume()
        self._stamp = time.monotonic()
        self._suspended = False

    def stop(self) -> None:
        try:
            self._timer.stop()
        except Exception:                    # noqa: BLE001
            pass
        if self._sink is not None:
            try:
                self._sink.stop()
            except Exception:                # noqa: BLE001
                pass
            self._sink = None
        if self._proc is not None:
            try:
                self._proc.kill()
            except Exception:                # noqa: BLE001
                pass
            self._proc = None


# --------------------------------------------------------------------------
# Video
# --------------------------------------------------------------------------

class VideoStream(QThread):
    """Decode a range to RGB frames, paced by a clock callable."""

    frame = Signal(QImage, float)
    first_frame = Signal()
    ended = Signal()
    failed = Signal(str)

    def __init__(self, tools: Toolchain, source: str, start: float,
                 duration: float, clock=None):
        super().__init__()
        self.tools, self.source = tools, source
        # NOT self.start: that would shadow QThread.start() and make
        # launching the thread raise "'float' object is not callable".
        self.clip_start = start
        self.clip_duration = max(0.1, duration)
        self.clock = clock                   # () -> seconds, or None
        self._stop = False
        self._gate = threading.Event()
        self._gate.set()
        self._proc: subprocess.Popen | None = None
        self._wall: float | None = None      # wall time of frame 0
        self._paused_at: float | None = None
        self.dropped = 0

    def pause(self) -> None:
        self._paused_at = time.monotonic()
        self._gate.clear()

    def resume(self) -> None:
        # The wall clock kept running while paused; move frame 0 forward
        # by the pause, or the video would race to catch up.
        if self._paused_at is not None and self._wall is not None:
            self._wall += time.monotonic() - self._paused_at
        self._paused_at = None
        self._gate.set()

    @property
    def paused(self) -> bool:
        return not self._gate.is_set()

    def stop(self) -> None:
        self._stop = True
        self._gate.set()
        proc = self._proc
        if proc is not None:
            try:
                proc.kill()                  # unblocks a pending read at once
            except Exception:                # noqa: BLE001
                pass

    def run(self) -> None:
        if not self.tools.ffmpeg:
            self.failed.emit("ffmpeg not found")
            return
        w, h = PREVIEW_W, PREVIEW_H
        cmd = [self.tools.ffmpeg, "-hide_banner", "-loglevel", "error",
               "-nostdin", *_net(self.source), *FAST_DECODE,
               "-ss", f"{max(0.0, self.clip_start):.3f}",
               "-i", self.source, "-t", f"{self.clip_duration:.3f}",
               "-an", "-sn", "-dn",
               "-vf", f"{_scale_pad(w, h, fast=True)},fps={PLAY_FPS}",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE,
                                    creationflags=CREATE_NO_WINDOW)
        except Exception as exc:             # noqa: BLE001
            self.failed.emit(str(exc))
            return
        self._proc = proc

        frame_bytes = w * h * 3
        period = 1.0 / PLAY_FPS
        index = 0
        skipped = 0
        try:
            while not self._stop:
                buf = proc.stdout.read(frame_bytes)
                if not buf or len(buf) < frame_bytes:
                    break
                self._gate.wait()
                if self._stop:
                    break
                due = index * period
                if index == 0:
                    self._wall = time.monotonic()
                    self.first_frame.emit()
                else:
                    late = self._wait_until(due)
                    if self._stop:
                        break
                    # Behind the clock: drop this frame to catch up, but
                    # show at least every fifth so the picture still moves.
                    if late > 2 * period and skipped < 4:
                        skipped += 1
                        self.dropped += 1
                        index += 1
                        continue
                skipped = 0
                self.frame.emit(
                    QImage(buf, w, h, w * 3, QImage.Format_RGB888).copy(), due)
                index += 1
        finally:
            for closer in (proc.kill, proc.stdout.close):
                try:
                    closer()
                except Exception:            # noqa: BLE001
                    pass
            self._proc = None

        if self._stop:
            return
        if index == 0:
            err = b""
            try:
                err = proc.stderr.read() or b""
            except Exception:                # noqa: BLE001
                pass
            msg = err.decode("utf-8", "replace").strip().splitlines()
            self.failed.emit(msg[-1] if msg else "no frames decoded")
            return
        self.ended.emit()

    def _wait_until(self, due: float) -> float:
        """Hold until this frame is due, by the audio clock if there is one.

        Returns how late the frame is, in seconds (0 when on time).
        """
        period = 1.0 / PLAY_FPS
        while not self._stop:
            self._gate.wait()
            if self._stop:
                return 0.0
            now = self.clock() if self.clock is not None else None
            if now is None:
                now = time.monotonic() - (self._wall or time.monotonic())
            lag = due - now
            if lag <= 0:
                return -lag
            time.sleep(min(lag, period))
        return 0.0


# --------------------------------------------------------------------------
# Controller
# --------------------------------------------------------------------------

class ClipPreview(QObject):
    """Owns the video thread and the audio track, and keeps them together."""

    frame = Signal(QImage, float)
    position = Signal(float)
    state_changed = Signal(str)              # stopped | buffering | playing | paused
    failed = Signal(str)

    def __init__(self, tools: Toolchain, parent: QObject | None = None):
        super().__init__(parent)
        self.tools = tools
        self.volume = 0.8
        self.muted = False
        self.state = "stopped"
        self.offset = 0.0                    # where in the clip we started
        self.length = 0.0
        self._video: VideoStream | None = None
        self._audio: AudioTrack | None = None
        self._source = ""
        self._base = 0.0

    # -- state -------------------------------------------------------------
    def _set_state(self, s: str) -> None:
        if s != self.state:
            self.state = s
            self.state_changed.emit(s)

    @property
    def playing(self) -> bool:
        return self.state in ("playing", "buffering")

    # -- transport ---------------------------------------------------------
    def play(self, source: str, start: float, duration: float,
             offset: float = 0.0) -> None:
        self.stop()
        self._source = source
        self._base = start
        self.length = max(0.1, duration)
        self.offset = max(0.0, min(offset, self.length - 0.05))

        begin = start + self.offset
        span = self.length - self.offset
        self._audio = AudioTrack(self.tools, source, begin, span,
                                 0.0 if self.muted else self.volume, self)
        clock = self._audio.now if (self._audio and self._audio.ok) else None

        self._video = VideoStream(self.tools, source, begin, span, clock)
        self._video.frame.connect(self._on_frame)
        self._video.first_frame.connect(self._on_first_frame)
        self._video.ended.connect(self._on_end)
        self._video.failed.connect(self._on_failed)
        self._set_state("buffering")
        self._video.start()

    def _on_first_frame(self) -> None:
        if self.state == "buffering":      # not if paused while decoding
            self._set_state("playing")

    def toggle(self) -> None:
        if self.state in ("playing", "buffering"):
            self.pause()
        elif self.state == "paused":
            self.resume()

    def pause(self) -> None:
        if self._video is not None:
            self._video.pause()
        if self._audio is not None:
            self._audio.suspend()
        self._set_state("paused")

    def resume(self) -> None:
        if self._audio is not None:
            self._audio.resume()
        if self._video is not None:
            self._video.resume()
        self._set_state("playing")

    def stop(self) -> None:
        v, self._video = self._video, None
        a, self._audio = self._audio, None
        if v is not None:
            v.stop()
            v.wait(2000)
        if a is not None:
            a.stop()
        self._set_state("stopped")

    def seek(self, offset: float) -> None:
        """Restart decoding at a new offset — ffmpeg has no seek-in-place."""
        if not self._source:
            return
        self.play(self._source, self._base, self.length, offset)

    # -- audio -------------------------------------------------------------
    def set_volume(self, v: float) -> None:
        self.volume = max(0.0, min(1.0, v))
        if self._audio is not None and not self.muted:
            self._audio.set_volume(self.volume)

    def set_muted(self, on: bool) -> None:
        self.muted = bool(on)
        if self._audio is not None:
            self._audio.set_volume(0.0 if self.muted else self.volume)

    @property
    def has_sound(self) -> bool:
        return bool(self._audio and self._audio.ok)

    # -- signals -----------------------------------------------------------
    def _stale(self) -> bool:
        """A queued signal from a stream already replaced by stop or seek."""
        return self.sender() is not self._video

    def _on_frame(self, img: QImage, at: float) -> None:
        if self._stale():
            return
        self.frame.emit(img, self.offset + at)
        self.position.emit(self.offset + at)

    def _on_end(self) -> None:
        if self._stale():
            return
        a, self._audio = self._audio, None
        if a is not None:
            a.stop()
        v, self._video = self._video, None
        # ended is emitted from inside run(): let the thread finish before
        # the last reference goes, or Qt aborts on a running QThread.
        v.wait(2000)
        self._set_state("stopped")
        self.position.emit(self.length)

    def _on_failed(self, msg: str) -> None:
        if self._stale():
            return
        self.stop()
        self.failed.emit(msg)

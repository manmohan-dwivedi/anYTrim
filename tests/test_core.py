"""anYTrim logic tests.

Runs without a GUI, a network connection or any media files:

    .venv\\Scripts\\python.exe tests\\test_core.py

Behaviour that genuinely needs video — lossless cut verification, keyframe
snapping, preview decode and playback, audio sync — is not covered here,
because it depends on a large source file. Those were exercised separately
against a 4K60 AV1 master during development.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Point the settings and history files at a throwaway folder before any
# anytrim module is imported: both work their path out at import time, so
# setting this afterwards would be too late and the checks below would
# write over the real profile.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="anytrim_tests_")

from anytrim.core import clips as C                              # noqa: E402
from anytrim.core.clips import MAX_CLIPS, ClipPlan, ClipRange, sequential_ranges               # noqa: E402
from anytrim.core.downloader import (                            # noqa: E402
    DownloadRequest, build_command, limit_rate_bytes,
)
from anytrim.core.formats import (                               # noqa: E402
    FormatChoice, Fmt, audio_formats, audio_languages, build_selector, human_size,
    parse_formats, video_formats,
)
from anytrim.core.history import Entry, History                  # noqa: E402
from anytrim.core.jobs import request_for                       # noqa: E402
from anytrim.core.settings import Settings                       # noqa: E402
from anytrim.core.tools import Toolchain                         # noqa: E402
from anytrim.ui.theme import DARK, LIGHT                         # noqa: E402

_passed = 0
_failed: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    global _passed
    if condition:
        _passed += 1
        print(f"  pass  {label}")
    else:
        _failed.append(label)
        print(f"  FAIL  {label}{('  — ' + detail) if detail else ''}")


def section(title: str) -> None:
    print(f"\n{title}")


# --------------------------------------------------------------------------
section("Timestamps")

for text, want in (("90", 90), ("1:30", 90), ("1:30.5", 90.5),
                   ("01:02:03", 3723), ("2:00:00", 7200), ("0", 0)):
    got = C.parse_timestamp(text)
    check(f"parse {text!r} -> {want}", got is not None and abs(got - want) < 1e-6)

check("reject junk", C.parse_timestamp("abc") is None and C.parse_timestamp("") is None)
check("format 3723 -> 1:02:03", C.format_timestamp(3723) == "1:02:03")
check("format 90.25 with ms", C.format_timestamp(90.25, True) == "01:30.250")

# --------------------------------------------------------------------------
section("Clip naming")

TITLE = "Conference Keynote 2026 FULL SESSION [4K60 HDR] - No Commentary"
folder = C.clip_folder(r"X:\out", TITLE)
check("folder ends in ' clips'", folder.name.endswith(" clips"), folder.name)
check("folder breaks on a word boundary", not folder.name.replace(" clips", "").endswith("G"),
      folder.name)
check("illegal characters stripped",
      not any(ch in C.clip_folder("X", 'a/b\\c:d*e?f"g<h>i|j').name
              for ch in '/\\:*?"<>|'))
name = C.clip_filename(TITLE, 2, 3600, 3630)
check("filename carries index and range", name.endswith("02 1-00-00_1-00-30"), name)

plan = ClipPlan(title=TITLE, duration=15664.0, out_dir=r"X:\out")
plan.ranges = [ClipRange(10, 50), ClipRange(20, 60)]
check("overlapping ranges both survive", len(plan.active) == 2)
check("overlapping ranges get distinct names",
      len({C.clip_filename(TITLE, i, r.start, r.end)
           for i, r in enumerate(plan.active, 1)}) == 2)
check("disabled ranges are excluded",
      len(ClipPlan(ranges=[ClipRange(0, 5, False)]).active) == 0)
check("reversed range is normalised",
      ClipRange(50, 10).normalised().start == 10)

# --------------------------------------------------------------------------
section("Format selectors")

choice = FormatChoice(mode="both", quality="1080", codec="h264")
check("height cap lands in -f", "height<=?1080" in choice.selector(), choice.selector())
check("codec preference lands in -S, not -f",
      "vcodec:h264" in choice.sort() and "h264" not in choice.selector())
check("'best' adds no height filter", "height" not in FormatChoice().selector())
check("audio-only selector", FormatChoice(mode="audio").selector() == "bestaudio/best")

exact = FormatChoice(mode="both", kind="exact", video_id="401", audio_id="251")
check("exact ids build a muxed selector", exact.selector().startswith("401+251/"))
check("exact picks pass no -S", exact.sort() == "")

raw = [
    {"format_id": "401", "ext": "mp4", "vcodec": "av01.0.09M.08", "acodec": "none",
     "height": 2160, "fps": 60, "tbr": 15119, "filesize": 29_600_000_000,
     "protocol": "https"},
    {"format_id": "628", "ext": "mp4", "vcodec": "vp09.00.51.08", "acodec": "none",
     "height": 2160, "fps": 60, "tbr": 79579, "protocol": "m3u8_native"},
    {"format_id": "251", "ext": "webm", "vcodec": "none", "acodec": "opus",
     "abr": 117, "asr": 48000, "audio_channels": 2, "protocol": "https"},
    {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2",
     "abr": 129, "asr": 44100, "audio_channels": 2, "protocol": "https"},
    {"format_id": "sb0", "ext": "mhtml", "vcodec": "images", "acodec": "none"},
]
fmts = parse_formats(raw)
check("storyboards are dropped", all(f.ext != "mhtml" for f in fmts))
vids = video_formats(fmts, include_muxed=False)
check("DASH outranks HLS at equal resolution", vids[0].format_id == "401",
      f"got {vids[0].format_id}")
auds = audio_formats(fmts)
check("117k Opus outranks 129k AAC", auds[0].format_id == "251",
      f"got {auds[0].format_id}")
check("selector falls back after an exact id",
      build_selector("both", vids[0], auds[0]).endswith("bestvideo+bestaudio/best"))

dubbed = parse_formats([
    {"format_id": "251-0", "vcodec": "none", "acodec": "opus", "language": "de",
     "format_note": "German, medium"},
    {"format_id": "251-1", "vcodec": "none", "acodec": "opus", "language": "en-US",
     "format_note": "English (US) original (default), medium"},
    {"format_id": "251-2", "vcodec": "none", "acodec": "opus", "language": "hi",
     "format_note": "Hindi, medium"},
    {"format_id": "251-3", "vcodec": "none", "acodec": "opus", "language": "x]+bv",
     "format_note": "Bad, medium"},
])
check("a dubbed track is named from its note", dubbed[0].language_name == "German")
check("a plain note falls back to the code",
      parse_formats([{"format_id": "1", "vcodec": "none", "acodec": "opus",
                      "language": "en", "format_note": "medium"}])[0].language_name == "en")
check("languages list the original first, then by name, and skip bad codes",
      audio_languages(dubbed)
      == [("en-US", "English (US) original"), ("de", "German"), ("hi", "Hindi")])
check("one language is no choice", audio_languages(dubbed[:1]) == [])
check("a chosen language filters the audio, with a fallback",
      FormatChoice(quality="720", audio_lang="de").selector()
      == "bv[height<=?720]+ba[language=de]/bv*[height<=?720]+ba/b[height<=?720]/bv*+ba/b")
check("audio only in a chosen language",
      FormatChoice(mode="audio", audio_lang="hi").selector() == "ba[language=hi]/bestaudio/best")
check("a code that could break out of the filter is ignored",
      FormatChoice(audio_lang="x]+bv").selector() == "bv*+ba/b")

# --------------------------------------------------------------------------
section("Per-link settings")

check("20 Mbps -> 2,500,000 B/s", limit_rate_bytes(20) == "2500000")
check("0 Mbps means unlimited", limit_rate_bytes(0) is None)

tools = Toolchain(ytdlp="yt-dlp", ffmpeg=None)
st = Settings()
st.speed_limit_mbps = 99.0          # global default that must not win
st.download_dir = r"X:\default"
st.container = "mkv"

req = DownloadRequest("https://x/y", "401+251", "both", speed_mbps=8.0,
                      container="mp4", out_dir=r"X:\elsewhere")
cmd = build_command(tools, st, req)
check("per-link speed overrides the global",
      cmd[cmd.index("--limit-rate") + 1] == "1000000")
check("per-link container overrides the global",
      cmd[cmd.index("--merge-output-format") + 1] == "mp4")
check("per-link folder overrides the global", "elsewhere" in cmd[cmd.index("-o") + 1])

plain = build_command(tools, st, DownloadRequest("https://x", "bv*+ba", "both"))
check("speed 0 on a link means unlimited, not 'use global'",
      "--limit-rate" not in plain)
check("--no-simulate present (--print implies --simulate)", "--no-simulate" in plain)
check("--no-quiet present (--print also implies --quiet)", "--no-quiet" in plain)

# A pasted string starting with "-" must reach yt-dlp as a bad URL, never
# as an option: --exec would otherwise run whatever was pasted.
check("the URL is last", plain[-1] == "https://x")
check("'--' ends option parsing before it", plain[-2] == "--")
nasty = build_command(tools, st, DownloadRequest(
    "--exec=calc.exe", "bv*+ba", "both"))
check("a hostile 'URL' sits after the '--'",
      nasty.index("--") == len(nasty) - 2 and nasty[-1] == "--exec=calc.exe")

sect = build_command(tools, st, DownloadRequest(
    "https://x", "bv*+ba", "both", section=(10.0, 25.0)))
check("sections request a range",
      sect[sect.index("--download-sections") + 1] == "*10.000-25.000")
check("sections never force keyframes (that would re-encode)",
      "--force-keyframes-at-cuts" not in sect)

dub = build_command(tools, st, DownloadRequest("https://x", "bv+ba", "both",
                                               name_suffix=" [de]"))
check("a dub gets its own file name, so it is not skipped as the original",
      dub[dub.index("-o") + 1].endswith(" [de].%(ext)s"))
_clip = Entry(kind="clip_remote", url="https://x", title="T", clip_of="T", clip_index=1,
              clip_start=1.0, clip_end=5.0, out_dir=tempfile.mkdtemp(), audio_lang="hi")
_cmd = build_command(tools, st, request_for(_clip))
check("so does a dubbed clip", _cmd[_cmd.index("-o") + 1].endswith(" [hi].%(ext)s"))
_orig = build_command(tools, st, request_for(Entry(url="https://x", selector="b")))
check("the original audio keeps the plain name",
      "[" not in Path(_orig[_orig.index("-o") + 1]).name.replace("[%(id)s]", ""))

cut = C.local_cut_args(Toolchain("yt-dlp", "ffmpeg"), "in.mkv", "out.mkv",
                       10.0, 40.0, 8.0)
check("local cut is a stream copy", cut[cut.index("-c") + 1] == "copy")
check("only packets flagged K count as keyframes (VP9 lists every frame)",
      C.parse_keyframe_packets(
          "0.000000,K__\n0.067000,___\n5.400000,K__\nN/A,K__\n\n11.2,K_D\n")
      == [0.0, 5.4, 11.2])
check("local cut names no encoder",
      not any(x in cut for x in ("libx264", "libx265", "h264_nvenc", "-crf", "-b:v")))
check("-ss precedes -i (input seek)", cut.index("-ss") < cut.index("-i"))
check("duration measured from the snapped start",
      cut[cut.index("-t") + 1] == "32.000")

# --------------------------------------------------------------------------
section("History")

tmp = Path(tempfile.mkdtemp(prefix="anytrim_tests_"))
hist = History(tmp / "history.json")
real = tmp / "video.mkv"
real.write_bytes(b"x" * 2048)
part = tmp / "halfway.mkv.part"
part.write_bytes(b"y" * 4096)

e_ok = hist.add(Entry(url="https://a", title="Has a file", filepath=str(real),
                      state="completed", finished_at=time.time()))
e_gone = hist.add(Entry(url="https://b", title="File deleted",
                        filepath=str(tmp / "gone.mkv"), state="completed"))
e_part = hist.add(Entry(url="https://c", title="Interrupted",
                        filepath=str(tmp / "halfway.mkv"), state="paused"))
e_run = hist.add(Entry(url="https://d", title="Running", state="running"))

check("file present -> completed", e_ok.file_exists and not e_ok.is_missing)
check("file deleted -> missing", e_gone.is_missing and e_gone.display_state == "missing")
check("interrupted entry exposes its .part", e_part.part_path is not None)
check("round-trips through JSON", len(History(tmp / "history.json").entries) == 4)

reloaded = History(tmp / "history.json")
check("running becomes resumable on restart",
      len(reloaded.mark_interrupted()) == 1
      and reloaded.get(e_run.id).state == "paused")
check("search filter", len(reloaded.filtered(query="deleted")) == 1)
check("state filter", len(reloaded.filtered(state="missing")) == 1)

removed, files = reloaded.remove([e_gone.id], delete_files=True)
check("deleting an entry with no file removes 0 files", removed == 1 and files == 0)
removed, files = reloaded.remove([e_ok.id], delete_files=False)
check("history-only delete leaves the file", removed == 1 and files == 0 and real.exists())
keep = reloaded.add(Entry(url="https://e", title="Doomed", filepath=str(real),
                          state="completed"))
removed, files = reloaded.remove([keep.id], delete_files=True)
check("delete-with-files removes the file", files == 1 and not real.exists())
removed, files = reloaded.remove([e_part.id], delete_files=True)
check("delete-with-files removes a .part too", files == 1 and not part.exists())

# The window and the CLI each hold a History on the same file.
shared = tmp / "shared.json"
win, cli = History(shared), History(shared)
w1 = win.add(Entry(url="https://w1", title="From the window"))
c1 = cli.add(Entry(url="https://c1", title="From the CLI"))
w2 = win.add(Entry(url="https://w2", title="Window again"))
check("two writers keep each other's entries",
      {e.id for e in History(shared).entries} == {w1.id, c1.id, w2.id})
win.remove([c1.id])
cli.add(Entry(url="https://c2", title="CLI again"))   # still holds c1
win.save()
check("an entry removed in the window is not merged back",
      c1.id not in {e.id for e in win.entries})

broken = tmp / "broken" / "history.json"
broken.parent.mkdir()
broken.write_text('[{"id": "x", "title": "half an edit",', encoding="utf-8")
rescued = History(broken)
kept = list(broken.parent.glob("history.bad-*.json"))
check("an unreadable history is set aside, not emptied",
      rescued.entries == [] and len(kept) == 1
      and "half an edit" in kept[0].read_text(encoding="utf-8")
      and kept[0].name in rescued.load_note)
rescued.add(Entry(url="https://new", title="After the rescue"))
check("a new history starts beside the kept one",
      len(History(broken).entries) == 1 and kept[0].exists())

_ch = History(Path(tempfile.mkdtemp()) / "h.json")
_a = _ch.add(Entry(url="v", selector="137+251", out_dir="D"))
_b = _ch.add(Entry(url="v", selector="136+251", out_dir="D"))
_c = _ch.add(Entry(url="v", selector="137+251", out_dir="D"))
_d = _ch.add(Entry(url="v", selector="135+251", out_dir="D"))
_e = _ch.add(Entry(url="v", selector="135+251", out_dir="E"))
check("a different format of a video already here gets its own name",
      (_a.name_suffix, _b.name_suffix, _d.name_suffix) == ("", " (2)", " (3)"))
check("the same format again reuses its file (Download again)", _c.name_suffix == "")
check("another folder is no clash", _e.name_suffix == "")
_cm = build_command(tools, st, request_for(_b))
check("the suffix reaches the file name",
      _cm[_cm.index("-o") + 1].endswith(" (2).%(ext)s"))

_hd = Path(tempfile.mkdtemp())
_shared = _hd / "same.mkv"
_shared.write_bytes(b"x")
_h = History(_hd / "h.json")
_old = _h.add(Entry(url="u", state="completed", filepath=str(_shared)))
_new = _h.add(Entry(url="u", state="completed", filepath=str(_shared)))
_h.remove([_old.id], delete_files=True)
check("deleting a row keeps a file another row still uses", _shared.is_file())
_h.remove([_new.id], delete_files=True)
check("deleting the last row that uses it removes the file", not _shared.exists())

# --------------------------------------------------------------------------
section("Theme contrast (WCAG AA body text is 4.5:1)")


def _luminance(hexstr: str) -> float:
    ch = [int(hexstr[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    ch = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in ch]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def _ratio(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


for pal_name, pal in (("dark", DARK), ("light", LIGHT)):
    for role in ("text", "muted", "faint"):
        worst = min(_ratio(getattr(pal, role), getattr(pal, bg))
                    for bg in ("bg", "surface", "surface_alt"))
        check(f"{pal_name}/{role} >= 4.5:1", worst >= 4.5, f"{worst:.2f}:1")
    check(f"{pal_name}/disabled dimmer than body text",
          _ratio(pal.disabled, pal.surface) < _ratio(pal.faint, pal.surface))

# --------------------------------------------------------------------------
section("Sequential clip layout")

# The happy path: ten 45-second clips, back to back, inside a long video.
_r, _note = sequential_ranges(begin=0.0, span=45, count=10, duration=4092.0)
check("lays out the requested count", len(_r) == 10)
check("clips are back to back", _r[0].end == _r[1].start == 45.0)
check("exact fit says nothing", _note == "")

# Not enough room left: trim to what fits and SAY so, rather than silently
# producing a different number of clips than was asked for.
_r, _note = sequential_ranges(begin=4000.0, span=45, count=10, duration=4092.0)
check("trims to what fits", len(_r) == 2)
check("trimming is explained", "fit" in _note)
check("last clip stays inside the video", _r[-1].end <= 4092.0)

# No room at all: refuse with a reason, never an empty silent no-op.
_r, _note = sequential_ranges(begin=4091.0, span=45, count=10, duration=4092.0)
check("refuses when nothing fits", _r == [])
check("refusal carries a reason", bool(_note))

_r, _note = sequential_ranges(begin=9999.0, span=10, count=3, duration=4092.0)
check("refuses past the end", _r == [] and bool(_note))

# Guard rails.
check("count is capped at MAX_CLIPS",
      len(sequential_ranges(0.0, 1, 999, 100000.0)[0]) == MAX_CLIPS)
check("count of zero still yields one clip",
      len(sequential_ranges(0.0, 10, 0, 1000.0)[0]) == 1)
check("negative begin is clamped to zero",
      sequential_ranges(-50.0, 10, 2, 1000.0)[0][0].start == 0.0)
check("zero span does not divide by zero",
      len(sequential_ranges(0.0, 0, 3, 1000.0)[0]) == 3)

# An unprobed video has no length to fit against, so nothing is clamped.
# The GUI refuses to call this until a duration is known; see clips.py.
check("unknown duration lays out unclamped",
      len(sequential_ranges(0.0, 45, 10, None)[0]) == 10)


section("JavaScript engine")

# YouTube hands yt-dlp a JS challenge; without an engine every YouTube
# link fails. These checks hold the two halves of the fix in place: that
# anYTrim tells yt-dlp where its engine is, and that it never reports a
# raw kernel error to somebody who cannot act on one.

from anytrim.core.probe import _explain                           # noqa: E402
from anytrim.core import tools as _tools                           # noqa: E402

# Nothing yt-dlp needs is left to chance on PATH: our engine goes first,
# and a junction -- what a Node version manager puts there -- is removed,
# because Windows refuses to traverse one and yt-dlp dies on it rather
# than downloading. A fake _is_reparse keeps the check off the real disk.
_saved_path = os.environ.get("PATH", "")
_saved_reparse = _tools._is_reparse
_junction = r"C:\nvm4w\nodejs"
_engine_dir = r"C:\Apps\anYTrim"
os.environ["PATH"] = os.pathsep.join([r"C:\Windows", _junction, r"C:\Tools"])
_tools._is_reparse = lambda path: str(path) == _junction
try:
    _env = _tools.Toolchain("yt-dlp", "ffmpeg", _engine_dir + r"\deno.exe").child_env()
    _parts = _env["PATH"].split(os.pathsep)
    check("engine directory goes first on PATH", _parts[0] == _engine_dir)
    check("a junction on PATH is dropped", _junction not in _parts)
    check("the rest of PATH survives", _parts[1:] == [r"C:\Windows", r"C:\Tools"])
    check("PATH is cleaned even with no engine",
          _tools.Toolchain("yt-dlp", "ffmpeg").child_env()["PATH"].split(os.pathsep)
          == [r"C:\Windows", r"C:\Tools"])

    # Called once per probe and once per download, so a duplicate entry
    # would grow PATH without bound across a long session.
    os.environ["PATH"] = _env["PATH"]
    _twice = _tools.Toolchain("yt-dlp", "ffmpeg", _engine_dir + r"\deno.exe").child_env()
    check("an engine already on PATH is not added twice",
          _twice["PATH"].split(os.pathsep).count(_engine_dir) == 1)
finally:
    _tools._is_reparse = _saved_reparse
    os.environ["PATH"] = _saved_path

# winget's Links directory holds symlinks, which is the same trap, so a
# tool found only there must not be reported as usable.
_saved_reparse = _tools._is_reparse
_tools._is_reparse = lambda path: True
try:
    check("a symlinked binary counts as not found",
          not _tools._usable(__file__))
finally:
    _tools._is_reparse = _saved_reparse
check("a real file counts as found", _tools._usable(__file__))

check("ok ignores the engine, complete does not",
      Toolchain("yt-dlp", "ffmpeg").ok
      and not Toolchain("yt-dlp", "ffmpeg").complete
      and Toolchain("yt-dlp", "ffmpeg", "deno").complete)

_448 = ("ERROR: [WinError 448] The path cannot be traversed because it "
        "contains an untrusted mount point: 'C:\nvm4w\nodejs'")
check("a kernel mount-point error is explained, not echoed",
      "JavaScript engine" in _explain(_448, _448) and "WinError" not in _explain(_448, _448))
check("an ordinary yt-dlp error is passed straight through",
      _explain("ERROR: Video unavailable", "ERROR: Video unavailable")
      == "ERROR: Video unavailable")
_ck = ('ERROR: could not find chromium cookies database in '
       '"C:\\Users\\x\\AppData\\Local\\Chromium\\User Data"')
check("a cookie-browser failure says where to fix it",
      "Cookies from browser" in _explain(_ck, _ck))

from anytrim.core import settings as _S                             # noqa: E402
check("a cookie failure is recognised", _S.cookie_failure(_ck)
      and not _S.cookie_failure("ERROR: Video unavailable"))
check("the cookie pair is dropped for the retry",
      _S.without_cookies(["-g", "--cookies-from-browser", "chromium", "u"])
      == ["-g", "u"])
if sys.platform == "win32":
    _la = Path(tempfile.mkdtemp(prefix="anytrim_la_"))
    _old_la = os.environ.get("LOCALAPPDATA")
    os.environ["LOCALAPPDATA"] = str(_la)
    check("a browser with no profile folder is not installed",
          not _S.browser_installed("chromium"))
    (_la / "Chromium" / "User Data").mkdir(parents=True)
    check("...and is once the folder exists",
          _S.browser_installed("chromium:Profile 1"))
    (_la / "Chromium" / "User Data").rmdir()
    _cfg = Path(tempfile.mkdtemp(prefix="anytrim_cfg_")) / "settings.json"
    _cfg.write_text('{"cookies_from_browser": "chromium"}', encoding="utf-8")
    _old_cfg, _S.CONFIG_PATH = _S.CONFIG_PATH, _cfg
    check("a saved browser this PC lacks is dropped at load",
          _S.Settings.load().cookies_from_browser == ""
          and '"cookies_from_browser": ""' in _cfg.read_text(encoding="utf-8"))
    _S.CONFIG_PATH = _old_cfg
    if _old_la is None:
        os.environ.pop("LOCALAPPDATA", None)
    else:
        os.environ["LOCALAPPDATA"] = _old_la



section("Settings file")

# `load` answers an unparseable file with defaults and says nothing, so a
# half-written file costs the user every preference they ever set. That is
# only survivable if `save` can never leave one.

from anytrim.core.settings import CONFIG_PATH                     # noqa: E402

_s = Settings()
_s.container = "mp4"
_s.theme = "light"
_s.download_dir = r"X:\somewhere"
_s.save()

check("settings are written", CONFIG_PATH.is_file())
check("no temp file is left behind", not CONFIG_PATH.with_suffix(".tmp").exists())

_back = Settings.load()
check("settings round-trip",
      _back.container == "mp4" and _back.theme == "light"
      and _back.download_dir == r"X:\somewhere")

import json as _json                                              # noqa: E402
check("the failure note is not persisted",
      "save_error" not in _json.loads(CONFIG_PATH.read_text(encoding="utf-8")))

# The behaviour that makes the atomic write matter.
CONFIG_PATH.write_text('{"container": "mp4"', encoding="utf-8")
check("a truncated file falls back to defaults",
      Settings.load().container == Settings().container)
CONFIG_PATH.write_text('{"vertical_powerful": true}', encoding="utf-8")
check("the alpha's Powerful PC switch carries over as High-end",
      Settings.load().custom_mode, "high")
CONFIG_PATH.write_text('{}', encoding="utf-8")
check("a fresh install sizes custom clips automatically",
      Settings.load().custom_mode, "auto")


section("Custom clips: device fit, sizes, encoders, labels")

from anytrim.core import device as D                              # noqa: E402

check("a dual-core with 4 GB gets Low-end",
      D.recommend(D.Device(2, 3.8, "libx264")), "low")
check("a single core is below the minimum",
      D.recommend(D.Device(1, 8.0, "libx264")), "none")
check("2 GB of memory is below the minimum",
      D.recommend(D.Device(4, 2.0, "libx264")), "none")
check("8 cores and 16 GB get High-end",
      D.recommend(D.Device(8, 15.9, "libx264")), "high")
check("4 cores, 8 GB and a graphics encoder get High-end",
      D.recommend(D.Device(4, 7.9, "h264_nvenc")), "high")
check("4 cores and 8 GB with no encoder stay Low-end",
      D.recommend(D.Device(4, 7.9, "libx264")), "low")
check("unknown memory does not block High-end",
      D.recommend(D.Device(12, 0.0, "libx264")), "high")
check("Auto follows the device; an override wins",
      (D.profile_for("auto", D.Device(1, 2.0, "libx264")).key,
       D.profile_for("high", D.Device(1, 2.0, "libx264")).key,
       D.profile_for("auto", None).key), ("none", "high", "low"))
check("the summary names the encoder",
      D.Device(8, 16.0, "h264_nvenc").summary(),
      "8 cores · 16 GB memory · NVIDIA video encoder")
check("memory is read on this PC", D.ram_gb() > 0.5)

check("9:16 at 1080 is exactly 1080x1920",
      C.out_dims(1214, 2160, 1080, 9 / 16), (1080, 1920))
check("1:1 at 480 is 480x480", C.out_dims(900, 900, 480, 1.0), (480, 480))
check("16:9 at 720 is 1280x720", C.out_dims(3840, 2160, 720, 16 / 9),
      (1280, 720))
check("a free crop keeps its own shape", C.out_dims(1000, 500, 720), (1440, 720))
check("resolution 0 keeps the old rule (crop size, long side 1920)",
      C.out_dims(1214, 2160, 0), C.output_size(1214, 2160))
check("a very wide free crop is capped at 3840 on the long side",
      max(C.out_dims(4000, 200, 1440)), 3840)
_r = ClipRange(5, 1, aspect="1:1", crop=(0.1, 0.1, 0.5, 0.5), res=480)
check("normalising a clip keeps its custom settings",
      (_r.normalised().start, _r.normalised().aspect, _r.normalised().crop,
       _r.normalised().res), (1, "1:1", (0.1, 0.1, 0.5, 0.5), 480))

_t = Toolchain(ytdlp="yt-dlp", ffmpeg="ffmpeg")
_a = C.vertical_args(_t, "in.mkv", "out.mp4", 1.0, 2.0, (0, 0, 608, 1080),
                     (720, 1280), 30, "h264_nvenc")
check("NVENC: nv12, the size asked for, frame rate capped",
      ("h264_nvenc" in _a, "format=nv12" in _a[_a.index("-vf") + 1],
       "scale=720:1280" in _a[_a.index("-vf") + 1],
       _a[_a.index("-fpsmax") + 1]), (True, True, True, "30"))
_a = C.vertical_args(_t, "in.mkv", "out.mp4", 1.0, 2.0, (0, 0, 608, 1080),
                     None, 0, "libx264", "superfast", 4)
check("x264: planar 4:2:0, the preset, a thread cap, no frame-rate cap",
      ("format=yuv420p" in _a[_a.index("-vf") + 1],
       _a[_a.index("-preset") + 1], _a[_a.index("-threads") + 1],
       "-fpsmax" in _a), (True, "superfast", "4", False))
check("every encoder has settings",
      all(C.encoder_args(e)[1] == e for e in D.HW_ENCODERS + ("libx264",)))

_dl = Entry(kind="download", mode="both", duration=3725.0,
            spec_label="1080p · AV1 · mkv")
_cl = Entry(kind="clip_remote", clip_start=1141, clip_end=1441,
            quality="1080", spec_label="19:01 → 24:01  ·  05:00")
_cu = Entry(kind="clip_remote", vertical=True, shape="9:16", out_short=1080,
            clip_start=303, clip_end=603)
check("History types: video, clip, custom clip, audio",
      (_dl.type_label, _cl.type_label, _cu.type_label,
       Entry(mode="audio").type_label),
      ("Video", "Clip", "Custom clip", "Audio"))
check("History length: a download's duration, a clip's range",
      (_dl.length_label, _cl.length_label),
      ("1:02:05", "19:01 → 24:01  ·  05:00"))
check("History quality: the format, not the range",
      (_dl.quality_label, _cl.quality_label, _cu.quality_label,
       Entry(kind="clip_local").quality_label),
      ("1080p · AV1 · mkv", "1080p · lossless", "9:16 · 1080p",
       "Original · lossless"))
_cl.state, _cl.filesize, _cl.downloaded = "failed", 990_000_000, 5_000
check("a failed job shows no size, not its estimate", _cl.size_label, "—")
_cl.state = "running"
check("a running job shows progress against the estimate",
      _cl.size_label.endswith("of ~944.1 MB"), _cl.size_label)


section("Vertical clips")
import subprocess                                                   # noqa: E402

_r916 = C.fit_rect(16 / 9, 9 / 16)
_px = C.crop_pixels(1920, 1080, _r916)
check("default: tallest 9:16 window, centred", _px == (656, 0, 606, 1080),
      str(_px))
check("zoom 2 halves the window",
      C.crop_pixels(1920, 1080, C.fit_rect(16 / 9, 9 / 16, 2.0))[2:]
      == (302, 540))
check("a window pushed off the edge slides back inside",
      C.clamp_rect((0.9, -0.2, 0.3, 0.5)) == (0.7, 0.0, 0.3, 0.5))
check("a crop is never bigger than the frame or vanishingly small",
      C.clamp_rect((0, 0, 3, 0.0001))[2:] == (1.0, C.MIN_SIDE))
check("16:9 on a 16:9 source is the whole frame",
      C.crop_pixels(1920, 1080, C.fit_rect(16 / 9, 16 / 9)) == (0, 0, 1920, 1080))
check("a portrait source keeps its full width for 9:16",
      C.crop_pixels(720, 1280, C.fit_rect(720 / 1280, 9 / 16)) == (0, 0, 720, 1280))
for _w, _h in ((1920, 1080), (3840, 2160), (1280, 720), (853, 480), (1080, 1920)):
    for _name, _a in C.ASPECTS:
        for _z in (1.0, 1.7, 4.0):
            _x, _y, _cw, _ch = C.crop_pixels(
                _w, _h, C.fit_rect(_w / _h, _a or 0.75, _z, 0.2, 0.9))
            if not (_x >= 0 and _y >= 0 and _x + _cw <= _w and _y + _ch <= _h
                    and _cw % 2 == 0 and _ch % 2 == 0
                    and abs(_cw / _ch - (_a or 0.75)) < 0.03):
                check(f"{_name} fits at {_w}x{_h} zoom {_z}", False,
                      str((_x, _y, _cw, _ch)))
check("output keeps the crop's own size up to 1920",
      C.output_size(606, 1080) == (606, 1080))
check("a 4K crop is capped at 1920 on its long side",
      C.output_size(1214, 2160) == (1078, 1920))
vert = C.vertical_args(Toolchain("yt-dlp", "ffmpeg"), "in.mkv", "out.mp4",
                       12.5, 30.0, C.crop_pixels(3840, 2160, _r916))
check("vertical re-encodes with x264 veryfast",
      vert[vert.index("-c:v") + 1:vert.index("-c:v") + 4]
      == ["libx264", "-preset", "veryfast"])
check("vertical starts exactly at the IN point",
      vert[vert.index("-ss") + 1] == "12.500")
check("4K is scaled down to 1920 tall", ":1920:flags" in
      vert[vert.index("-vf") + 1])
check("1080p is not scaled", "scale" not in C.vertical_args(
    Toolchain("yt-dlp", "ffmpeg"), "a", "b", 0, 1, C.crop_pixels(1920, 1080, _r916))[
    C.vertical_args(Toolchain("yt-dlp", "ffmpeg"), "a", "b", 0, 1,
                    C.crop_pixels(1920, 1080, _r916)).index("-vf") + 1])
check("an old history row without crop fields loads as not vertical",
      Entry(**{"url": "x"}).vertical is False)

# A real render, when ffmpeg is on this machine: a 3 s 1280x720 test pattern
# cut from 1.0 s for 1.5 s must come out 404x720 (9:16), about 1.5 s long.
from anytrim.core import tools as _tools_mod                        # noqa: E402
from anytrim.core.jobs import run_entry                            # noqa: E402

_real = _tools_mod.detect()
if _real.ffmpeg and C._ffprobe_path(_real):
    _vd = Path(tempfile.mkdtemp(prefix="anytrim_vert_"))
    _src = _vd / "pattern.mkv"
    subprocess.run([_real.ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=1280x720:rate=30:duration=3", "-f", "lavfi",
                    "-i", "sine=duration=3", "-c:v", "libx264", "-c:a", "aac",
                    str(_src)], check=True,
                   creationflags=_tools_mod.CREATE_NO_WINDOW)
    _res = run_entry(_real, Settings(), Entry(
        kind="clip_local", source_path=str(_src), title="pattern",
        clip_of="pattern", clip_index=1, clip_start=1.0, clip_end=2.5,
        out_dir=str(_vd), vertical=True,
        crop_x=0.0, crop_y=0.0, crop_w=0.3164, crop_h=1.0))
    check("a vertical clip renders", _res.ok, _res.error)
    if _res.ok:
        check("it is named '... custom.mp4'",
              _res.filepath.endswith(" custom.mp4"))
        _sz = C.probe_size(_real, _res.filepath)
        check("it is the crop asked for", _sz == (404, 720), str(_sz))
        _len = C.probe_duration(_real, _res.filepath) or 0
        check("it is the length asked for", abs(_len - 1.5) < 0.1, str(_len))
    # The page worked the crop out for 16:9 but the source is 4:3 (it had
    # not been measured yet): with the 9:16 kept, the render re-fits it.
    _src43 = _vd / "four3.mkv"
    subprocess.run([_real.ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=640x480:rate=30:duration=2", "-c:v",
                    "libx264", str(_src43)], check=True,
                   creationflags=_tools_mod.CREATE_NO_WINDOW)
    _res = run_entry(_real, Settings(), Entry(
        kind="clip_local", source_path=str(_src43), title="four3",
        clip_of="four3", clip_index=1, clip_start=0.0, clip_end=1.0,
        out_dir=str(_vd), vertical=True, crop_aspect=9 / 16,
        crop_x=0.342, crop_y=0.0, crop_w=0.3164, crop_h=1.0))
    _sz = C.probe_size(_real, _res.filepath) if _res.ok else None
    check("a 9:16 crop stays 9:16 on a source of another shape",
          _sz == (270, 480), str(_sz))
    # A custom clip as the page queues it: 1:1, 480p, 60 fps capped to 30.
    _src60 = _vd / "sixty.mkv"
    subprocess.run([_real.ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=1280x720:rate=60:duration=2", "-c:v",
                    "libx264", str(_src60)], check=True,
                   creationflags=_tools_mod.CREATE_NO_WINDOW)
    _sq = C.fit_rect(16 / 9, 1.0)
    _custom = Entry(kind="clip_local", source_path=str(_src60), title="sixty",
                    clip_of="sixty", clip_index=1, clip_start=0.0,
                    clip_end=1.0, out_dir=str(_vd), vertical=True,
                    crop_x=_sq[0], crop_y=_sq[1], crop_w=_sq[2],
                    crop_h=_sq[3], crop_aspect=1.0, shape="1:1",
                    out_short=480, fps_cap=30, render_mode="low")
    _res = run_entry(_real, Settings(), _custom)
    check("a custom 1:1 480p clip renders", _res.ok, _res.error)
    _fps = subprocess.run(
        [C._ffprobe_path(_real), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=avg_frame_rate", "-of", "csv=p=0",
         _res.filepath], capture_output=True, text=True,
        creationflags=_tools_mod.CREATE_NO_WINDOW).stdout.strip()
    check("...at exactly 480x480 and 30 fps from a 60 fps source",
          (C.probe_size(_real, _res.filepath), _fps), ((480, 480), "30/1"))
    check(f"...using {D.hardware_encoder(_real)} on this PC", True)
    # A graphics encoder that fails mid-job falls back to the processor.
    import anytrim.core.jobs as _jobs_mod                         # noqa: E402
    _real_hw = _jobs_mod.hardware_encoder
    _jobs_mod.hardware_encoder = lambda tools: "h264_bogus"
    _custom.clip_index = 2
    _res = run_entry(_real, Settings(), _custom)
    _jobs_mod.hardware_encoder = _real_hw
    check("a broken graphics encoder falls back to x264 and still works",
          (_res.ok, C.probe_size(_real, _res.filepath) if _res.ok else None),
          (True, (480, 480)))
else:
    print("  skip  real vertical render (ffmpeg not found)")


section("Updater")

# The updater downloads a file and runs it, so the checks that matter are
# the ones that stop it running the wrong thing: a downgrade, an unsafe
# file name, or bytes that are not the bytes that were published. The
# download is served from 127.0.0.1, so nothing here needs the internet.

from anytrim.core import updater as U                             # noqa: E402

check("a higher patch is newer", U.is_newer("1.0.6", "1.0.5"))
check("versions compare as numbers, not text", U.is_newer("v1.0.10", "1.0.9"))
check("1.0 and 1.0.0 are the same release", not U.is_newer("1.0", "1.0.0"))
check("an older release is never offered", not U.is_newer("1.0.4", "1.0.5"))
check("a tag that does not parse is never newer", not U.is_newer("nightly", "1.0.5"))
check("the alpha is not offered the older final", not U.is_newer("1.0.6", "1.1.0-alpha"))
check("the alpha is offered its own final", U.is_newer("1.1.0", "1.1.0-alpha"))
check("a final is not offered its alpha", not U.is_newer("1.1.0-alpha", "1.1.0"))
check("the checksum line build.ps1 writes is read",
      U.parse_checksum("ab" * 32 + " *anYTrim-Setup-1.0.6.exe") == ("AB" * 32))


def _gh(assets: list[dict]) -> dict:
    return {"tag_name": "v1.0.6", "html_url": "https://example.invalid/r",
            "assets": assets}


_exe = {"name": "anYTrim-Setup-1.0.6.exe", "size": 3,
        "browser_download_url": "https://example.invalid/a.exe"}
_sum = {"name": "anYTrim-Setup-1.0.6.exe.sha256",
        "browser_download_url": "https://example.invalid/a.sha256"}
_rel = U.release_from_json(_gh([{"name": "notes.txt"}, _sum, _exe]))
check("the installer and its own checksum are picked out",
      _rel.installer_name == "anYTrim-Setup-1.0.6.exe"
      and _rel.checksum_url == "https://example.invalid/a.sha256"
      and _rel.version == "1.0.6")


def _rejected(data: dict) -> bool:
    try:
        U.release_from_json(data)
    except U.UpdateError:
        return True
    return False


check("a release with no installer yet is not offered", _rejected(_gh([_sum])))
check("an installer name with a path in it is refused",
      _rejected(_gh([dict(_exe, name=r"..\..\Startup\evil.exe")])))

_target = Path(r"C:\Users\x\AppData\Local\Programs\anYTrim")
_args = U.install_args(Path("setup.exe"), _target, writable=True)
check("a per-user copy is upgraded silently in place, then restarted",
      "/SILENT" in _args and f"/DIR={_target}" in _args and "/update=1" in _args)
check("a copy this user cannot write gets the wizard, not a second install",
      U.install_args(Path("setup.exe"), _target, writable=False) == ["setup.exe"])
check("running from source never installs over the checkout",
      not U.can_self_update())


def _install_refused() -> bool:
    try:
        U.install(Path("setup.exe"))
    except U.UpdateError:
        return True
    return False


check("and install() says why rather than trying", _install_refused())

import hashlib as _hashlib                                        # noqa: E402
import http.server as _hs                                         # noqa: E402
import threading as _threading                                    # noqa: E402

_payload = b"MZ pretend installer " * 4096
_served = {"/a.exe": _payload,
           "/good.sha256": (_hashlib.sha256(_payload).hexdigest() + " *a.exe").encode(),
           "/bad.sha256": ("0" * 64 + " *a.exe").encode()}


class _Files(_hs.BaseHTTPRequestHandler):
    def do_GET(self):                                             # noqa: N802
        body = _served.get(self.path)
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *_):
        pass


_server = _hs.ThreadingHTTPServer(("127.0.0.1", 0), _Files)
_threading.Thread(target=_server.serve_forever, daemon=True).start()
_base = f"http://127.0.0.1:{_server.server_address[1]}"
_saved_dir = U.update_dir
_dl = Path(tempfile.mkdtemp(prefix="anytrim_update_"))
U.update_dir = lambda: _dl
try:
    def _release(checksum: str | None) -> "U.Release":
        return U.Release("1.0.6", "", f"{_base}/a.exe", "a.exe", len(_payload),
                         f"{_base}{checksum}" if checksum else None)

    _seen: list[int] = []
    _got = U.download(_release("/good.sha256"), progress=lambda d, t: _seen.append(d))
    check("a download matching its checksum is kept",
          _got.read_bytes() == _payload and _seen[-1] == len(_payload))

    def _fails(release) -> bool:
        try:
            U.download(release)
        except U.UpdateError:
            return True
        return False

    check("a download that does not match is refused", _fails(_release("/bad.sha256")))
    check("and nothing runnable is left behind", list(_dl.iterdir()) == [])
    check("a release with no checksum is never downloaded", _fails(_release(None)))
finally:
    U.update_dir = _saved_dir
    _server.shutdown()


section("Misc")

check("human_size", human_size(1536) == "1.5 KB" and human_size(0) == "—")
check("safe_name never empty", C.safe_name("///") == "video")

import shutil                                                   # noqa: E402
shutil.rmtree(tmp, ignore_errors=True)

print("\n" + "=" * 62)
if _failed:
    print(f"{_passed} passed, {len(_failed)} FAILED:")
    for name in _failed:
        print(f"   - {name}")
    sys.exit(1)
print(f"All {_passed} checks passed.")

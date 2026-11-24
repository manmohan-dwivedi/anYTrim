# Contributing to anYTrim

Thanks for looking. This document covers how to get a working checkout, how
the code is arranged, and the few rules that are not negotiable.

By taking part you agree to follow the
[code of conduct](CODE_OF_CONDUCT.md). It is short, and it amounts to: be
straightforward about the code and kind about the person.

---

## Getting set up

You need **Windows 10 or 11**, **Python 3.12+**, and git.

```powershell
git clone https://github.com/manmohan-dwivedi/anYTrim.git
cd anytrim
powershell -ExecutionPolicy Bypass -File setup.ps1
```

`setup.ps1` creates `.venv`, installs PySide6, and installs `yt-dlp` and
`ffmpeg` via winget if they are missing. It is safe to re-run.

Run it:

```powershell
.venv\Scripts\pythonw.exe -m anytrim          # the window
.venv\Scripts\python.exe  -m anytrim info     # the CLI
```

Use `python.exe` (not `pythonw.exe`) while developing — `pythonw` has no
console, so tracebacks vanish.

Run the tests:

```powershell
.venv\Scripts\python.exe tests\test_core.py
```

They need no network, no GUI and no media files, and finish in a second or
two. Please keep them that way.

---

## How the code is arranged

```
anytrim/
├─ about.py      Project identity: name, version, links. One place to edit.
├─ cli.py        The automation surface. Everything the GUI does, headless.
├─ core/         Pure logic. NO Qt imports, ever.
└─ ui/           Qt. Pages under ui/pages/, one per screen.
   └─ assets/    Icon and mark. Generated, not hand-drawn — see below.

assets/brand/    The generators for everything visual outside the app.
installer/       Inno Setup script + the yt-dlp / FFmpeg fetcher.
packaging/       The one-line PyInstaller entry script.
```

### Brand art and screenshots are generated

Nothing in `anytrim/ui/assets/` or `docs/images/` is edited by hand:

```powershell
.venv\Scripts\python.exe assets\brand\make_brand.py        # icon, logo, banner
.venv\Scripts\python.exe assets\brand\make_screenshots.py  # docs/images/*.png
```

The screenshot script builds the real window and fills it with **synthetic**
data, redirecting `%APPDATA%` to a temporary folder and stubbing out the job
scheduler first. That means documentation never shows a real video, channel
or URL, your own history is untouched, and a UI change can be re-documented
in one command. If you change a page's layout, re-run it and commit the new
images with your pull request.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains why each piece exists
and how a download actually flows through the system. Read it before a
non-trivial change; it will save you time.

### The one structural rule

**`anytrim/core/` must never import Qt.**

That separation is what lets the CLI, the tests and any future automation
drive the real pipeline with no display attached. If you find yourself
wanting a `QObject` in `core/`, the logic belongs in `core/` and the signals
belong in `ui/`.

`anytrim/core/jobs.py` is the seam: both the GUI queue and the CLI hand it an
`Entry` and get a `DownloadResult` back.

---

## Rules that are not negotiable

### 1. Clips are never re-encoded

Every clip is a stream copy. Concretely, that means:

- no encoder is ever named in an ffmpeg clip command (`-c copy` only), and
- yt-dlp is never given `--force-keyframes-at-cuts`, which re-encodes the
  cut edges.

If a change would make a clip go through an encoder, it needs a very good
reason, an explicit opt-in, and honest wording in the UI. "Frame-accurate
clipping" is not a reason to silently re-encode — the trade-off is
[documented](docs/LIMITATIONS.md#the-keyframe-constraint) and users are
told about it.

### 2. Be honest in the interface

If something is approximate, say so. The clips page shows the *real* start
time after keyframe snapping rather than the one the user typed. The delete
dialog says exactly what is on disk. Keep that standard.

### 3. Do not delete user data without asking

History entries, settings, downloaded files. The uninstaller asks. The
delete dialog asks. Anything new that removes data asks too.

---

## Style

- Four spaces, ~79 column soft limit, type hints on function signatures.
- Comments explain **why**, not what. A comment that restates the code is
  noise; a comment that records a non-obvious reason is the most valuable
  thing in the file.
- Docstrings on modules and on anything whose purpose is not obvious from
  its name.

Real examples of the kind of comment worth writing, all from this codebase:

```python
# --print implies BOTH --quiet and --simulate in yt-dlp. Without
# --no-simulate nothing downloads, and --quiet swallows the ffmpeg status
# output that a --download-sections cut reports through.

# NOT self.start: QThread.start() is the method that launches the thread,
# and assigning a float over it makes player.start() raise
# "'float' object is not callable".

# The stem is literal text inside a yt-dlp output template, so a '%' in the
# video title would be read as a field placeholder and break the download.
```

Each one records something that cost real debugging time. That is the bar.

---

## Things worth knowing before you debug

A short list of traps already paid for, so you do not pay again:

| Trap | What happens |
|---|---|
| `yt-dlp.exe` is a PyInstaller one-file build | `terminate()` kills the bootloader, not the download. Use a process-tree kill. |
| `--print` implies `--quiet --simulate` | Nothing downloads, and progress and errors are silent. |
| `-ss` after `-i` with `-c copy` | Clip opens on frozen or black frames. `-ss` goes before `-i`. |
| `Test-Path` with `[brackets]` in a path | Treated as a wildcard; a real file reports as missing. Use `-LiteralPath`. |
| Fixed-width Qt buttons | A longer caption ("Resume", "Unmute") gets clipped. Size from `sizeHint()`. |
| Widgets inside a `QScrollArea` | No background rule means Qt's default — invisible on dark, black bands on light. |

---

## Submitting a change

1. Branch from `main`.
2. Keep the change focused. One concern per pull request.
3. Run the tests — **both** files:

   ```powershell
   .venv\Scripts\python.exe tests\test_core.py
   .venv\Scripts\python.exe tests\test_windows.py
   ```

   `test_core.py` never imports Qt, which is what keeps it honest and
   instant. `test_windows.py` builds real widgets offscreen and spawns a
   second process, so it is slower. Add a test if you fixed a bug — one
   that would have caught it is worth more than the fix.
4. Update `docs/USER-GUIDE.md` if behaviour the user sees has changed.
5. Open the pull request and fill in the template.

No CLA, no style bot, no squash policy. Clear commits and a readable diff
are enough.

### Good first contributions

- A `--every <seconds> --count <n>` flag on `anytrim clip`, mirroring the
  GUI's sequential generator.
- Queue persistence across restarts (history already survives; the queue
  does not).
- Linux and macOS support. Most of `core/` is portable already; the Windows
  specifics are concentrated in `core/tools.py` and the process-tree kill in
  `core/downloader.py`.
- Better playlist handling: per-video format probing in the background
  rather than only on demand.

---

## Reporting problems

Open an issue with the output of `anytrim info` and the exact error text.
Check `winget upgrade yt-dlp.yt-dlp` first — YouTube changes often, and a
stale yt-dlp is behind most download failures.

### Reporting conduct, not bugs

Behaviour is reported privately, never in an issue. The route and what
happens afterwards are in
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md#reporting).

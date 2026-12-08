# Architecture

What anYTrim is made of, what it delegates, and why it is put together this
way. Read this before a non-trivial change.

---

## The short version

anYTrim is a **front end**. It finds nothing, downloads nothing and encodes
nothing itself. Two external programs do the work:

| Tool | Does | Licence |
|---|---|---|
| **yt-dlp** | Resolves a URL to streams, downloads, resumes | Unlicense |
| **FFmpeg** | Merges, converts audio, cuts clips, renders previews | LGPL/GPL |

anYTrim contributes the parts those tools deliberately leave out: presenting
the choices, managing a queue, keeping a history, and a timeline for
clipping.

### Why subprocesses rather than libraries

yt-dlp ships as a Python package and could be imported. It is driven as a
subprocess on purpose:

- **Updates decouple.** YouTube changes constantly and yt-dlp ships fixes
  weekly. `winget upgrade yt-dlp.yt-dlp` benefits anYTrim immediately, with
  no release here and no version pin to fight.
- **Failures stay contained.** A wedged extractor or a segfaulting decoder
  takes down a child process, not the window with the user's queue in it.
- **The command is inspectable.** The exact `-f` selector is shown in the
  UI and printed by `--dry-run`. Users can reproduce any download by hand.

The cost is parsing: progress has to be read out of another program's
output. That is handled in `core/downloader.py`, and it is the single
fiddliest part of the codebase.

---

## Layering

```
          ┌──────────────────────────────┐
          │           ui/                │   Qt. Pages, timeline, preview,
          │   pages/ · timeline · theme  │   queue scheduling, dialogs.
          └───────────────┬──────────────┘
                          │  Entry ──► DownloadResult
          ┌───────────────┴──────────────┐
          │          core/jobs.py        │   The one execution seam.
          └───────────────┬──────────────┘
          ┌───────────────┴──────────────┐
          │            core/             │   No Qt. Pure logic.
          │  tools probe formats clips   │
          │  downloader history settings │
          └───────────────┬──────────────┘
                          │  subprocess
                 ┌────────┴────────┐
                 │ yt-dlp · ffmpeg │
                 └─────────────────┘

          cli.py ─────────► core/jobs.py   (same seam, no Qt involved)
```

**`core/` never imports Qt.** That is what makes `cli.py`, the tests and any
future automation able to drive the real pipeline headlessly. Both the GUI
queue and the CLI call `core.jobs.run_entry()` with the same `Entry` object
and get the same `DownloadResult` back.

---

## The data model

Everything that happens is an **`Entry`** (`core/history.py`) — a single
flat record that serves four roles at once:

- what the user asked for (URL, format selector, speed cap, destination),
- what the queue is currently doing with it (`state`),
- what came out (filepath, size, error),
- and the permanent history row.

One record rather than three parallel ones is a deliberate choice: the
queue and the history page are two views of the same list, so they cannot
drift apart. Deleting a history row cancels its queue job because they are
literally the same object.

`Entry.kind` decides how it runs:

| kind | Executed by | Notes |
|---|---|---|
| `download` | yt-dlp | the ordinary case |
| `clip_remote` | yt-dlp `--download-sections` | fetches only that range |
| `clip_local` | ffmpeg `-c copy` | cuts a file already on disk |

History persists to `%APPDATA%\anYTrim\history.json`, written atomically
(temp file then `os.replace`) so a crash mid-write cannot truncate it.

---

## Module map

### `core/`

| Module | Responsibility |
|---|---|
| `tools.py` | Finds `yt-dlp` and `ffmpeg`: beside the app, on PATH, then winget's shim and package directories. |
| `settings.py` | Persisted defaults. Mbps→bytes conversion for rate limiting lives here. |
| `probe.py` | `yt-dlp -J` → `MediaInfo`. Also flat playlist listing. |
| `formats.py` | Normalises yt-dlp's inconsistent format dicts into typed rows; ranking; builds `-f` and `-S`. |
| `downloader.py` | Runs yt-dlp and ffmpeg, parses progress, kills process trees. |
| `clips.py` | Clip ranges, timestamp parsing, keyframe discovery, folder naming, the lossless cut command, and the crop, output-size and encode commands for custom clips. |
| `device.py` | Measures the PC (cores, memory, a working graphics encoder) and picks the custom-clip profile: batch size, resolution, frame-rate cap, source quality. |
| `history.py` | The `Entry` record and the persistent store. |
| `jobs.py` | `Entry` → execution. The GUI/CLI seam. |

### `ui/`

| Module | Responsibility |
|---|---|
| `main_window.py` | Shell, navigation, app-level wiring. Deliberately thin. |
| `theme.py` | Two palettes and one stylesheet. Contrast ratios are tested. |
| `timeline.py` | The multi-lane clip timeline. Custom painting and hit testing. |
| `cropview.py` | A painted video frame with a draggable, resizable crop window, or only the cropped result. |
| `preview.py` | ffmpeg-backed video frames and PCM audio into `QAudioSink`. |
| `jobs.py` | Queue scheduling, concurrency, pause/resume, live speed changes. |
| `workers.py` | Background `QThread`s for metadata fetching. |
| `resources.py` | Finds the bundled icon and mark, frozen or not. |
| `instance.py` | One running copy, and the socket a second launch arrives on. |
| `pages/` | One module per screen. `vertical.py` subclasses the Clips page and adds only the crop; the Clips tab's Mode switch flips between the two and hands the loaded video across (`ClipsPage.adopt`). |

---

## How a download actually runs

1. **Probe.** `yt-dlp -J <url>` returns every stream. `formats.parse_formats`
   turns that into `Fmt` rows and drops storyboards.
2. **Choose.** The user picks rows, or a preset. `FormatChoice` produces a
   `-f` selector (hard constraints) and a `-S` sort (preferences).
3. **Queue.** An `Entry` is created and written to history. `JobManager`
   starts it when a slot is free (3 at a time by default).
4. **Run.** `core.jobs.run_entry` → `run_download` spawns yt-dlp with
   `--progress-template`, which emits one machine-readable line per tick
   instead of a human progress bar.
5. **Finish.** `--print after_move:filepath` gives the final path. The
   `Entry` is updated and history saved.

### Constraints vs preferences

A preset like "1080p, prefer H.264" becomes:

```
-f  bv*[height<=?1080]+ba/b[height<=?1080]/bv*+ba/b
-S  res,fps,hdr:12,vcodec:h264,proto,br,channels,acodec:opus,ext
```

Resolution is a **constraint** (`-f`); codec is a **preference** (`-S`).
That distinction matters: as a constraint, a missing codec makes the whole
download fail; as a preference it quietly falls to the next best. It also
means presets work on a 200-video playlist without probing any of them —
yt-dlp resolves them at download time.

Two ranking rules are not obvious:

- **DASH beats HLS at equal resolution.** YouTube exposes some resolutions
  twice; the HLS variant advertises a peak bitrate that is pure fantasy
  (79.6 Mbps against the real stream's 15.1) and carries no file size.
- **Opus beats AAC at similar bitrates.** Opus is roughly 1.3× as efficient,
  so a 117 kbps Opus track genuinely sounds better than 129 kbps AAC.
  Ranking on the raw number picks the wrong one.

---

## How clipping stays lossless

Local cut:

```
ffmpeg -ss <keyframe> -i <source> -t <duration> \
       -map 0:v:0 -map 0:a? -map 0:s? -c copy \
       -avoid_negative_ts make_zero -map_chapters -1 <out>
```

No encoder is named anywhere. `-ss` goes **before** `-i` so it is an input
seek, which jumps straight to a keyframe; after `-i` with `-c copy` you get
frozen or black leading frames.

Remote cut: `--download-sections` and deliberately **not**
`--force-keyframes-at-cuts`, which re-encodes the edges.

Verified on a 4K60 AV1 source: codec, profile, resolution, frame rate and
pixel format all match, and the first 400 video packets have byte-for-byte
identical sizes to the same window of the source.

The consequence is the keyframe constraint — see
[LIMITATIONS.md](LIMITATIONS.md#the-keyframe-constraint).

---

## The preview

Qt's media backend decodes neither AV1 nor VP9 on Windows, which is most of
what YouTube serves above 1080p. So ffmpeg decodes and Qt only presents:

- **Video** — ffmpeg emits raw RGB frames to a pipe; a `QThread` reads
  fixed-size frames and blits them into a `QLabel`.
- **Audio** — a second ffmpeg process emits raw PCM into a pull-mode
  `QIODevice` feeding a `QAudioSink`, which gives live volume control.
- **Sync** — audio is the master clock. Video frames wait on the audio
  position, not a wall clock. Measured drift: 0.00 s per second. With no
  audio track it falls back to the wall clock.

There is deliberately **no hardware decode path**. It was tried and
measured: 3 s of 4K60 AV1 scaled to 480×270 takes ~0.65 s in software
(4.6× real time); through `av1_cuvid` it measured ~4.2×, i.e. slightly
slower, because dav1d is already heavily threaded and the GPU path adds
setup cost. The seam is left in `preview.decoder_args()` with that note.

---

## Concurrency

| Thing | Where |
|---|---|
| One `QThread` per running download | `ui/jobs.py:DownloadWorker` |
| Scheduling, 3 at a time by default | `ui/jobs.py:JobManager.pump` |
| Metadata probes | `ui/workers.py` |
| Preview video + audio | `ui/preview.py` |

Pausing is a **process-tree kill**. The Windows `yt-dlp.exe` is a PyInstaller
one-file build, so the process you spawn is only a bootloader that runs the
real interpreter as a child; `terminate()` kills the bootloader while the
download carries on and keeps the output pipe open. `taskkill /F /T` takes
the whole tree.

Resume is yt-dlp's `--continue` plus the `.part` file: it checks the size on
disk and asks for the remainder by HTTP range. Measured on an interrupted
4.83 GB download — it resumed at 257,325,359 bytes against 257,324,335 on
disk.

Changing a speed cap mid-download restarts the yt-dlp process, because
`--limit-rate` is fixed for a process's lifetime. The `.part` makes that
cost a reconnect rather than a re-download.

---

## How the toolchain gets there

anYTrim needs `yt-dlp.exe`, `ffmpeg.exe` and `ffprobe.exe`, and it does not
bundle them. `installer/install-tools.ps1` fetches them from their own
publishers and drops them in the application directory, which is the first
place `core/tools.py` looks:

```
beside the .exe  ->  PATH  ->  winget shims  ->  winget package dirs
```

That order is why the installer needs no PATH entry and no administrator
rights, and why an existing system copy is picked up and left alone.

The same script is reachable from **Settings -> Toolchain -> Install missing
tools**, so a failed or offline installation is recoverable without
reinstalling. Fetching rather than bundling keeps the installer at ~40 MB,
keeps yt-dlp current (it ships extractor fixes most weeks), and leaves the
FFmpeg build's licence relationship between the user and FFmpeg.

Python is not in that list: PyInstaller freezes the interpreter into the
executable.

---

## Where state lives

| Path | What |
|---|---|
| `%APPDATA%\anYTrim\settings.json` | Defaults for new downloads |
| `%APPDATA%\anYTrim\history.json` | Every download and clip ever queued |
| `<download folder>\<title> clips\` | Clips from one video |

Both JSON files are plain and safe to inspect or edit with the app closed.

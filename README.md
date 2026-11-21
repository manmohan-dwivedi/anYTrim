<div align="center">

<img src="docs/images/banner.png" alt="anYTrim — download and losslessly clip video" width="820">

<br>

**Fetch a link, see every stream it really offers, pick exactly what you want —
then cut clips out of it without re-encoding a single frame.**

<br>

### [⬇&nbsp;&nbsp;Download anYTrim for Windows](https://github.com/manmohan-dwivedi/anYTrim/releases/latest)

**`anYTrim-Setup-1.0.0.exe`** · ~40 MB · installs in seconds, no admin needed
<br>
*Python not required. yt-dlp and FFmpeg are installed for you.*

<br>

[![Latest release](https://img.shields.io/github/v/release/manmohan-dwivedi/anYTrim?style=flat-square&color=ff3d5a&label=release)](https://github.com/manmohan-dwivedi/anYTrim/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/manmohan-dwivedi/anYTrim/total?style=flat-square&color=3ecf8e&label=downloads)](https://github.com/manmohan-dwivedi/anYTrim/releases)
[![Licence](https://img.shields.io/badge/licence-MIT-5b8cff?style=flat-square)](LICENSE)
[![Platform](https://img.shields.io/badge/Windows-10%20%7C%2011-0078d4?style=flat-square&logo=windows&logoColor=white)](#install)
[![No re-encoding](https://img.shields.io/badge/clips-lossless-e3b341?style=flat-square)](#why-the-clips-are-actually-lossless)

[**Install**](#install) · [**User guide**](docs/USER-GUIDE.md) · [**Command line**](#command-line) ·
[**Use with Claude**](docs/CLAUDE-AUTOMATION.md) · [**Contribute**](CONTRIBUTING.md) · [**Support**](#support-the-project)

</div>

<br>

<div align="center">
  <img src="docs/images/clips.png" alt="The Clips page: a multi-lane timeline with three overlapping clip ranges" width="900">
  <br><sub><i>Three clips from one video — overlapping ranges are fine — cut as a pure stream copy.</i></sub>
</div>

---

## Why this exists

`yt-dlp` and `ffmpeg` can already do every single thing in this app. What they
*don't* give you is a way to **see** what a link offers before committing, a
queue you can pause and re-prioritise, a record of what you downloaded six
months ago, or a timeline for pulling ten clips out of a four-hour video.

anYTrim is that layer. It finds nothing and encodes nothing itself — it
presents the choices and drives the two tools that do the real work.

---

## What you get

<table>
<tr>
<td width="33%" valign="top">

### 📥 Downloads

Pasting a link only **reads** it — nothing is written until you press Start.

Every stream listed with resolution, fps, codec, bitrate, size, HDR range and
format id.

Per-link quality, codec, audio/video mode, speed cap and folder. Playlists get
one configurable row per video, with apply-to-all.

Pause and resume, **including across app restarts**. Speed caps adjust
mid-download.

</td>
<td width="33%" valign="top">

### ✂️ Clips

Up to **20 in/out pairs** per video, freely overlapping.

Cut a local file (instant) or fetch **only** the chosen ranges from a URL —
the rest is never downloaded.

Draggable multi-lane timeline with horizontal and vertical zoom, plus a
preview with audio, scrubbing, loop and live volume.

**Never re-encodes.** [Here is the proof](#why-the-clips-are-actually-lossless).

</td>
<td width="33%" valign="top">

### 🗂 History & automation

A permanent record — including items whose file you later deleted.
Re-download with the same settings, or change them first.

A complete **command line**: anything the window does, headless, with `--json`
output.

A ready-made [**Claude skill**](.claude/skills/anytrim/SKILL.md), so you can
just ask for what you want in plain language.

</td>
</tr>
</table>

---

## Install

<div align="center">

### [⬇&nbsp;&nbsp;Download the installer](https://github.com/manmohan-dwivedi/anYTrim/releases/latest)

</div>

Run `anYTrim-Setup-<version>.exe`. It installs per-user, so there is **no UAC
prompt**, and it registers a proper entry in *Apps & features* with a real
uninstaller.

**The installer sets up everything anYTrim needs** — you do not install
anything else by hand:

| | |
|---|---|
| **anYTrim itself** | Including its own Python runtime. Nothing on your machine has to provide one. |
| **yt-dlp** | Downloaded from its official GitHub release during setup. |
| **FFmpeg + ffprobe** | Downloaded from the official Windows builds during setup. |

That extra download is about 190 MB and takes well under a minute on a normal
connection. It happens once.

Those two tools land **next to the application**, which is the first place
anYTrim looks — so no PATH surgery, and an existing system copy of either is
detected and left alone. Setup needs an internet connection for this one-off
step; if it fails (offline, firewall), the app still opens and
**Settings → Toolchain → Install missing tools** retries it whenever you like.

Two optional tick-boxes during setup:

- **Desktop shortcut**
- **Add anYTrim to PATH** — enables the `anytrim` command line

> **Uninstalling** removes the app and the tools it downloaded, and *asks*
> before deleting your settings and history. Your downloaded videos and clips
> are never touched.

### From source

```powershell
git clone https://github.com/manmohan-dwivedi/anYTrim.git
cd anYTrim
powershell -ExecutionPolicy Bypass -File setup.ps1
```

Then run `anYTrim.bat`, or `.venv\Scripts\pythonw.exe -m anytrim`. Needs
Python 3.12+. Fetch the external tools with
`powershell -File installer\install-tools.ps1`.

---

## The 60-second tour

**1 · Paste a link and fetch it**

<img src="docs/images/download.png" alt="The Download page, showing every available stream" width="900">

Fetching only *reads* the link. You see every stream on offer — and, honestly,
which ones YouTube does not have (there is no H.264 above 1080p, anywhere).

**2 · Queue it, and stay in control**

<img src="docs/images/queue.png" alt="The Queue page, with downloads running, paused and finished" width="900">

Three at a time by default, up to ten. Pause, resume, restart or re-cap the
speed of any job while it runs.

**3 · Clip it**

Set in and out points by typing timestamps or dragging on the timeline. Ranges
may overlap — 10:00–10:50 and 10:20–11:00 gives you two clips. Everything
lands in a `<video name> clips` folder.

**4 · Find it again, months later**

<img src="docs/images/history.png" alt="The History page, including an item whose file was deleted" width="900">

History outlives the files. Deleted something? Re-download it with the same
settings, or tweak them first.

Full walkthrough: **[docs/USER-GUIDE.md](docs/USER-GUIDE.md)**.

---

## Why the clips are actually lossless

Clips are **stream copies**. No encoder is ever named:

```
ffmpeg -ss <keyframe> -i <source> -t <duration> \
       -map 0:v:0 -map 0:a? -map 0:s? -c copy \
       -avoid_negative_ts make_zero -map_chapters -1 <out>
```

For URL clips, yt-dlp gets `--download-sections` and deliberately **not**
`--force-keyframes-at-cuts` — that flag re-encodes the cut edges.

Verified on a 4K60 AV1 master: the clip's codec, profile, resolution, frame
rate and pixel format match the source exactly, and the first 400 video
packets have **byte-for-byte identical sizes** to the same window of the
source.

> **The trade-off, stated plainly.** A compressed video can only start
> decoding at a keyframe, so a clip's IN point snaps back to the nearest one
> (usually 1–6 s). The OUT point is frame accurate. You cannot have both
> bit-identical output *and* a frame-exact IN point on long-GOP video —
> anYTrim picks bit-identical and shows you the real start time.
>
> Anything that promises you both is re-encoding and not telling you.

---

## Command line

Every feature is scriptable. `--json` puts exactly one JSON document on
stdout; progress goes to stderr, so output stays parseable.

```powershell
anytrim info --json
```

```powershell
anytrim formats "<url>"
```

```powershell
anytrim download "<url>" --quality 1080 --codec h264
```

```powershell
anytrim clip "D:\video.mkv" --range 1:00:00-1:00:30 --range 2:10-2:40
```

```powershell
anytrim history --state missing --json
```

Add `--dry-run` to `download` or `clip` to see exactly what would happen,
including each clip's real start time after keyframe snapping.

Full reference: **[docs/CLAUDE-AUTOMATION.md](docs/CLAUDE-AUTOMATION.md)**.

---

## Use with Claude

anYTrim ships a Claude skill, so you can drive it in plain language. Copy it
once:

```powershell
Copy-Item ".\.claude\skills\anytrim\SKILL.md" "$env:USERPROFILE\.claude\skills\anytrim\" -Force
```

Then just ask:

> *"Grab the audio from this link, no re-encoding."*
>
> *"Cut three clips from that recording — 10:00–10:45, 25:30–26:15, and the last two minutes."*
>
> *"What resolutions does this video have, and how big is the 4K one?"*

The skill teaches Claude the commands **and** the keyframe caveat, so it
explains clipping honestly instead of promising frame accuracy. Setup and
worked examples: **[docs/CLAUDE-AUTOMATION.md](docs/CLAUDE-AUTOMATION.md)**.

---

## Under the hood

| Layer | What it does |
|---|---|
| **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** | Resolves URLs to streams, downloads, resumes. Driven as a subprocess, never imported — so `winget upgrade yt-dlp.yt-dlp` benefits anYTrim immediately, and a wedged extractor takes down a child process rather than your queue. |
| **[FFmpeg](https://ffmpeg.org)** | Merges video + audio, converts audio, cuts clips, renders previews. |
| **[Qt for Python](https://doc.qt.io/qtforpython/)** | The interface, the timeline painting, and the preview's audio sink. |
| **`anytrim/core/`** | All the logic — and **no Qt imports anywhere**, which is what lets the CLI and the tests drive the real pipeline with no display attached. |

Deeper: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

### Known limits and bottlenecks

An honest list lives in **[docs/LIMITATIONS.md](docs/LIMITATIONS.md)** — the
keyframe constraint, why probing a 200-video playlist is slow, why hardware
decoding was tried, *measured as slower*, and removed, and what simply is not
built yet. Worth reading before filing a bug, and before "fixing" something
that is deliberate.

---

## Documentation

| | |
|---|---|
| [**User guide**](docs/USER-GUIDE.md) | Every feature, in order |
| [**Architecture**](docs/ARCHITECTURE.md) | What it uses under the hood, and why |
| [**Limitations**](docs/LIMITATIONS.md) | Bottlenecks, hard constraints, what is not built |
| [**Claude automation**](docs/CLAUDE-AUTOMATION.md) | CLI reference and skill setup |
| [**Contributing**](CONTRIBUTING.md) | Setup, structure, the non-negotiables |
| [**Donations**](docs/DONATIONS.md) | How the funding links are wired up |

---

## Project structure

```
anytrim/
├─ about.py          Identity and links — one file to edit when forking
├─ cli.py            The automation surface
├─ core/             Pure logic. No Qt imports, ever.
│  ├─ tools.py       Locates yt-dlp and ffmpeg
│  ├─ probe.py       URL → metadata and formats
│  ├─ formats.py     Format model, ranking, -f/-S construction
│  ├─ downloader.py  Runs yt-dlp and ffmpeg, parses progress
│  ├─ clips.py       Ranges, keyframes, the lossless cut command
│  ├─ history.py     The Entry record and its persistent store
│  ├─ jobs.py        Entry → execution. The GUI/CLI seam.
│  └─ settings.py    Persisted defaults
└─ ui/               Qt. pages/ holds one module per screen.
   └─ assets/        Icon and mark, bundled into the .exe

assets/brand/   logo + screenshot generators   installer/  Inno Setup script
docs/           guides and images              packaging/  PyInstaller entry
tests/          62 checks, no media needed     .claude/    the Claude skill
```

---

## Build it yourself

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1 -Installer
```

The first produces `dist\anYTrim\`; the second adds the setup executable and
needs [Inno Setup 6](https://jrsoftware.org/isinfo.php)
(`winget install JRSoftware.InnoSetup`). `-Portable` bundles the external
tools into the output folder instead of fetching them at install time.

The logo, the icon and every screenshot in this README regenerate from
`assets/brand/` — nothing is hand-edited, and the screenshots are rendered
from synthetic data, so no real video or channel appears in them.

### Tests

```powershell
.venv\Scripts\python.exe tests\test_core.py
```

62 checks covering timestamps, clip naming and overlap, format ranking,
selector construction, per-link setting precedence, the history lifecycle and
theme contrast ratios. No network, no GUI, no media files — about a second to
run.

---

## Support the project

<div align="center">

**anYTrim is free, open source, and nothing in it is gated.**
<br>
No ads, no telemetry, no "pro" tier, no nag screens.

<br>

<a href="https://github.com/sponsors/manmohan-dwivedi">
  <img src="https://img.shields.io/badge/Sponsor%20this%20project-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Sponsor on GitHub">
</a>

</div>

If anYTrim saved you an afternoon, chipping in is a lovely way to say so —
and it is entirely optional. The same button lives inside the app, under
**Settings → About & support**.

**Just as valuable, and free:**

- ⭐ **Star the repo** — the single biggest thing for a small project's reach
- 🐛 **[Report a bug](https://github.com/manmohan-dwivedi/anYTrim/issues/new/choose)** — especially with the exact link and your yt-dlp version
- 💡 **[Suggest a feature](https://github.com/manmohan-dwivedi/anYTrim/issues/new/choose)** — the limitations doc lists what is deliberately missing
- 🔧 **[Send a pull request](CONTRIBUTING.md)** — the codebase is small, commented and tested

---

## The creator

<div align="center">

<a href="https://github.com/manmohan-dwivedi">
  <img src="https://github.com/manmohan-dwivedi.png" width="96" height="96" alt="">
</a>

### [@manmohan-dwivedi](https://github.com/manmohan-dwivedi)

anYTrim started as a personal tool for pulling clean clips out of long
recordings
<br>
without watching the quality drain away in a re-encode.
It turned into something worth sharing.

If you build something with it, I would genuinely like to hear about it.

<br>

[![Follow](https://img.shields.io/github/followers/manmohan-dwivedi?style=social)](https://github.com/manmohan-dwivedi)
[![Stars](https://img.shields.io/github/stars/manmohan-dwivedi/anYTrim?style=social)](https://github.com/manmohan-dwivedi/anYTrim)

</div>

---

## Licence

anYTrim's own source is **[MIT](LICENSE)**. It drives, but does not
redistribute, yt-dlp (Unlicense), FFmpeg (LGPL/GPL) and Qt for Python
(LGPLv3) — the installer fetches those from their own publishers.

### A note on what you download

anYTrim does not judge what you point it at, and it does not police copyright.
Re-publishing someone else's video is their call and your responsibility — get
permission in writing for anything you redistribute, and credit the source.

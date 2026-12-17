<div align="center">

<img src="docs/images/banner.png" alt="anYTrim" width="820">

### Download any video. Cut clips out of it. Lose nothing.

**anYTrim is a free app for Windows and Android that downloads video and
cuts clips without re-encoding — so your clips come out pixel-for-pixel
identical to the source, in seconds, on any laptop or phone.**

<br>

<a href="https://github.com/manmohan-dwivedi/anYTrim/releases/latest">
  <img src="https://img.shields.io/badge/⬇%20%20Download%20for%20Windows-ff3d5a?style=for-the-badge&logo=windows&logoColor=white" alt="Download anYTrim for Windows" height="46">
</a>
&nbsp;&nbsp;
<a href="https://github.com/manmohan-dwivedi/anYTrim/releases/tag/android-v1.0.7">
  <img src="https://img.shields.io/badge/⬇%20%20Download%20for%20Android-3ddc84?style=for-the-badge&logo=android&logoColor=white" alt="Download anYTrim for Android" height="46">
</a>
&nbsp;&nbsp;
<a href="https://github.com/sponsors/manmohan-dwivedi">
  <img src="https://img.shields.io/badge/♥%20%20Sponsor-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Sponsor this project" height="46">
</a>

| | Download | |
|---|---|---|
| 🖥️ **Windows 10 or 11** | **[`anYTrim-Setup-1.0.7.exe`](https://github.com/manmohan-dwivedi/anYTrim/releases/latest)** | 40 MB · setup fetches everything else |
| 📱 **Android 7 or newer** | **[`app-arm64-v8a-release.apk`](https://github.com/manmohan-dwivedi/anYTrim/releases/download/android-v1.0.7/app-arm64-v8a-release.apk)** | 54 MB · almost every phone · [32-bit phones](https://github.com/manmohan-dwivedi/anYTrim/releases/download/android-v1.0.7/app-armeabi-v7a-release.apk) |

free forever · no account, no ads, no watermark

<br>

[![Release](https://img.shields.io/github/v/release/manmohan-dwivedi/anYTrim?style=flat-square&color=ff3d5a&label=release)](https://github.com/manmohan-dwivedi/anYTrim/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/manmohan-dwivedi/anYTrim/total?style=flat-square&color=3ecf8e&label=downloads)](https://github.com/manmohan-dwivedi/anYTrim/releases)
[![Licence](https://img.shields.io/badge/licence-MIT-5b8cff?style=flat-square)](LICENSE)
[![Windows](https://img.shields.io/badge/Windows-10%20|%2011-0078d4?style=flat-square&logo=windows&logoColor=white)](#-on-windows)
[![Android](https://img.shields.io/badge/Android-7%2B-3ddc84?style=flat-square&logo=android&logoColor=white)](#-on-android)
[![Lossless](https://img.shields.io/badge/clips-never%20re--encoded-e3b341?style=flat-square)](#-why-the-clips-are-actually-lossless)
[![Tests](https://img.shields.io/badge/tests-186%20passing-3ecf8e?style=flat-square)](#tests)

[**Install**](#-install-in-three-steps) · [**How to use**](docs/USER-GUIDE.md) ·
[**Codec guide**](docs/CODEC-GUIDE.md) · [**Command line**](#-command-line) ·
[**With Claude**](docs/CLAUDE-AUTOMATION.md) · [**Contribute**](#-contributing) ·
[**Sponsor**](#-support-the-project)

</div>

<br>

<div align="center">
  <img src="docs/images/clips.png" alt="The Clips page, showing three overlapping clip ranges on a multi-lane timeline" width="900">
  <br>
  <sub><i>Three clips from one video. Ranges may overlap. Cut as a pure copy — nothing re-rendered.</i></sub>
</div>

---

## 🤔 What is this, in plain English?

You know when you want a 40-second bit out of a two-hour video?

The usual way is to download the whole thing, open a video editor, cut it,
and wait while the editor **re-renders** the clip — which takes minutes,
heats up your laptop, and quietly makes the video look slightly worse than
it did before.

anYTrim skips all of that. It **copies** the piece you asked for straight out
of the file, the way you would copy a page out of a book rather than
photocopying it. The result:

- **It takes about a second**, not ten minutes. Even for 4K.
- **The quality is identical to the source.** Not "almost". Identical.
- **Your laptop doesn't care.** No graphics card, no fan noise, no 32 GB of RAM.

And it is free, open source, and has no account, no watermark, no export
limit and no "pro" tier.

> [!TIP]
> **Not technical?** You only need the three steps below. Everything else in
> this page is optional reading.

---

## ⬇️ Install in three steps

### 💻 On Windows

<div align="center">

### [**Click here to download anYTrim**](https://github.com/manmohan-dwivedi/anYTrim/releases/latest)

</div>

**1.** Download `anYTrim-Setup-1.0.7.exe` from that page.

**2.** Double-click it. Click **Next** a few times. It installs in seconds and
asks for no admin password.

**3.** Open anYTrim, paste a video link, and press **Fetch details**.

That's it. You're done.

<details>
<summary><b>❓ Windows says "Windows protected your PC" — is something wrong?</b></summary>

<br>

No. That warning appears for **every** new app that hasn't paid for a code
signing certificate, which costs a few hundred dollars a year. It is not a
virus warning — "unknown publisher" means exactly that: Microsoft hasn't
been told who published the file.

**1. Run the installer and you'll see this:**

<img src="docs/images/install-1-smartscreen.png" alt="The Windows SmartScreen dialog reading Windows protected your PC" width="420">

**2. Click _More info_, then _Run anyway_:**

<img src="docs/images/install-2-more-info.png" alt="The same dialog expanded, showing the app name and a Run anyway button" width="420">

**3. Choose _Just me_ — it needs no administrator password:**

<img src="docs/images/install-3-mode.png" alt="The installer asking whether to install for this user or for everyone" width="420">

Install for everyone only on a shared computer.

> **Never** switch SmartScreen off, and never add an antivirus exclusion, to
> install something — including this. That's worse advice than the warning
> you're trying to get past.

If you'd rather check the file is genuine first, every release publishes a
SHA-256 checksum. Run this in PowerShell and compare it with the hash on the
release page:

```powershell
Get-FileHash .\anYTrim-Setup-1.0.7.exe -Algorithm SHA256
```

You can also skip the installer entirely and build the app yourself from
source — [CONTRIBUTING.md](CONTRIBUTING.md) has the two-command setup, and
then you are trusting no binary but your own.

</details>

<details>
<summary><b>🔧 What does the installer actually put on my computer?</b></summary>

<br>

| | What it is | Why it's needed |
|---|---|---|
| **anYTrim** | The app itself, with its own Python built in | The thing you use |
| **yt-dlp** | Downloaded from its official release during setup | Finds and downloads the video |
| **FFmpeg** | Downloaded from its official builds during setup | Joins, cuts and previews video |

The two helper tools are about a 190 MB download and take well under a
minute. They are fetched **once**, from their own publishers, and are put in
anYTrim's own folder — not scattered across your system. If you already have
either installed, anYTrim finds and uses it instead.

**Python is not required.** It's built into the app.

Setup needs an internet connection for this one-time step. If it fails, the
app still opens and **Settings → Toolchain → Install missing tools** retries
it.

**Uninstalling** removes everything it installed and *asks* before deleting
your settings and history. Your downloaded videos and clips are never
touched.

</details>

<details>
<summary><b>💻 I'd rather run it from source</b></summary>

<br>

```powershell
git clone https://github.com/manmohan-dwivedi/anYTrim.git
cd anYTrim
powershell -ExecutionPolicy Bypass -File setup.ps1
powershell -ExecutionPolicy Bypass -File installer\install-tools.ps1
```

Then run `anYTrim.bat`. Needs Python 3.12 or newer.

</details>

### 📱 On Android

<div align="center">

### [**Click here to download the Android app**](https://github.com/manmohan-dwivedi/anYTrim/releases/download/android-v1.0.7/app-arm64-v8a-release.apk)

</div>

**1.** Open that link on your phone. It downloads `app-arm64-v8a-release.apk`
(54 MB), which fits almost every phone made since 2017. On an old 32-bit
phone, use [`app-armeabi-v7a-release.apk`](https://github.com/manmohan-dwivedi/anYTrim/releases/download/android-v1.0.7/app-armeabi-v7a-release.apk) (47 MB) instead.

**2.** Open the file. The first time, Android asks to allow installs from
your browser: tap **Settings**, turn on **Allow from this source**, and go
back.

**3.** Tap **Install**. Then open anYTrim and paste a link, or share one to
it from any app.

Needs Android 7 or newer. It is not on Google Play: the
[Android release](https://github.com/manmohan-dwivedi/anYTrim/releases/tag/android-v1.0.7) here and the anYTrim website are where it is
published. Updates install over the top and keep your history.

<details>
<summary><b>❓ Android won't install it</b></summary>

<br>

- **"App not compatible"**: your phone is 32-bit. Use
  [`app-armeabi-v7a-release.apk`](https://github.com/manmohan-dwivedi/anYTrim/releases/download/android-v1.0.7/app-armeabi-v7a-release.apk).
- **Brazil, Indonesia, Singapore or Thailand**: since 30 September 2026,
  certified phones there can block apps from developers Google has not
  verified. Until anYTrim is registered, Android's advanced flow still
  allows the install, after a one-time 24-hour wait.

</details>

---

## ✨ What you get

<table>
<tr>
<td width="33%" valign="top">

### 📥 Downloads

Pasting a link only **looks** at it. Nothing downloads until you say so.

You see every version the site actually has — resolution, frame rate, codec,
bitrate, file size — and pick one, or just press **Best**.

Pause and resume anything, **even after closing the app**. Cap the speed so
a download doesn't eat your whole connection. Queue a whole playlist and
configure each video separately.

</td>
<td width="33%" valign="top">

### ✂️ Clips

Up to **20 clips** from one video, and they're allowed to overlap.

Type timestamps, or drag the handles on a zoomable timeline. Preview any
clip with sound before you commit.

Clip a file you already have (instant), or clip **straight from a link** —
in which case only those few seconds are downloaded and the rest of the
video is never touched.

**Never re-encodes. Ever.**

</td>
<td width="33%" valign="top">

### 🗂 History & automation

A permanent record of everything, **including things you later deleted**.
One click to download it again, same settings or new ones.

A full **command line** with JSON output, for anyone who wants to script it.

A ready-made [**Claude skill**](docs/anytrim-skill.md), so you can just
ask: *"cut three clips from that recording."*

</td>
</tr>
</table>

---

## 🎬 The 60-second tour

**1 · Paste a link and look at what's there**

<img src="docs/images/download.png" alt="The Download page, listing every available stream" width="900">

Nothing is downloaded yet. You can see every stream on offer, with real file
sizes, before committing to anything.

**2 · Queue it and stay in charge**

<img src="docs/images/queue.png" alt="The Queue page, with jobs running, paused and finished" width="900">

Three downloads at a time by default, up to ten. Pause, resume, restart or
change the speed limit of any job while it's running.

**3 · Cut your clips**

Set start and end points by typing times or dragging on the timeline. Press
**Create clips**. They appear in a folder named after the video, in about a
second each.

**4 · Find it again in six months**

<img src="docs/images/history.png" alt="The History page, including an entry whose file was deleted" width="900">

History outlives the files themselves. Deleted something by accident? One
click brings it back.

👉 **Full walkthrough: [docs/USER-GUIDE.md](docs/USER-GUIDE.md)**

---

## 🔬 Why the clips are *actually* lossless

Most tools claim "fast" or "lossless". Here is exactly what anYTrim does, so
you can check the claim yourself.

Every video platform **re-encodes whatever you upload**. You can't avoid
that. What you *can* avoid is damaging the video yourself first:

```
                    What a video editor does
  source  ──encode──▶  your clip  ──encode──▶  platform's copy
   100%                   ~80%                    ~65%

                    What anYTrim does
  source  ───copy───▶  your clip  ──encode──▶  platform's copy
   100%                   100%                    ~80%
                      (identical)
```

You save an entire generation of compression, for free. The actual command
is a stream copy — there is no encoder named anywhere in it:

```
ffmpeg -ss <keyframe> -i <source> -t <duration> \
       -map 0:v:0 -map 0:a? -map 0:s? -c copy \
       -avoid_negative_ts make_zero -map_chapters -1 <out>
```

**Verified, not asserted.** On a 4K60 AV1 master, the clip's codec, profile,
resolution, frame rate and pixel format all match the source exactly, and the
first 400 video packets are **byte-for-byte identical in size** to the same
window of the original.

> [!NOTE]
> **The one honest trade-off.** Compressed video can only start playing from
> a *keyframe*, so a clip's start point moves back to the nearest one —
> usually 1 to 6 seconds. The end point is exact.
>
> You cannot have both a perfect copy *and* a frame-exact start. anYTrim
> chooses the perfect copy and **shows you the real start time** in the
> "Really starts at" column.
>
> Anything that promises you both is re-encoding and not telling you.

---

## 📊 Which quality should I pick?

Short version:

| If you want to… | Download this |
|---|---|
| **Clip and re-upload** | The highest resolution available (usually 4K AV1) |
| **Edit in Premiere, Resolve or CapCut** | **1080p H.264** — the only one that scrubs smoothly |
| **Just watch it** | 1080p H.264 |
| **Save space** | 720p H.264 |
| **Audio only** | Opus, format `original` |

Three things worth knowing:

- **There is no H.264 above 1080p on YouTube.** Above that you get VP9 and
  AV1 only. If your editor needs H.264, 1080p is the ceiling.
- **Upload the highest resolution you have.** Platforms compress 1440p and 4K
  uploads *less aggressively* than 1080p ones — so a 4K upload looks better
  even to someone watching at 1080p.
- **Don't convert your clip before uploading.** Re-encoding to AV1 "because
  it's efficient" just spends a generation of quality for nothing.

📖 **[The full codec, resolution and re-upload guide →](docs/CODEC-GUIDE.md)**
— covers every platform, what to upload where, why 4K editing feels broken,
and audio formats. Written for people who have never thought about codecs.

---

## 💻 What do I need to run it?

| | Minimum | Notes |
|---|---|---|
| **Operating system** | Windows 10 or 11, 64-bit | On a phone, use the [Android app](#-on-android) |
| **Processor** | Anything from the last decade | Clipping barely uses it |
| **Memory** | 4 GB | The app idles around 170 MB |
| **Graphics card** | **None** | Genuinely not used |
| **Disk space** | 400 MB for the app | Plus room for your videos |
| **Internet** | Needed to download, once during setup, and for the update check (which you can switch off) | Clipping works offline |
| **Paid software** | **None** | No Premiere, no subscription, nothing |

### How this compares

| | anYTrim | Video editors | Online clip sites |
|---|---|---|---|
| **Cost** | Free | Paid subscription | Free tier, then paid |
| **Re-encodes your clip** | **Never** | Always | Always |
| **Time to cut a 4K clip** | **~1 second** | 5–20 minutes | Upload + wait + download |
| **Needs a fast computer** | **No** | Yes | No |
| **Watermark** | **No** | No | Usually, on free tiers |
| **File size limit** | **None** | None | Usually 100 MB–1 GB |
| **Your video leaves your computer** | **No** | No | **Yes** |
| **Downloads the video for you** | **Yes** | No | Sometimes |

> [!NOTE]
> This isn't a claim that anYTrim replaces a video editor. It doesn't — it
> has no transitions, no colour grading, no titles. It does **one job**:
> getting clean clips out of long videos without quality loss or waiting.
> For everything else, use an editor — and start it from the clip anYTrim
> gave you, so you only pay for one re-encode instead of two.

---

## ⌨️ Command line

Everything the window does, scriptable. `--json` puts exactly one JSON
document on stdout; progress goes to stderr, so output stays parseable.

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

Add `--dry-run` to see exactly what would happen, including each clip's real
start time after keyframe snapping.

📖 **[Full CLI reference →](docs/CLAUDE-AUTOMATION.md)**

---

## 🤖 Use it with Claude

anYTrim ships a [Claude skill](docs/anytrim-skill.md), so you can drive it
in plain language:

> *"Grab the audio from this link, don't re-encode it."*
>
> *"Cut three clips from that recording — 10:00–10:45, 25:30–26:15, and the last two minutes."*
>
> *"What resolutions does this video have, and how big is the 4K one?"*

The skill teaches Claude the keyframe caveat too, so it explains clipping
honestly instead of promising frame accuracy it can't deliver.

📖 **[Setup and examples →](docs/CLAUDE-AUTOMATION.md)**

---

## 🧩 Under the hood

anYTrim is a **front end**. It downloads nothing and encodes nothing itself —
it presents the choices and drives two tools that do the real work.

| | Does | Licence |
|---|---|---|
| **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** | Finds streams, downloads, resumes | Unlicense |
| **[FFmpeg](https://ffmpeg.org)** | Joins, converts, cuts, previews | LGPL/GPL |
| **[Qt for Python](https://doc.qt.io/qtforpython/)** | The interface, timeline and preview | LGPLv3 |

They're driven as **separate programs**, not imported as libraries. That
means `winget upgrade yt-dlp.yt-dlp` benefits anYTrim immediately — important,
because sites change constantly and yt-dlp ships fixes most weeks — and a
crashed extractor takes down a background process instead of your queue.

📖 **[Architecture →](docs/ARCHITECTURE.md)** · **[Known limits and
bottlenecks →](docs/LIMITATIONS.md)**

The limitations document is worth your time before filing a bug. It lists
the hard constraints with reasons, measured performance numbers, and what
simply isn't built yet — including a feature that was built, *measured as
slower*, and deliberately removed.

---

## 🛠 Contributing

**New to open source? This is a good place to start.** The codebase is small
(about 8,000 lines), every file has comments explaining *why* rather than
*what*, and the test suite runs in one second with no network and no video
files.

### Set up in two minutes

```powershell
git clone https://github.com/manmohan-dwivedi/anYTrim.git
cd anYTrim
powershell -ExecutionPolicy Bypass -File setup.ps1
```

```powershell
.venv\Scripts\python.exe tests\test_core.py
```

If that prints **All 132 checks passed**, you're ready. Run the app with
`anYTrim.bat`.

### Where things live

```
anytrim/
├─ about.py          Name, version, links. One file to edit when forking.
├─ cli.py            The command line
├─ core/             All the logic — and NO Qt imports, ever
│  ├─ tools.py       Finds yt-dlp and ffmpeg
│  ├─ probe.py       Link → what streams exist
│  ├─ formats.py     Ranks streams, builds the yt-dlp selector
│  ├─ downloader.py  Runs yt-dlp and ffmpeg, reads progress back
│  ├─ clips.py       Ranges, keyframes, the lossless cut command
│  ├─ history.py     The Entry record and its store
│  ├─ jobs.py        Entry → execution. Where the GUI and CLI meet.
│  └─ settings.py    Saved defaults
└─ ui/               Qt only. One module per screen under pages/.

assets/brand/   generates the logo and the screenshots
docs/           the guides linked from this page
installer/      Inno Setup script + the yt-dlp / FFmpeg fetcher
tests/          186 checks, no network, no media files
```

### The two rules

1. **Clips are never re-encoded.** No encoder may be named in a clip command.
   This is the whole point of the project.
2. **`core/` never imports Qt.** That separation is what lets the command
   line and the tests drive the real pipeline with no window open.

### Good first contributions

| Idea | Where to look |
|---|---|
| Add `--every` and `--count` to the CLI, mirroring the GUI's clip generator | `cli.py`, `core/clips.py` |
| Save the queue order across restarts | `core/history.py`, `ui/jobs.py` |
| Probe playlist rows in the background to fill in exact formats | `ui/workers.py` |
| Port `core/tools.py` to Linux or macOS | `core/tools.py` |
| Improve a guide in `docs/` — genuinely valuable, no code needed | `docs/` |

Found something broken? **[Open an
issue](https://github.com/manmohan-dwivedi/anYTrim/issues/new/choose)** — the
exact link and your yt-dlp version are the two things that make a report
actionable.

📖 **[Full contributing guide →](CONTRIBUTING.md)**

### Build it yourself

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1 -Installer
```

Produces `dist\anYTrim\` and the setup executable. Needs
[Inno Setup 6](https://jrsoftware.org/isinfo.php). The logo, icon and every
screenshot in this README regenerate from `assets/brand/` — the screenshots
are rendered from **synthetic data**, so no real video or channel ever
appears in the documentation.

### Tests

```powershell
.venv\Scripts\python.exe tests\test_core.py
.venv\Scripts\python.exe tests\test_windows.py
```

**132 core checks** covering timestamps, clip naming and layout,
selector construction, per-link settings, the history lifecycle, colour
contrast ratios, finding a JavaScript engine, the settings file and the
updater. No network, no GUI, no media files — they run in about a second.

**54 window checks** covering the single-instance guard, windows sharing
one queue and one history, the remembered save folder, the audio language
picker, loading a new source while a worker still runs, theme changes and
found updates reaching every window, closing with a download running, and
the handover between two real processes. These build actual widgets
offscreen, so they need PySide6 and take a few seconds.

### Code of conduct

Short version: **be straightforward about the code, and kind about the
person.** Review the diff, not the author. Assume the person on the other
end is trying — they usually are.

Harassment, personal attacks and discriminatory behaviour are not
tolerated, and there is a private route for reporting them that no other
contributor can read.

🤝 **[Read the code of conduct →](CODE_OF_CONDUCT.md)**

---

## 📚 Documentation

| | |
|---|---|
| [**User guide**](docs/USER-GUIDE.md) | Every feature, in order, with screenshots |
| [**Codec & resolution guide**](docs/CODEC-GUIDE.md) | What to download, what to upload where, and why |
| [**Architecture**](docs/ARCHITECTURE.md) | How it's built and why |
| [**Limitations**](docs/LIMITATIONS.md) | Honest list of constraints and bottlenecks |
| [**Claude automation**](docs/CLAUDE-AUTOMATION.md) | CLI reference and skill setup |
| [**Contributing**](CONTRIBUTING.md) | Setup, structure, the non-negotiables |
| [**Code of conduct**](CODE_OF_CONDUCT.md) | What is expected of everyone here |

---

## ❤️ Support the project

<div align="center">

**anYTrim is free and open source. Nothing in it is locked.**
<br>
No ads. No telemetry. No account. No "pro" tier. No nag screens.

<br>

<a href="https://github.com/sponsors/manmohan-dwivedi">
  <img src="https://img.shields.io/badge/♥%20%20Sponsor%20this%20project-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Sponsor on GitHub" height="46">
</a>
&nbsp;&nbsp;
<a href="https://www.8bitalgo.com/donate">
  <img src="https://img.shields.io/badge/☕%20%20Donate%20without%20GitHub-ff813f?style=for-the-badge&logoColor=white" alt="Donate on the anYTrim website" height="46">
</a>

</div>

<br>

If anYTrim saved you an afternoon, a donation is a lovely way to say so —
and it's entirely optional. No GitHub account? The
[donate page](https://www.8bitalgo.com/donate) takes Buy Me a Coffee
too. Both apps have a donate button in Settings.

**Free things that help just as much:**

| | |
|---|---|
| ⭐ | **Star the repo** — the single biggest thing for a small project's reach |
| 🐛 | **[Report a bug](https://github.com/manmohan-dwivedi/anYTrim/issues/new/choose)** — with the link and your yt-dlp version |
| 💡 | **[Suggest a feature](https://github.com/manmohan-dwivedi/anYTrim/issues/new/choose)** — check the limitations doc first |
| 🔧 | **[Send a pull request](#-contributing)** — small codebase, friendly tests |
| 📣 | **Tell someone** who keeps re-rendering clips the slow way |

---

## 👋 The creator

<div align="center">

<a href="https://github.com/manmohan-dwivedi">
  <img src="https://github.com/manmohan-dwivedi.png" width="100" height="100" alt="">
</a>

### [@manmohan-dwivedi](https://github.com/manmohan-dwivedi)

anYTrim started as a personal tool. I kept pulling clips out of long
recordings
<br>
and kept watching the quality drain away in a re-encode that served no
purpose.
<br>
So I built the thing that just… doesn't do that.

If you make something with it, I'd genuinely like to hear about it.

<br>

[![Follow](https://img.shields.io/github/followers/manmohan-dwivedi?style=social)](https://github.com/manmohan-dwivedi)
[![Stars](https://img.shields.io/github/stars/manmohan-dwivedi/anYTrim?style=social)](https://github.com/manmohan-dwivedi/anYTrim)

</div>

---

## ⚖️ Licence

anYTrim's own source is **[MIT](LICENSE)** — use it, fork it, sell it, no
strings.

It **bundles** Qt for Python (PySide6), under the LGPLv3. The build is
one-folder on purpose, so the Qt libraries sit beside the executable and
you can replace them with your own.

It **drives but does not redistribute** yt-dlp (Unlicense) and FFmpeg
(the GPL build) — setup fetches those from their own publishers onto your
machine, and they run as separate processes.

Full detail, and what changes if you redistribute a build of your own, is
in **[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)**.

### A note on what you download

anYTrim doesn't judge what you point it at, and it doesn't police copyright.
Re-publishing someone else's video is their call and your responsibility —
get permission in writing for anything you redistribute, and credit the
source.

<div align="center">
<br>
<sub>Built with yt-dlp, FFmpeg and Qt · <a href="#">Back to top ↑</a></sub>
</div>

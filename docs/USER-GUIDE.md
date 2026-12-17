# anYTrim — User Guide

A desktop download manager for YouTube (and anything else yt-dlp supports),
in the spirit of Internet Download Manager: fetch first, choose exactly what
you want, queue it, pause and resume it, and keep a permanent history you can
re-download from later.

## 1. The one rule: fetching is not downloading

Pasting a link and pressing **Fetch details** only *asks* yt-dlp what exists.
Nothing is written to disk. You then choose format, resolution, codec, speed
cap and audio/video, and only **Start download** begins the transfer.

That applies to playlists too: fetching a playlist lists every video and lets
you configure each one; nothing downloads until you press Start downloads.

---

## 2. What it actually is

anYTrim is a **graphical front end for yt-dlp**. It does not reimplement
downloading — it drives the real `yt-dlp.exe` as a subprocess and reads its
progress back.

- yt-dlp ships extractor fixes constantly. `winget upgrade yt-dlp.yt-dlp`
  and anYTrim immediately benefits, with no update to anYTrim itself.
- A hung extractor takes down a subprocess, not your UI.
- Every download is a plain yt-dlp invocation, and the exact `-f` selector is
  shown in the app, so nothing is a black box.

| Layer | Does |
|---|---|
| **yt-dlp** | finds streams, downloads, resumes |
| **ffmpeg** | merges video+audio, converts audio, embeds metadata |
| **anYTrim** | choices, queue, speed control, history |

---

## 3. Installing anYTrim

### Step 1 — Download the installer

Get `anYTrim-Setup-<version>.exe` from the
[Releases page](https://github.com/manmohan-dwivedi/anYTrim/releases/latest).
It is about 40 MB. Double-click it when it finishes.

### Step 2 — Windows will warn you, and that is expected

<img src="images/install-1-smartscreen.png" alt="The SmartScreen warning, before expanding it" width="420">

Click **More info** — the small link under the message.

<img src="images/install-2-more-info.png" alt="The same warning expanded, showing the app name and Run anyway" width="420">

Now you can see what is actually being blocked, and a **Run anyway**
button. Click it.

> [!NOTE]
> **This is not a virus warning.** SmartScreen shows it for every
> application that has not paid for a code signing certificate, which
> costs a few hundred dollars a year. "Unknown publisher" means exactly
> that: Microsoft has not been told who published the file.
>
> If you want to be sure your download is genuine, compare its checksum
> with the one on the release page:
>
> ```powershell
> Get-FileHash .\anYTrim-Setup-1.0.6.exe -Algorithm SHA256
> ```
>
> Never disable SmartScreen, and never add an antivirus exclusion, to
> install something — including this. That is worse advice than the
> warning itself. Check the checksum, or build from source.

### Step 3 — Choose how to install it

<img src="images/install-3-mode.png" alt="The install mode chooser" width="420">

| Option | When |
|---|---|
| **Install for me only** | The normal choice. No admin password, installs under your own account. |
| **Install for all users** | Shared or managed machines. Needs an administrator password. |

Then click through the wizard. Two tick-boxes are worth a glance:

- **Create a desktop shortcut** — on by default.
- **Add anYTrim to PATH** — lets you run `anytrim` in a terminal. Only
  useful if you want the command line.

### Step 4 — Setup fetches the two tools it needs

A progress line says *Downloading yt-dlp and FFmpeg*. This is a one-off,
around 190 MB, and usually under a minute. They are downloaded from their
own publishers and put in anYTrim's folder — not scattered across your
system. If you already have either installed, setup finds it and skips the
download.

**Python is not required.** It is built into the application.

If that step fails — no internet, a firewall, a slow mirror — the
installation still completes. Open anYTrim, go to **Settings → Toolchain**
and press **Install missing tools** to try again. The Download page tells
you if anything is still missing.

### Step 5 — Open it

Paste a link, press **Fetch details**, and you are going.

> [!TIP]
> **One app, however many times you click the icon.** The first launch can
> take a couple of seconds, and clicking again while you wait is the
> natural thing to do. anYTrim will not start a second copy for it — the
> window you are already waiting for comes to the front instead.
>
> If you genuinely want two windows side by side, click the icon again
> once it is open and choose **Open another window**. Both windows share
> one download queue, one history and one set of settings, so nothing gets
> counted twice and nothing overwrites anything.

---

### Running from a source checkout instead

```powershell
git clone https://github.com/manmohan-dwivedi/anYTrim.git
cd anYTrim
powershell -ExecutionPolicy Bypass -File setup.ps1
powershell -ExecutionPolicy Bypass -File installer\install-tools.ps1
```

`setup.ps1` creates the Python environment and installs Qt;
`install-tools.ps1` fetches yt-dlp and FFmpeg. Then run **`anYTrim.bat`**,
or:

```powershell
.venv\Scripts\pythonw.exe -m anytrim
```

Needs Python 3.12 or newer.

### Keeping yt-dlp current

If downloads start failing with "Requested format is not available", a
stale yt-dlp is almost always the cause:

```powershell
winget upgrade yt-dlp.yt-dlp
```

Or press **Settings → Toolchain → Re-check / repair tools**.

### Keeping anYTrim current

anYTrim checks for a new release a few seconds after it starts. When one
exists, an **Update to x.y.z** button appears at the top right. Press it —
or **Settings → About & support → Update** — and anYTrim downloads the new
installer, checks it against the SHA-256 published with the release, closes,
installs over itself and opens again. Settings, history and the tools beside
it are kept, and a download that was running carries on from where it
stopped.

Untick **Check for updates when anYTrim starts** to stop the start-up check;
**Check for updates** still works whenever you press it. A machine-wide
install (one made for all users) shows the installer's normal wizard instead
of updating silently, because it needs administrator rights.

---
## 4. Downloading one video

1. Paste a link → **Fetch details**.
2. Choose **Video + Audio**, **Video only** or **Audio only**.
3. Pick rows from the video and audio tables. Every stream YouTube offers is
   listed with resolution, FPS, codec, bitrate, size, HDR range and format id.
4. Set a **speed cap** for this link if you want one.
5. **Start download.**

The bar at the bottom always shows what you picked, the estimated size, and
the literal `-f` selector being sent to yt-dlp.

**Quick picks** — *Best* (highest resolution → fps → HDR → bitrate),
*1080p H.264* (the editing-friendly one), *Smallest*.

Two checkboxes worth knowing:

- **Include pre-merged (low-res) formats** — off by default. YouTube's only
  pre-muxed file is 360p (format `18`); showing it invites picking it by
  accident.
- **Show DRC tracks** — off by default. DRC is dynamic-range compressed:
  quieter, extra processing. Rarely what you want.

**Audio language** — a video dubbed into other languages gets a language box
above the audio table, with the original first. Pick one and the table shows
only that language's tracks. The box is also on the Clips page next to the
quality for clips cut from a link, and **Clip instead…** keeps your choice.
A video with one language shows no box. Every audio table lists each track's
language. A dub is saved with its language in the name — `… [de].mkv` — so
it sits beside the original instead of being skipped as already downloaded.

---

## 5. Playlists

Paste a playlist or channel URL. anYTrim lists every video in a table, one row
each, with its own **Download** mode, **Quality**, **Codec** and **Speed cap**.

### Setting options

- **Per video** — select a row, set the controls in the *Set* bar, press
  **Apply to selected**. Multi-select with Ctrl/Shift works.
- **All at once** — press **Apply to all**.
- **Exact streams for one video** — select a single row and press
  **Exact formats…** (or double-click it). That video is probed on demand and
  you pick its exact streams, same as the single-video view.

Untick a row's checkbox to skip it; **Select all** / **Select none** toggle
everything.

### Why quality presets instead of format ids

A preset like "1080p, prefer H.264" is resolved by yt-dlp at download time, so
it works on all 200 videos in a playlist **without probing any of them** —
probing each video takes about five seconds, so a 200-video playlist would
take twenty minutes just to populate.

Under the hood a preset becomes a hard constraint plus a preference:

```
-f  bv*[height<=?1080]+ba/b[height<=?1080]/bv*+ba/b
-S  res,fps,hdr:12,vcodec:h264,proto,br,channels,acodec:opus,ext
```

Codec goes in `-S` (preference), not `-f` (constraint), deliberately: as a
constraint it would make the download **fail** on a video that has no H.264
at that resolution; as a preference it quietly falls to the next best.

### Concurrency

**Download at once** — 1, 2, 3, 5 or 10. Set it on the playlist footer before
starting, or change it any time from the Queue page or Settings. More is not
better: past about 3 you are usually just splitting the same bandwidth and
giving YouTube more reason to throttle you.

---

## 6. Clips

The **Clips** tab cuts one video into as many pieces as you like. Nothing is
ever re-encoded.

### Two sources

| Source | What happens | Speed |
|---|---|---|
| **A file on disk** | ffmpeg stream copy out of the file | ~instant (30 s cut from a 27 GB file took 0.1 s) |
| **A URL** | yt-dlp fetches *only* the chosen ranges | downloads just those seconds, not the whole video |

Ways in:

- **Clips tab → Open video file…** or pick any finished download from the
  dropdown.
- **Clips tab → Link:** paste a video link and press **Enter** (or **Load
  link**). Only the ranges you pick are ever downloaded.
- **Download tab → Clip instead…** — fetch a link, then clip it rather than
  grabbing the whole thing.
- **History → Create clips** on any row whose file is still on disk.
- **Playlists → select one row → Clip this video…**, so you can clip
  individual videos out of a playlist.

### Setting in and out points

The **Clips** counter is the number of IN/OUT pairs: `2` means two clips,
each with its own in and out point, **up to 20**. Raise it to add clips,
lower it to drop the last ones. **Add** does the same thing.

**Every `45 s` × `10` → Lay out** replaces the list with ten back-to-back
45-second clips starting at the first clip's IN point. If that many will not
fit before the end of the video the count is reduced and the page says so.

### Preview

The preview strip shows a frame **at the IN point** and **at the OUT point**
for the selected clip, and both refresh as you drag or retype the times.
Below them is a full transport:

| Control | Does |
|---|---|
| **Play / Pause** | one button; shows *Pause* while running, *Resume* when held |
| | Selecting a **different** clip releases the loaded one, so the button goes back to *Play* and presses it on the clip you are actually looking at. Editing the loaded clip's in/out does the same. |
| **Stop** | ends playback and rewinds to the start of the clip |
| **Scrub bar** | drag to jump anywhere inside the clip |
| **Time** | position / clip length |
| **Loop** | replay the clip when it reaches the end |
| **Mute** and **volume** | live, with no interruption to playback |

**Preview has sound.** Audio is decoded by ffmpeg into a Qt audio sink, so
volume changes apply instantly rather than needing a restart. If a source
has no audio track the panel says so and video plays on its own.

Everything responds immediately, including while the first frame is still
being decoded — stop measured at about 25 ms mid-playback.

**Audio is the master clock.** Video frames wait on the audio position
rather than on a wall clock, which is what keeps a long clip in sync;
measured drift was 0.00 s per second. Silence played while the sound is
still loading does not count as playback, so the picture never runs ahead
of the sound. On a slow PC a frame that is already late is skipped instead
of shown, so playback stays in sync rather than drifting into slow motion.
Scrubbing restarts the decode at the new offset, because ffmpeg cannot seek
in place. Switching to another tab pauses the preview.

**Reset** (next to Add) returns to a single clip with the zoom fitted and
keyframe results cleared, keeping the loaded video.

It works the same for a local file and for a URL — for a URL, a small
progressive stream is resolved once and previewed from, so nothing large is
downloaded.

The preview is a throwaway low-resolution render produced by ffmpeg; it has
no bearing on the clip you get, which is always a lossless copy. Decoding is
done by ffmpeg rather than a media framework precisely so AV1 and VP9
preview correctly — Windows' own decoder handles neither — and Qt is used
only to put the frames on screen and the sound through the speakers.

Audio needs **PySide6-Addons** (installed by `setup.ps1`). Without it the
preview still works, with the volume controls disabled.

### Zoom

On a long video a 30-second clip is a sliver. **Zoom −/+** stretches the
timeline horizontally and the view scrolls sideways, so you can place an edge
to the second. **Fit** returns to the whole video. **Rows −/+** makes the
clip lanes taller or shorter, which helps when you have many overlapping
clips. The whole page scrolls.

### Custom clips — the Mode switch

*New in 1.1.0-alpha; not in the 1.0.6 release.*

Lossless clips are exact copies: instant, and nothing about the picture can
change. When you want a clip in another shape or size — 9:16 for Shorts,
Reels and TikTok, a square, a 1080p cut-out of a 4K video — flip **Mode** at
the top of the Clips tab to **Custom clips**. The loaded video and your clips
come along; flip back and they return. Every source, the link box, the
timeline, the table and the preview work exactly as on the lossless page.

Custom clips are the one thing anYTrim does that is **not** lossless: each
clip is re-rendered on your computer as an H.264 `.mp4`. A red note on the
page says so.

Ways in: flip the switch with a video already loaded, open a file or paste a
link in custom mode, or fetch a link on the Download tab and press
**Custom clip…**.

**Click and go:** every clip starts as a centred, full-height 9:16 at the
resolution your PC is set up for. Press **Create** and you are done.

**Every clip can be different.** Select a clip in the table or on the
timeline, then set it on the bar above the preview:

| Control | What it does |
|---|---|
| **9:16 · 1:1 · 4:5 · 16:9** | Locks the crop to that shape. |
| **Original** | Keeps the whole frame in the source's own shape (resize only). |
| **Free** | Unlocks the crop, so any edge moves on its own. |
| **Resolution** | The clip's short side: 480p, 720p, 1080p (and 1440p on a high-end PC). 9:16 at 1080p is exactly 1080×1920. |
| **Zoom** | Zooms the crop in and out; so does the mouse wheel. |
| **Frame / Result** | Frame shows the whole picture with the crop on it; Result shows only what the finished clip will contain. |
| **Reset** | The largest crop of this shape, centred. Double-click the preview does the same. |
| **Apply to all** | Gives every clip this clip's shape, crop and resolution. |

On the preview, **drag inside** the crop to move it and **drag a corner or
an edge** to resize it. The IN/OUT thumbnails show the same crop, so you can
frame a clip before pressing Play. The crop follows the real picture, so a
4:3 or portrait source is framed correctly inside its black bars.

New clips copy the selected clip's settings, so set the first one up and the
rest follow. The **Output** column of the table shows each clip's shape and
exact size, and says **upscaled** when you ask for more pixels than the crop
holds (the clip will look softer and take longer).

Keys after clicking the clip table or the timeline: **Space** plays or stops, **I** / **O** set
the selected clip's IN / OUT at the playhead, **Delete** removes it.
Right-click a clip for **Duplicate** and **Remove**. These work on the
lossless page too.

#### Sized for your PC

The page checks your computer when it opens — processor cores, memory, and
whether its graphics chip has a working video encoder — and shows what it
found under the title. **Auto** (the default) uses what it recommends; you
can override it with **Low-end PC** or **High-end PC**.

| | Clips per batch | Resolution | Frame rate | Rendering at once | Link source |
|---|---|---|---|---|---|
| **High-end** — 8+ cores and 16 GB, or 4+ cores, 8 GB and a graphics encoder | up to 10 | 1080p (up to 1440p) | as the source | two | up to 1440p VP9 |
| **Low-end** — anything else that meets the minimum | up to 5 | 720p (up to 1080p) | capped at 30 | one, using half the cores | up to 1080p H.264 |
| **Below the minimum** — fewer than 2 cores or under 4 GB | up to 2 | 720p | capped at 30 | one, using half the cores | up to 1080p H.264 |

On a PC below the minimum the page says custom clips are not recommended:
lossless clips work fine there.

- A graphics encoder (NVIDIA, Intel Quick Sync or AMD) is used when one
  works, which is much faster and leaves the processor free. If it fails
  mid-clip, the clip is rendered again on the processor automatically.
- From a link, only the clip's own seconds are downloaded, at the quality
  in the table above, then re-rendered. A 4K60 AV1 stream is never fetched
  for a 720p clip.
- The IN point is **exact** — re-rendering removes the keyframe snap, so
  there is no **Check keyframes** button here.
- Files are named `… custom.mp4`, beside your normal clips. History shows
  them as **Custom clip** with their shape and resolution.
- Rendering runs at low priority, so the PC stays usable. Downloads in the
  queue are not held back by the render limit. **Check minimum
  requirements** jumps to the full list at the bottom of the page.

### Where clips are saved

**Save to** on the Clips page sets the parent folder for the clips. It is the
same folder as **Save to** on the Download page and **Folder** in Settings:
change it in any of the three and all three follow, and anYTrim remembers it
the next time it opens.

Each clip gets its own colour and its own **lane** on the timeline. Drag an
end to move that edge, drag the middle to slide the whole range. Or type
exact times into the **In** and **Out** cells — `90`, `1:30`, `1:02:03.5` are
all accepted.

**Ranges may overlap freely.** 0:10→0:50 and 0:20→1:00 is a perfectly normal
setup and gives you two clips; the separate lanes are what keeps overlapping
ranges readable. Untick **On** to skip a clip without deleting it.

### Where clips go

Every clip from one video lands in a folder named after it:

```
C:\Users\you\Downloads\
└─ Conference Keynote 2026 clips\
   ├─ Conference Keynote 2026 01 0-12-40_0-14-02.mkv
   └─ Conference Keynote 2026 02 0-31-05_0-32-18.mkv
```

The title is trimmed to 40 characters at a word boundary, illegal filename
characters are stripped, and each clip carries its number and its range.
Local clips keep the source container (an `.mkv` source gives `.mkv` clips),
because a stream copy back into the same container is always valid — forcing
`.mp4` can reject Opus audio.

### Why the IN point moves — and the "Really starts at" column

A compressed video can only *start* decoding at a keyframe. A lossless cut
therefore begins at the nearest keyframe **at or before** your IN point. The
OUT point is frame accurate, because trailing packets are simply dropped.

You cannot have both bit-identical output and a frame-accurate IN point on
long-GOP video. Anything that offers you both is re-encoding and not saying
so. anYTrim chooses bit-identical.

**Check keyframes** (local sources only) works out the real start for each
clip and fills in the **Really starts at** column — for example
`09:57.400 (+2.60s earlier)`. It runs automatically when you press Create,
so the clip's length is measured from the *snapped* start and your OUT point
still lands exactly where you asked.

On a 4-hour file this takes under a second per clip: ffprobe reads only a
20-second window around each cut rather than scanning the file.

For URL sources the snap happens server-side inside yt-dlp and cannot be
measured in advance, so expect a clip to start up to a few seconds early.

### Proof that nothing is re-encoded

The command anYTrim builds is a stream copy and names no encoder:

```
ffmpeg -ss <keyframe> -i <source> -t <duration> \
       -map 0:v:0 -map 0:a? -map 0:s? -c copy \
       -avoid_negative_ts make_zero -map_chapters -1 <out>
```

Verified on the real 4K60 AV1 master: the clip's `codec_name`, `profile`,
`width`, `height`, `r_frame_rate` and `pix_fmt` all match the source exactly,
and the first 400 video packets have **byte-for-byte identical sizes** to the
same window of the source. A re-encode cannot produce that.

For URL clips, yt-dlp is given `--download-sections` and deliberately **not**
`--force-keyframes-at-cuts` — that flag re-encodes the cut edges to hit exact
frames, which is precisely the quality loss clipping is meant to avoid.

### Notes

- Clips appear in the **Queue** like any other job, and in **History**
  afterwards, so Show / Open / Delete all work on them.
- Overlapping URL clips fetch their overlapping bytes twice, since each clip
  is its own request. If you plan several overlapping clips from one video,
  downloading it once and clipping locally is cheaper.
- A URL clip uses yt-dlp's ffmpeg downloader, which cannot resume. Pausing
  one restarts it from the beginning of that range. Local clips are fast
  enough that it does not matter.

---

## 7. The Queue

Every item is a card with its own progress bar, speed, ETA and controls.

| State | Controls |
|---|---|
| Downloading | Max speed + **Apply**, **Restart**, **Pause**, **Cancel** |
| Stalled | same, with an amber bar and a "no data for Ns" message |
| Paused | Max speed + **Apply**, **Resume**, **Cancel** |
| Queued | Max speed + **Apply**, **Pause**, **Cancel** |
| Failed | Max speed + **Apply**, **Retry**, **Cancel** |
| Done | **Show** (opens Explorer with the file selected) |

**Pause all** / **Resume all** / **Clear finished** act on everything, and
**At once** changes the concurrency limit live.

### Changing speed mid-download

Each card has a **Max speed** box with an **Apply** button beside it. Typing
or stepping the number does nothing on its own; **Apply** lights up once the
value differs from what is in force, and commits it.

It works that way on purpose. Applying a cap has to restart the yt-dlp
process (see below), so auto-applying on every change would fire a restart on
every keystroke and arrow press. Pressing Enter in the box applies too.

What happens on Apply: `--limit-rate` is fixed for the life of a yt-dlp
process, so the only way to change it is to relaunch. anYTrim stops the process
and starts a new one immediately; because the `.part` file is already on disk,
it resumes from where the old one stopped. The cost is a reconnect, not a
re-download. The card reads *"Reconnecting — continues from the .part file…"*
while this happens.

**Pause and Cancel work during that window.** If you press either while a
speed change is being applied, the pending relaunch is abandoned and your
click wins.

### Stuck downloads

yt-dlp can stay alive but silent — a throttled or wedged connection produces
no error, so nothing fails and nothing retries. anYTrim watches for this: after
**20 seconds with no progress** a running card turns amber and reads
*"Stalled — no data for Ns … press Restart to reconnect"*.

**Restart** kills that yt-dlp process and starts a fresh one, which resumes
from the `.part`. It is available on any running download, not just visibly
stalled ones, and on paused or failed items it simply resumes them.

`0` means unlimited for that link. Note this is a *per-link* value, not a
fallback — setting a link to 0 means "no cap for this one" even if the global
default in Settings is 20 Mbps.

### Units

Speeds are in **Mbps** (megabits per second — what a speed test reports).
yt-dlp wants bytes per second, so anYTrim converts:

```
bytes/sec = Mbps × 125,000
```

20 Mbps → `--limit-rate 2500000`, which displays as roughly 2.5 MB/s.

---

## 8. Resumable downloads

yt-dlp writes to a `.part` file and is invoked with `--continue`. On restart
it checks the existing `.part` size and asks the server for only the remaining
bytes via an HTTP Range request.

Measured on a real interrupted 4.83 GB download:

```
leg 1 left on disk : 245.4 MB  (257,324,335 bytes)
leg 2 resumed at   : 245.4 MB  (257,325,359 bytes)   ← 100.0%, not zero
```

**Across app restarts, too.** Anything still downloading when anYTrim closes is
recorded as *paused*; next launch it reappears in the Queue, ready to resume
from its `.part`.

### How pause works under the hood

The Windows `yt-dlp.exe` is a **PyInstaller one-file build**: the process that
starts is only a bootloader, which unpacks itself and runs the real
interpreter as a *child*. Calling `terminate()` kills the bootloader while the
child keeps downloading — and holds the output pipe open, so the app would
hang waiting for output that never ends. anYTrim kills the whole process tree
(`taskkill /F /T`), so pausing is immediate.

### One honest caveat

Because the stop is a forced kill, yt-dlp cannot flush its last write buffer,
so up to a few hundred KB that were downloaded but not yet written are fetched
again on resume. It never corrupts the file — resume works from the real
on-disk size — but pausing and resuming in rapid succession makes little
forward progress.

**Cancel** removes the item from the queue but **leaves the `.part` on disk**.
Delete it from the download folder if you want the space back.

---

## 9. History

Everything ever queued is recorded, permanently, in
`%APPDATA%\anYTrim\history.json` — including items whose file you later
deleted. That is the point: history is a record of *what you downloaded*, not
an index of *what is on the drive*.

| Status | Meaning |
|---|---|
| **Done** | completed, file is on disk |
| **File missing** | completed once, but the file is no longer there |
| **Paused** | interrupted, `.part` may still exist |
| **Failed** | yt-dlp errored; the message is on the row's tooltip |
| **Cancelled** | you stopped it |

Search by title or URL, and filter by status.

**Selecting rows.** Each row has a **tick box** — tick as many as you like
and every toolbar action applies to all of them. **Tick all** / **Clear
ticks** (or Ctrl+A) do the lot. If nothing is ticked, the actions fall back
to whatever rows are highlighted, so a single click still works.

Ticks and highlights both survive the table refreshing in the background, so
they no longer get wiped while a download is running.

Deleting an entry that is still live in the **Queue** cancels that job too,
so the two never drift apart, and the counts in the navigation bar update
immediately.

Then use the toolbar or right-click:

| Action | Does |
|---|---|
| **Open file** | opens it in your default player |
| **Show in folder** | Explorer, with the file selected |
| **Copy link** | the original URL(s) to the clipboard |
| **Download again** | re-queues with the **same settings as before** |
| **Edit && download** | sends the URL back to the Download page so you can **change** resolution, format, codec or speed first |
| **Delete…** | see below |

### Re-downloading something you deleted

This is the main reason history keeps missing files. Select a **File missing**
row and either:

- **Download again** — identical settings, straight into the queue, or
- **Edit && download** — re-fetch the video and pick different settings (maybe
  you want 1080p this time instead of 4K).

A different format of a video you already have in that folder is saved as
`… (2).mkv`, `… (3).mkv` and so on, beside the first. The same format again
reuses its own file.

### Deleting

**Delete…** (toolbar, right-click, or the Delete key) always asks, IDM-style:

- unticked (default) → **removes the history entry only**, file untouched
- ticked → **also deletes the file(s) from disk**, which cannot be undone

The dialog spells out exactly what is on disk for the selection — finished
files and partial `.part` files counted separately. The tick box is **always
available**: with nothing found it is simply a no-op, rather than being
greyed out and leaving you no way to ask.

Partial files count. An interrupted download leaves a `.part` that can be
gigabytes; deleting only the finished files would have stranded those, so
**Also delete those files** removes both.

A file another row still points to is kept. **Download again** writes to the
same path as the original, so deleting the old row never takes the new
download's file with it.

Works on one row or a whole multi-selection.

---

## 10. Audio-only downloads

Set the mode to **Audio only**, then pick **Settings → Audio-only format**:

| Setting | Result | Re-encoded? |
|---|---|---|
| **`original`** | saved exactly as YouTube sent it (`.webm` Opus, `.m4a` AAC) | **no** |
| `opus` / `m4a` | extracted/converted by ffmpeg | only if the source differs |
| `mp3` | re-encoded at best VBR | **yes** |
| `flac` / `wav` | re-encoded to a lossless container | no further loss, but no gain |

**Use `original` unless something downstream demands otherwise.** Everything
YouTube serves is already lossy; Opus → MP3 decodes and re-encodes, losing a
little more. FLAC/WAV is lossless *from that point on* but cannot recover what
the original encoder discarded — it just makes a far bigger file.

---

## 11. Picking formats well

### YouTube has no H.264 above 1080p

Above 1080p you get **VP9** and **AV1** only. If you need H.264, you are
capped at 1080p.

| You want | Pick |
|---|---|
| Maximum quality / archival | 2160p AV1 (or VP9) |
| Straight into Premiere Pro | 1080p60 H.264 |
| Smallest file at a resolution | AV1 |
| Maximum player compatibility | H.264 |

AV1 needs a reasonably recent decoder. Most GPUs from 2022 onwards decode
it in hardware, and the 2023 releases of the major editors can import it.

### Why the top row isn't the highest bitrate

YouTube exposes some resolutions twice: DASH (real download, exact size known)
and HLS (`m3u8`, used for live). The HLS variant advertises a peak `tbr` that
is pure fantasy — on the test video, 4K HLS claimed **79.6 Mbps** against the
real DASH stream's **15.1 Mbps**, and listed no size at all. Sorting on
bitrate alone would put a worse, unmeasurable stream first, so anYTrim ranks
DASH above HLS at equal resolution.

### Why 117 kbps Opus beats 129 kbps AAC

Opus is roughly **1.3× as efficient** as AAC at these rates, so the 117 kbps
Opus track genuinely sounds better. Comparing raw numbers picks the wrong one,
so anYTrim weights bitrate by codec efficiency. You can always override by
clicking the row you want.

---

## 12. Settings

Everything here is a **default for new links**. Each queued item carries its
own copy, so changing a default never rewrites what is already queued.

| Setting | Notes |
|---|---|
| **Folder** | where files land. Defaults to `Downloads`; whatever you pick here, or in **Save to** on the Download or Clips page, is remembered. |
| **Filename** | yt-dlp output template. `%(title).120B` truncates to 120 *bytes*, keeping long titles under Windows' path limit. |
| **Default speed cap** | Mbps, applied to new links only. |
| **Fragment threads** | parallel fragments within one download. Helps on HLS/live, barely matters on ordinary DASH. |
| **Downloads at once** | 1 / 2 / 3 / 5 / 10, default **3**. Anything past the limit waits in the queue. |
| **Video container** | `mkv` takes any codec combination; `mp4` is more portable but rejects Opus audio. |
| **Audio-only format** | see §9. |
| **Embedding** | metadata, thumbnail, chapters, subtitles — all via ffmpeg after download. Chapters are genuinely useful on long videos. |
| **Cookies from browser** | for age-gated or members-only video. **Close that browser first**, or it may hold its cookie database locked. |
| **Theme** | dark or light. |

Settings save immediately. Paths to both config files are shown on the page.

---

## 13. Building a standalone .exe

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

Produces `dist\anYTrim\anYTrim.exe`. Add `-Portable` to copy `yt-dlp.exe`,
`ffmpeg.exe` and `ffprobe.exe` in beside it — anYTrim looks for binaries next
to itself first, so that folder becomes self-contained and movable.

One-folder rather than one-file on purpose: one-file builds unpack ~150 MB of
Qt to a temp directory on every launch, which is slow and trips some antivirus
heuristics.

---

## 14. Troubleshooting

| Symptom | Fix |
|---|---|
| "yt-dlp was not found" | **Settings -> Toolchain -> Install missing tools**, or `winget install yt-dlp.yt-dlp`. Restart anYTrim afterwards. |
| "Requested format is not available" | `winget upgrade yt-dlp.yt-dlp`. Format ids rotate. |
| Sign-in / bot check on fetch | Settings → Cookies from browser → `chrome`. Close Chrome first. |
| HTTP 403 mid-download | The stream URL expired. **Retry** — it resumes from the `.part`. |
| Merging fails / no audio | ffmpeg not found. Check Settings → Toolchain. |
| mp4 fails where mkv works | mp4 cannot hold Opus reliably. Use mkv, or pick an AAC track. |
| Everything comes out 360p | "Include pre-merged formats" is on and you picked format `18`. |
| Slow right after resuming | YouTube throttles resumed range requests; yt-dlp reconnects automatically. |
| A download sits at the same % forever | After 20s of silence the card turns amber. Press **Restart** — it reconnects and resumes from the `.part`. |
| A URL clip looks stalled | A section download reports progress less often than a whole-file one, so the bar can sit still for a while and still be working. Give it a moment before restarting. |
| A URL clip restarts from zero when paused | Section downloads go through yt-dlp's ffmpeg downloader, which cannot resume. Local clips are instant, so prefer downloading once and clipping locally if you want several ranges. |
| Changing the speed box does nothing | By design. Press **Apply** (or Enter in the box) to commit it. |
| "Also delete those files" is greyed out | Nothing in the selection is on disk — no finished file and no `.part`. Removing the history entry is all there is to do. |
| Playlist fetch returns nothing | Private or region-locked. Try cookies. |
| A history row says "File missing" | You (or something else) deleted the file. Use **Download again**. |
| App won't start, no window | Run `.venv\Scripts\python.exe -m anytrim` (not `pythonw`) in a terminal to see the error. |

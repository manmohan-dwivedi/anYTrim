# Limitations, bottlenecks and known rough edges

An honest list. Everything here is either a real constraint with a reason,
or a thing that is not built yet. Nothing is hidden because it is awkward.

---

## Hard constraints

These are properties of the formats and tools involved. They are not bugs
and they will not be "fixed".

### The keyframe constraint

**A lossless cut can only start on a keyframe.** Your IN point moves back to
the nearest one — typically 1–6 seconds on YouTube material, sometimes more.
The OUT point is frame accurate, because trailing packets are simply
dropped.

You cannot have both bit-identical output and a frame-accurate IN point on
long-GOP video. Anything that offers you both is re-encoding and not saying
so. anYTrim chooses bit-identical and shows you the real start time in the
**Really starts at** column.

If you need frame-exact IN points, the honest answer is an all-intra
mezzanine (ProRes, DNxHR) in your editor — not something anYTrim should
pretend to do.

### No H.264 above 1080p

YouTube does not serve it. Above 1080p you get VP9 and AV1 only. If your
editor needs H.264, 1080p is your ceiling, and that is YouTube's decision,
not anYTrim's.

### URL clips cannot resume

Clipping from a URL uses yt-dlp's ffmpeg downloader, which has no resume.
Pausing one restarts that range from the beginning. Local clips are
effectively instant, so if you want several ranges from one video,
downloading it once and clipping locally is both faster and more robust.

### Overlapping URL clips re-fetch shared bytes

Each clip is its own request. Clips at 0:10–0:50 and 0:20–1:00 will download
the overlapping 30 seconds twice. Same advice: download once, clip locally.

### A forced stop can lose the last write buffer

Pause is a process-tree kill, so yt-dlp does not get to flush. Up to a few
hundred KB that were downloaded but not yet written are fetched again on
resume. It never corrupts the file — resume works from the real on-disk size
— but pausing and resuming in rapid succession makes little forward
progress.

---

## Performance bottlenecks

Where the time actually goes. Measured on a mid-range 2023 laptop against a
four-hour 4K60 AV1 source; your numbers will differ, the shape will not.

| Operation | Cost | Bound by |
|---|---|---|
| Probe a URL | ~5 s | Network round trips to YouTube |
| Probe a playlist (flat) | ~5 s total | One request |
| Probe each playlist video | ~5 s **each** | Why presets exist — see below |
| Local clip, 30 s out of 27 GB | ~0.1 s | Disk |
| Keyframe lookup | <1 s per clip | ffprobe reads a 20 s window only |
| Preview decode, 4K60 AV1 → 480×270 | 4.6× real time | CPU (dav1d) |
| Download | Your connection | Network, then YouTube's throttling |

### Playlist probing is the big one

Getting the exact format list for a video costs about five seconds. A
200-video playlist would therefore take ~17 minutes just to populate the
table.

That is why playlists use **quality presets** rather than exact format ids:
a preset is resolved by yt-dlp at download time, so no probing is needed.
You can still pick exact streams for any single row on demand.

### Hardware decoding does not help the preview

This was tried and measured, then removed. 3 s of 4K60 AV1 scaled to
480×270 decodes in ~0.65 s in software (4.6× real time). Through
`av1_cuvid` it measured ~4.2× — slightly *slower*, because dav1d is already
heavily threaded and the GPU path adds setup cost.

The seam is still in `preview.decoder_args()` with that note, in case it
becomes worthwhile on different hardware.

### More parallel downloads is usually worse

The default is 3. Past that you are mostly splitting the same bandwidth and
giving YouTube more reason to throttle you. The limit goes to 10 because
some people have the pipe for it, not because it is generally a good idea.

### Memory

The app idles around 160–170 MB — Qt's floor, essentially. Previewing adds
a few MB of frame buffers. Clip timelines and history are cheap; history is
capped at 5,000 entries.

---

## Not built yet

Honest gaps, roughly in order of how often they would matter.

- **Windows only** (the desktop app; phones have
  [anYTrim for Android](../README.md#-on-android)). Most of `core/` is
  portable, but `core/tools.py` looks
  in winget directories and the process-tree kill uses `taskkill`. Linux
  and macOS would mostly be those two files plus testing.
- **The queue does not survive a restart.** History does, and interrupted
  downloads come back as *paused* and resume from their `.part` — but the
  pending queue order is not saved.
- **No "every N seconds" on the CLI.** The GUI has the sequential clip
  generator; the CLI makes you pass each `--range`.
- **No scheduling or watch-folder.** Nothing polls a channel for new
  uploads.
- **No subtitle editing.** Subtitles can be embedded, not viewed or edited.
- **Preview is video + audio only.** No waveform, no frame stepping, no
  per-frame scrubbing.
- **Playlist rows are not probed in the background.** They could be, between
  user actions, to fill in exact formats without you asking.
- **yt-dlp from winget, pip or scoop is not updated automatically.** anYTrim
  updates only the copy it installed beside itself; one from a package
  manager stays with that manager (`winget upgrade yt-dlp.yt-dlp`).

---

## Things that commonly look like bugs

| Symptom | Actually |
|---|---|
| Clip starts earlier than asked | Keyframe snapping. Working as designed; see above. |
| "Requested format is not available" | yt-dlp is stale. **Settings → Toolchain → Re-check / repair tools** updates it. |
| Download slows right after resuming | YouTube throttles resumed range requests. yt-dlp reconnects. |
| 4K file will not scrub in Premiere | Long-GOP AV1. Use proxies or a mezzanine. |
| mp4 output fails where mkv works | mp4 cannot hold Opus reliably. Use mkv or pick an AAC track. |
| Everything downloads at 360p | "Include pre-merged formats" is on and format `18` got picked. |
| CLI prints nothing in a terminal | The exe is GUI-subsystem; it attaches to the parent console, so output can land after the prompt returns. Piped output is unaffected. |

---

## Security and privacy notes

- anYTrim's network requests of its own are the update checks at start-up:
  one HTTPS request to api.github.com carrying a User-Agent of
  `anYTrim/<version>` and nothing else — no identifier, no settings,
  nothing about your downloads — and `yt-dlp -U` on the copy of yt-dlp
  anYTrim installed, which asks GitHub for yt-dlp's latest release and
  checks it against its published SHA-256 sums. Untick **Settings → About &
  support → Check for updates to anYTrim and yt-dlp when anYTrim starts**
  and anYTrim makes no request of its own until you press a button.
  Everything else goes through yt-dlp and ffmpeg.
- `install-tools.ps1` checks every file it downloads (yt-dlp, FFmpeg,
  Deno) against the SHA-256 its publisher lists beside it. A file whose
  checksum is missing or does not match is deleted, never installed; the
  script then tries the next source, and winget, which checks its own.
- An update is downloaded only when you choose to install it, and its
  installer is run only if its SHA-256 matches the checksum published with
  the release. A mismatch is deleted, not run.
- No telemetry, no analytics.
- **Cookies**: the browser-cookie option hands yt-dlp access to your
  browser's cookie store for the chosen site. That is how age-gated and
  members-only video works, and it is real access — only enable it when you
  need it.
- History records URLs and file paths in plain JSON under `%APPDATA%`. If
  that matters to you, clear it from the History page.

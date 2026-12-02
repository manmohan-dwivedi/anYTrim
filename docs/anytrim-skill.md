---
name: anytrim
description: Download videos and cut lossless clips with anYTrim. Use when the user wants to download a YouTube (or other) video or playlist, extract audio, cut one or more clips from a video — whether a URL or a file already on disk — check what resolutions and formats a link offers, find where a lossless cut will really start, or review download history. Triggers on phrasing like "download this video", "grab the audio from", "clip from 1:20 to 1:45", "make 10 clips of 45 seconds", "what resolutions does this have", "cut this file".
---

# anYTrim

A Windows desktop app with a full command line. You drive the command line;
the GUI is for the human.

Clips are **never re-encoded** — every cut is a stream copy. Say so when it
matters, and never offer to "re-encode for accuracy" without flagging the
quality cost.

## Finding the command

Try these in order and reuse whichever works:

1. `anytrim` — on PATH if the installer's PATH task was selected.
2. `"%LOCALAPPDATA%\Programs\anYTrim\anYTrim.exe"` — default install location.
3. `python -m anytrim` — from a source checkout, using its `.venv`.

Confirm with `<cmd> info --json` before doing real work. It reports whether
yt-dlp and ffmpeg were found, the download folder, and where settings and
history live. If `ok` is false, tell the user what is missing rather than
guessing.

## Always use `--json`

Every command accepts `--json`, which puts one JSON document on **stdout**
and nothing else. Progress goes to stderr. Parse stdout; show the user a
summary, not raw JSON.

Exit codes: `0` success, `1` failure, `2` bad usage.

## Commands

```
anytrim info --json
anytrim formats <url> --json
anytrim download <url> [--quality …] [--codec …] [--mode …] [--out DIR] --json
anytrim clip <url-or-file> --range IN-OUT [--range …] [--out DIR] --json
anytrim keyframes <file> --at <time> --json
anytrim history [--state …] [--query …] --json
```

`--quality` is `best | 2160 | 1440 | 1080 | 720 | 480 | 360`
`--codec` is `any | h264 | av1 | vp9` — a *preference*, not a filter, so a
video missing that codec still downloads at the next best.
`--mode` is `both | video | audio`.
Times accept `90`, `1:30`, `1:02:03.5`.

## How to work

**Check before you act.** Run `formats` first when the user has not said
what quality they want, and tell them the realistic options. Above 1080p
YouTube only serves VP9 and AV1 — there is no H.264. If they need H.264 for
an editor, 1080p is the ceiling.

**Confirm anything large or long.** A 4-hour 4K download is tens of
gigabytes. State the estimated size from `formats` and ask before starting.

**Use `--dry-run`** on `download` and `clip` when the user's request is
ambiguous, or when you want to show the plan before committing. It reports
exactly what would be written, including each clip's real start time.

**Prefer clipping a local file.** If the video is already downloaded,
clipping is a stream copy that finishes in well under a second. Clipping
from a URL re-fetches each range separately, so overlapping clips download
their shared bytes more than once. Check `history --json` for an existing
local copy before fetching again.

## The keyframe caveat — explain this, do not hide it

A lossless cut can only *start* on a keyframe, so a clip's IN point moves
back to the nearest one (often 1–6 seconds). The OUT point is exact.

`clip` resolves this automatically for local files and reports
`actual_start` per clip. If the user needs a frame-exact IN point, tell them
plainly that it requires re-encoding, which anYTrim does not do, and that a
mezzanine render in their editor is the usual answer.

Use `keyframes <file> --at <time>` to answer "where would this actually
start?" without cutting anything.

## Recipes

Ten 45-second clips back to back from a local file:

```bash
anytrim clip "D:\video.mkv" \
  --range 0:00-0:45 --range 0:45-1:30 --range 1:30-2:15 \
  --json
```

Build the ranges yourself — there is no "every N seconds" flag on the CLI.
Cap it at 20 ranges per invocation.

Audio only, untouched:

```bash
anytrim download "<url>" --mode audio --json
```

`original` keeps the stream exactly as served (no re-encode). Only convert
to mp3 if the user asks for mp3 specifically, and mention it re-encodes an
already-lossy source.

Find what was downloaded but has since been deleted:

```bash
anytrim history --state missing --json
```

## Output locations

Clips always land in `<download folder>/<short video title> clips/`. The
`clip` result gives the exact folder and each file path — quote those back
rather than reconstructing them.

## Boundaries

- Downloading someone else's video for redistribution is the user's call and
  their responsibility. Do not advise on circumventing paywalls, DRM, or
  age/members-only gating beyond the app's own documented cookies option.
- Do not delete files. `history` has no delete command for exactly that
  reason; removal is a deliberate action in the GUI.
- Never invent a file path or a result. If a command fails, show the user
  the `error` field.

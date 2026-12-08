# Using anYTrim with Claude

anYTrim ships a complete command line, so Claude (or any script) can drive
everything the window does without a display attached. This document covers
how to set that up, what the machine interface guarantees, and what to
expect.

---

## 1. Install the skill

The skill lives at [`docs/anytrim-skill.md`](anytrim-skill.md). It teaches
Claude the commands, the output contract, and — importantly — the keyframe
caveat, so it explains clipping honestly rather than guessing.

### Option A - available everywhere (recommended)

Copy it into your user skills directory, and Claude uses it in every
session:

```powershell
$dest = "$env:USERPROFILE\.claude\skills\anytrim"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Invoke-WebRequest `
  "https://raw.githubusercontent.com/manmohan-dwivedi/anYTrim/main/docs/anytrim-skill.md" `
  -OutFile "$dest\SKILL.md"
```

From a checkout instead:

```powershell
Copy-Item ".\docs\anytrim-skill.md" "$dest\SKILL.md" -Force
```

Confirm with `/skills`, or by asking *"what skills do you have for
downloading video?"*

### Option B - one project only

Put the same file at `.claude/skills/anytrim/SKILL.md` inside whichever
project you want it in. It is picked up automatically for that project
and nowhere else.

### Option C - no skill at all

The CLI is self-describing. `anytrim --help` and `anytrim <command> --help`
are written to be read by a model, and `anytrim info --json` reports the
environment. Pointing Claude at this document is enough.

---


## 2. Make the command reachable

Claude needs to be able to run `anytrim`. In order of preference:

| How | Command |
|---|---|
| Installer, with the PATH task ticked | `anytrim` |
| Installer, PATH not ticked | `"%LOCALAPPDATA%\Programs\anYTrim\anYTrim.exe"` |
| Source checkout | `.venv\Scripts\python.exe -m anytrim` |

Verify:

```powershell
anytrim info --json
```

`ok: true` means yt-dlp was found, which is enough to list formats and to
download anything that needs no merging. `complete: true` is the stronger
claim: yt-dlp, ffmpeg **and** a JavaScript engine are all present. Check
`complete` before clipping, before any download that merges a separate
video and audio stream, and before touching YouTube at all -- YouTube sets
a JavaScript challenge that yt-dlp has to execute, and with no engine every
YouTube URL fails. The JSON names whichever is missing.

> The packaged `anYTrim.exe` is built for the Windows GUI subsystem so that
> double-clicking it does not flash a console. When a script or Claude runs
> it, output is captured through a pipe and behaves normally. Typing it
> directly into a terminal is the awkward case — it attaches to the parent
> console, so output can appear after the prompt returns.

---

## 3. The machine interface

Three guarantees, which the skill relies on:

1. **`--json` puts exactly one JSON document on stdout** and nothing else.
2. **Progress and chatter always go to stderr.** stdout stays parseable.
3. **Exit codes mean something.** `0` success, `1` failure, `2` bad usage.

`--json` works before or after the subcommand — `anytrim --json clip …` and
`anytrim clip … --json` are equivalent.

### Commands

```
anytrim info                                     environment and paths
anytrim formats <url>                            every stream on offer
anytrim download <url> [--quality …] [--codec …] [--mode …] [--out DIR]
anytrim clip <url-or-file> --range IN-OUT [--range …] [--out DIR]
anytrim keyframes <file> --at <time>             where a cut would really start
anytrim history [--state …] [--query …]          what has been downloaded
```

`--quality`: `best 2160 1440 1080 720 480 360`
`--codec`: `any h264 av1 vp9` (a preference, not a filter)
`--mode`: `both video audio`
Times: `90`, `1:30`, `1:02:03.5`. Ranges: `--range 1:00:00-1:00:30`.

### `--dry-run`

`download` and `clip` both take it. Nothing is written; you get the full
plan including each clip's real start time after keyframe snapping. This is
the right thing for Claude to run first when a request is ambiguous.

```powershell
anytrim clip "D:\video.mkv" --range 1:00:00-1:00:20 --dry-run --json
```

```json
{
  "ok": true,
  "dry_run": true,
  "folder": "C:\\Users\\you\\Videos\\anYTrim\\My Video clips",
  "clips": [
    {
      "index": 1,
      "start": 3600.0,
      "end": 3620.0,
      "actual_start": 3596.783,
      "output": "C:\\Users\\you\\Videos\\anYTrim\\My Video clips\\My Video 01 1-00-00_1-00-20.mkv"
    }
  ]
}
```

Note `actual_start`: the cut really begins 3.2 s before the requested IN
point, because that is where the nearest keyframe is.

---

## 4. Things worth telling Claude

The skill already covers these; they are repeated here for anyone writing
their own automation.

- **Probe before choosing.** Run `formats` when the user has not specified
  quality. Above 1080p there is no H.264 — if they need it for an editor,
  1080p is the ceiling.
- **Confirm large jobs.** A 4-hour 4K download is tens of gigabytes.
  `formats` gives exact sizes; quote one before starting.
- **Prefer local clipping.** If `history --state completed` already has the
  file, clipping it is a sub-second stream copy. Clipping from a URL
  re-fetches each range, and overlapping ranges fetch shared bytes twice.
- **Explain the keyframe snap** rather than hiding it. Frame-exact IN points
  would require re-encoding, which anYTrim does not do.
- **Cap at 20 ranges** per `clip` invocation.

---

## 5. Worked examples

**"Download this at 1080p in a format Premiere likes"**

```powershell
anytrim download "<url>" --quality 1080 --codec h264 --json
```

**"Pull just the audio, don't re-encode it"**

```powershell
anytrim download "<url>" --mode audio --json
```

The default audio format is `original`, which saves the stream exactly as
served.

**"Make me three clips from the file I already have"**

```powershell
anytrim clip "D:\gameplay.mkv" `
  --range 10:00-10:45 --range 25:30-26:15 --range 1:02:00-1:02:40 `
  --json
```

All three land in `<download folder>\gameplay clips\`.

**"Only grab 30 seconds from the middle of this 4-hour video"**

```powershell
anytrim clip "<url>" --range 2:00:00-2:00:30 --quality 1080 --json
```

Only that range is downloaded; the rest is never fetched.

**"What have I downloaded that's gone missing?"**

```powershell
anytrim history --state missing --json
```

---

## 6. Setting up for contribution with Claude

If you want Claude helping you work *on* anYTrim rather than with it:

```powershell
git clone https://github.com/manmohan-dwivedi/anYTrim.git
cd anytrim
powershell -ExecutionPolicy Bypass -File setup.ps1
claude
```

Useful context to give it at the start of a session:

- `CONTRIBUTING.md` — the structural rules, especially *no Qt in `core/`*
  and *clips are never re-encoded*.
- `docs/ARCHITECTURE.md` — how a download flows through the system.
- `docs/LIMITATIONS.md` — so it does not propose "fixing" a deliberate
  constraint.

Ask it to run `python tests\test_core.py` after any change; the suite is 111
checks and takes about a second.

A reasonable opening prompt:

> Read CONTRIBUTING.md and docs/ARCHITECTURE.md first. I want to add
> `--every` and `--count` to `anytrim clip`, mirroring the GUI's sequential
> generator. Keep `core/` free of Qt, add a test, and run the suite.

---

## 7. Troubleshooting

| Symptom | Cause |
|---|---|
| `ok: false` from `info` | yt-dlp is missing. The JSON says so. |
| `complete: false` from `info` | ffmpeg or the JavaScript engine is missing. Clipping, merging or YouTube will fail; the JSON says which one. |
| `untrusted mount point` / `WinError 448` | yt-dlp reached for `node` through a version manager's junction (nvm4w, fnm) that Windows 11 24H2 refuses to follow. Fixed in 1.0.5, which hides such directories from yt-dlp; on an older build install Deno (`winget install DenoLand.Deno`) or use Settings -> Toolchain -> Install missing tools. |
| Nothing on stdout | You probably forgot `--json`; human output goes to stderr for progress but stdout for results. Check the exit code. |
| `unrecognized arguments: --json` | An old build. `--json` now works in either position. |
| JSON has trailing progress text | You merged stderr into stdout (`2>&1`). Don't — keep them separate. |
| "Requested format is not available" | Stale yt-dlp: `winget upgrade yt-dlp.yt-dlp`. |

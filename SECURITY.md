# Security policy

## Reporting a vulnerability

**Please do not open a public issue.**

Use GitHub's private reporting on this repository: **Security → Advisories
→ Report a vulnerability**. It is visible only to the maintainers.

What helps, in rough order of usefulness:

1. What an attacker can do with it — the impact, in one sentence.
2. The steps to reproduce it, precisely enough to follow.
3. The affected file and the commit or release you were on.
4. A proof of concept, if you have one.

What to expect:

- **Acknowledgement within a few days.** This is a small project; not
  always the same day, but you will not be left wondering.
- **A fix or an explanation.** If it turns out not to be a vulnerability,
  you will be told why rather than ignored.
- **Credit, if you want it.** Named in the advisory and the release
  notes, or anonymous — your choice.

There is no bounty. There is genuine gratitude, and a named credit.

## Scope

**In scope** — the desktop application:

- Anything that lets a crafted URL, filename, playlist title or settings
  value reach `yt-dlp` or `ffmpeg` as an **option** rather than as data.
  This is the sharpest edge in the program: both tools have options that
  run commands, and the URL box is filled from the clipboard.
- Path traversal through a video title into a file written outside the
  chosen folder.
- The single-instance socket: anything a local process can send it
  beyond asking for a window.
- The installer and `install-tools.ps1`: tampering with what gets
  downloaded, or where it is written.

**Out of scope:**

- Vulnerabilities in **yt-dlp** or **FFmpeg** themselves. Report those to
  their projects; anYTrim runs them as separate processes and ships
  neither.
- The SmartScreen warning on first run. It is expected, it is explained
  in the README, and it is a consequence of not paying for a
  code-signing certificate rather than a defect.
- Anything that needs an attacker to already have administrator rights
  or code execution on the machine.
- Reports from automated scanners with no demonstrated impact.

## Supported versions

The latest release only. This is a single-maintainer project; there is no
long-term support branch, and the honest answer is that a fix ships as a
new version rather than as a backport.

## What the application does not do

Useful context when judging a report: anYTrim has no account, no
telemetry and no licence check. Its one network request of its own is the
update check at start-up — a single call to GitHub's release API, which
Settings can switch off — and an update is downloaded only when you press
Update, then run only if its SHA-256 matches the published checksum. Everything it stores is a JSON history file
and a settings file in your own profile directory.

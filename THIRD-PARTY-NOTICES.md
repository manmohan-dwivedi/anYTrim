# Third-party notices

anYTrim is MIT-licensed. It is built on, and drives, software written by
other people under other licences. This file states which, and what those
licences require — of us, and of you if you redistribute a build.

---

## Bundled in the installer

### Qt for Python (PySide6) — LGPL v3

The desktop application is built with **PySide6**, the official Python
binding for the Qt framework, used here under the **GNU Lesser General
Public License version 3**. PySide6 and the Qt libraries it carries are
included in the installer and in the one-folder build.

The LGPL requires us to say so prominently, to supply the licence text,
and to leave you able to run the application against your own build of
Qt. We do:

- **Notice** — this file, and the About panel in the application.
- **Licence text** — <https://www.gnu.org/licenses/lgpl-3.0.html>, and
  the copies shipped inside the `PySide6` folder of an installed copy.
- **Relinking** — the build is deliberately **one-folder**, not
  one-file. The Qt DLLs and the `PySide6` package sit beside the
  executable as ordinary files, so you can replace them with your own
  build of the same version and run the result. A one-file build would
  have made that materially harder.
- **Source** — PySide6 and Qt sources are at
  <https://download.qt.io/official_releases/QtForPython/> and
  <https://download.qt.io/official_releases/qt/>.

We have **not** modified PySide6 or Qt.

### Python — PSF License

The Python runtime is embedded in the executable by PyInstaller, under
the Python Software Foundation License, which permits redistribution with
notice. <https://docs.python.org/3/license.html>

### PyInstaller — GPL with a bootloader exception

PyInstaller produces the build. Its licence carries an explicit exception
allowing the *output* to be distributed under any licence you choose, so
packaging anYTrim with it does not make anYTrim GPL.
<https://pyinstaller.org/en/stable/license.html>

---

## Fetched at install time, not shipped by us

These two do the real work. anYTrim never bundles them, never links
against them, and never ships a copy. Setup downloads them from their own
publishers onto your machine, and the application runs them as **separate
processes**, communicating over the command line and standard output.

That separation is deliberate and it is the reason anYTrim can be MIT
while driving a GPL program.

### FFmpeg — GPL v3 (the build we fetch)

Setup downloads a prebuilt Windows binary from
[BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) —
specifically a **GPL** build, which includes encoders and filters the
LGPL build leaves out.

- FFmpeg itself is LGPL v2.1+, with parts under GPL; a build configured
  with `--enable-gpl` is GPL as a whole.
- Because you download it and it runs as its own process, the GPL applies
  to that binary on your machine. It does not reach anYTrim.
- **If you redistribute anYTrim together with an FFmpeg binary**, that is
  a different act with different obligations, and you would need to
  satisfy the GPL for the FFmpeg you ship — including offering its
  source. Do not do this casually.
- Source and licence: <https://ffmpeg.org/legal.html>

### yt-dlp — Unlicense (public domain)

Setup downloads `yt-dlp.exe` from
[yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp). It is released into
the public domain under the Unlicense, which imposes no conditions.

---

## What this means if you fork or redistribute

| You do this | What you must do |
|---|---|
| Use anYTrim | Nothing. |
| Fork the source, MIT terms | Keep the MIT notice. |
| Redistribute your own installer | Keep this file and the LGPL notice for PySide6; keep the build one-folder so Qt stays replaceable. |
| Ship FFmpeg inside your installer | Satisfy the GPL for that binary, including a source offer. The default build does not do this, on purpose. |

---

## Trademarks

&ldquo;anYTrim&rdquo; and the project logo are not covered by the MIT
licence. You may fork the code; please do not present a modified build as
the official anYTrim.

Qt is a registered trademark of The Qt Company Ltd. FFmpeg is a trademark
of Fabrice Bellard. Neither endorses this project.

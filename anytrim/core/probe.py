"""Asking yt-dlp what a URL contains, without downloading it."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field

from .formats import Fmt, human_duration, parse_formats
from .settings import cookie_failure, without_cookies
from .tools import CREATE_NO_WINDOW, Toolchain


@dataclass
class MediaInfo:
    url: str
    video_id: str
    title: str
    uploader: str
    duration: float | None
    thumbnail: str
    formats: list[Fmt] = field(default_factory=list)
    is_live: bool = False
    was_live: bool = False
    chapters: list[dict] = field(default_factory=list)
    extractor: str = ""

    @property
    def duration_label(self) -> str:
        return human_duration(self.duration)


@dataclass
class PlaylistEntry:
    url: str
    title: str
    duration: float | None


class ProbeError(RuntimeError):
    """yt-dlp could not describe the URL. Message is yt-dlp's own stderr."""


def _explain(stderr: str, detail: str) -> str:
    """Turn yt-dlp's rawest failures into something a user can act on.

    yt-dlp's last stderr line is usually the right thing to show -- it is
    written for humans. The exception is an error that escaped from the
    operating system, which names a path the user never chose and asks
    nothing of them.
    """
    if "untrusted mount point" in stderr or "WinError 448" in stderr:
        return (
            "YouTube needs a JavaScript engine and yt-dlp could not start one. "
            "A Node version manager on this PC (nvm4w or fnm) has put a link on "
            "PATH that Windows refuses to follow. Open Settings -> Toolchain and "
            "press 'Install missing tools': that installs Deno, which anYTrim "
            "hands to yt-dlp directly."
        )
    if cookie_failure(stderr):
        return (
            "anYTrim could not read the browser cookies it was told to use. "
            "Open Settings → Cookies from browser and pick the empty entry, "
            "or the browser you are signed in with — and close that browser "
            f"first, it locks its cookies while open. ({detail})"
        )
    return detail


def _run_json(tools: Toolchain, args: list[str], timeout: int) -> dict:
    if not tools.ytdlp:
        raise ProbeError("yt-dlp was not found on this system.")

    cmd = [tools.ytdlp, "--no-warnings", *args]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, creationflags=CREATE_NO_WINDOW,
            env=tools.child_env(),
        )
    except subprocess.TimeoutExpired:
        raise ProbeError(f"yt-dlp timed out after {timeout}s.") from None

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        msg = stderr.splitlines()
        detail = msg[-1] if msg else f"yt-dlp exited {proc.returncode}"
        if cookie_failure(stderr) and "--cookies-from-browser" in args:
            # Most videos need no sign-in: try again without the cookies.
            return _run_json(tools, without_cookies(args), timeout)
        raise ProbeError(_explain(stderr, detail))

    text = (proc.stdout or "").strip()
    if not text:
        raise ProbeError("yt-dlp returned nothing.")

    # -J emits one compact JSON object. Parse the whole payload first --
    # splitting on newlines up front truncates any object whose fields
    # contain raw line breaks, which silently loses metadata.
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # -j / --flat-playlist style: one object per line. Take the first.
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue

    raise ProbeError("Could not parse yt-dlp's JSON output.")


def probe(tools: Toolchain, url: str, cookies_browser: str = "",
          timeout: int = 180) -> MediaInfo:
    """Fetch full metadata (including every format) for a single video."""
    args = ["-J", "--no-playlist"]
    if cookies_browser:
        args += ["--cookies-from-browser", cookies_browser]
    # "--" ends option parsing: a pasted string beginning with "-" is a
    # bad URL, never an option. Without it, "--exec <command>" pasted into
    # the URL box is obeyed rather than rejected.
    args += ["--", url]

    data = _run_json(tools, args, timeout)

    # If the URL was a playlist despite --no-playlist, use its first entry.
    if data.get("_type") == "playlist":
        entries = [e for e in (data.get("entries") or []) if e]
        if not entries:
            raise ProbeError("That playlist appears to be empty.")
        data = entries[0]

    return MediaInfo(
        url=data.get("webpage_url") or url,
        video_id=str(data.get("id") or ""),
        title=str(data.get("title") or "Untitled"),
        uploader=str(
            data.get("uploader") or data.get("channel")
            or data.get("uploader_id") or data.get("creator") or ""
        ),
        duration=data.get("duration"),
        thumbnail=str(data.get("thumbnail") or ""),
        formats=parse_formats(data.get("formats") or []),
        is_live=bool(data.get("is_live")),
        was_live=bool(data.get("was_live")),
        chapters=list(data.get("chapters") or []),
        extractor=str(data.get("extractor_key") or ""),
    )


def probe_playlist(tools: Toolchain, url: str, cookies_browser: str = "",
                   limit: int = 500, timeout: int = 180) -> list[PlaylistEntry]:
    """Cheaply list a playlist's videos (no per-video format probing)."""
    if not tools.ytdlp:
        raise ProbeError("yt-dlp was not found on this system.")

    cmd = [tools.ytdlp, "--no-warnings", "--flat-playlist", "-J",
           "--playlist-end", str(limit)]
    if cookies_browser:
        cmd += ["--cookies-from-browser", cookies_browser]
    cmd += ["--", url]

    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, creationflags=CREATE_NO_WINDOW,
            env=tools.child_env(),
        )
    except subprocess.TimeoutExpired:
        raise ProbeError(f"yt-dlp timed out after {timeout}s.") from None

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        lines = stderr.splitlines()
        if cookie_failure(stderr) and cookies_browser:
            return probe_playlist(tools, url, "", limit, timeout)
        raise ProbeError(_explain(stderr, lines[-1] if lines else "yt-dlp failed."))

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ProbeError(str(exc)) from exc

    if data.get("_type") != "playlist":
        return []

    out: list[PlaylistEntry] = []
    for e in data.get("entries") or []:
        if not e:
            continue
        link = e.get("url") or e.get("webpage_url")
        if not link:
            vid = e.get("id")
            link = f"https://www.youtube.com/watch?v={vid}" if vid else None
        if not link:
            continue
        out.append(PlaylistEntry(
            url=link,
            title=str(e.get("title") or "Untitled"),
            duration=e.get("duration"),
        ))
    return out


def looks_like_playlist(url: str) -> bool:
    low = url.lower()
    return ("list=" in low) or ("/playlist" in low) or ("/@" in low and "/videos" in low)

<#
  install-tools.ps1 — put yt-dlp, FFmpeg and Deno where anYTrim can find them.

  The setup program runs this automatically; you can also run it by hand at
  any time to repair or refresh a broken toolchain:

      powershell -ExecutionPolicy Bypass -File install-tools.ps1

  What it installs, and why those three files:

      yt-dlp.exe    resolves URLs to streams, downloads them, resumes
      ffmpeg.exe    merges video+audio, converts audio, cuts clips
      ffprobe.exe   reads durations, keyframes and stream details
      deno.exe      runs the JavaScript challenge YouTube now requires

  Deno is not optional. YouTube hands out a JavaScript puzzle that has to
  be executed before a video's stream URLs can be worked out, and yt-dlp
  needs a real engine to do it. With none installed, every YouTube link
  fails. Deno is a single binary that sandboxes by default, which is the
  right shape for running a script that came off a video page.

  Python is NOT needed. The packaged anYTrim.exe has its own interpreter
  frozen inside it; nothing on the machine has to provide one.

  Strategy, in order:

    1. Already present (beside the app, on PATH, or installed by winget)?
       Leave it alone. Nothing is downloaded twice.
    2. Download the official build straight from its publisher into the
       application folder. anYTrim looks beside its own .exe first, so this
       needs no PATH entry and no administrator rights.
    3. If that fails, fall back to winget.

  Binaries are fetched from the upstream projects rather than bundled into
  the installer. That keeps the download small, keeps yt-dlp current (it
  ships extractor fixes most weeks), and leaves the FFmpeg build's licence
  relationship where it belongs — between you and FFmpeg.

  The script always exits 0. A toolchain problem must never fail, or roll
  back, an otherwise good installation; anYTrim reports what is missing in
  Settings and can run this again from there.
#>

[CmdletBinding()]
param(
    # Where to place the binaries. Defaults to this script's own folder,
    # which during installation is the application directory.
    [string]$Dest = $PSScriptRoot,
    [switch]$Quiet,
    # Re-download even when a copy is already available.
    [switch]$Force
)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is ~10x faster
if (-not $Dest) { $Dest = (Get-Location).Path }

$logFile = Join-Path $env:TEMP 'anYTrim-tools-install.log'

function Say($msg, $colour = 'Gray') {
    "$(Get-Date -Format 'HH:mm:ss')  $msg" | Out-File $logFile -Append -Encoding utf8
    if (-not $Quiet) { Write-Host $msg -ForegroundColor $colour }
}

# TLS 1.2 is not the default on older Windows PowerShell hosts, and every
# download below is HTTPS.
try {
    [Net.ServicePointManager]::SecurityProtocol =
        [Net.SecurityProtocolType]::Tls12 -bor [Net.ServicePointManager]::SecurityProtocol
} catch { }

# ---------------------------------------------------------------------------
# Discovery — mirrors anytrim/core/tools.py so the two never disagree about
# whether a tool "exists".
# ---------------------------------------------------------------------------
# A junction or symlink is not a usable tool: Windows 11 24H2 refuses to
# traverse a reparse point created by a non-elevated process, so launching
# it dies with WinError 448. winget's Links directory is full of them.
# Counting one as "present" is how the repair button ends up doing nothing.
function Resolve-Usable([string]$path) {
    if (-not $path) { return $null }
    try {
        $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
    } catch { return $null }
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { return $null }
    return $item.FullName
}

function Find-Tool([string]$name) {
    $hit = Resolve-Usable (Join-Path $Dest "$name.exe")
    if ($hit) { return $hit }

    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) {
        $hit = Resolve-Usable $cmd.Source
        if ($hit) { return $hit }
    }

    $hit = Resolve-Usable (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\$name.exe")
    if ($hit) { return $hit }

    $packages = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    if (Test-Path -LiteralPath $packages) {
        foreach ($f in (Get-ChildItem $packages -Recurse -Filter "$name.exe" `
                        -ErrorAction SilentlyContinue)) {
            $hit = Resolve-Usable $f.FullName
            if ($hit) { return $hit }
        }
    }
    return $null
}

function Get-File([string]$url, [string]$outFile) {
    try {
        Invoke-WebRequest -Uri $url -OutFile $outFile -UseBasicParsing `
            -MaximumRedirection 5 -TimeoutSec 420
        return (Test-Path -LiteralPath $outFile) -and
               ((Get-Item -LiteralPath $outFile).Length -gt 0)
    } catch {
        Say "    download failed: $($_.Exception.Message)" 'DarkYellow'
        return $false
    }
}

function Install-ViaWinget([string]$id, [string]$name) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { return $false }
    Say "    trying winget ($id)..." 'DarkGray'
    try {
        winget install --id $id --source winget --exact `
            --accept-package-agreements --accept-source-agreements `
            --disable-interactivity --silent | Out-Null
    } catch { }
    return [bool](Find-Tool $name)
}

# ---------------------------------------------------------------------------
# yt-dlp — a single self-contained .exe, so this is just a file copy.
# ---------------------------------------------------------------------------
function Install-YtDlp {
    $existing = Find-Tool 'yt-dlp'
    if ($existing -and -not $Force) {
        Say "  yt-dlp    already present  ($existing)" 'Green'
        return $true
    }

    Say "  yt-dlp    downloading latest release..." 'Yellow'
    $target = Join-Path $Dest 'yt-dlp.exe'
    $tmp = Join-Path $env:TEMP ("yt-dlp-{0}.exe" -f $PID)
    $url = 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe'

    if ((Get-File $url $tmp) -and (Get-Item -LiteralPath $tmp).Length -gt 1MB) {
        Move-Item -LiteralPath $tmp -Destination $target -Force
        Say "  yt-dlp    installed  ($target)" 'Green'
        return $true
    }
    Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue

    if (Install-ViaWinget 'yt-dlp.yt-dlp' 'yt-dlp') {
        Say "  yt-dlp    installed via winget" 'Green'
        return $true
    }
    Say "  yt-dlp    NOT installed - get it from" 'Red'
    Say "            https://github.com/yt-dlp/yt-dlp/releases" 'Red'
    return $false
}

# ---------------------------------------------------------------------------
# FFmpeg — shipped as a zip, so unpack it and lift out the two .exe files we
# actually drive. ffplay is left behind; anYTrim never calls it.
# ---------------------------------------------------------------------------
function Install-FFmpeg {
    $haveFfmpeg = Find-Tool 'ffmpeg'
    $haveProbe = Find-Tool 'ffprobe'
    if ($haveFfmpeg -and $haveProbe -and -not $Force) {
        Say "  ffmpeg    already present  ($haveFfmpeg)" 'Green'
        return $true
    }

    # Two independent publishers, GitHub first. gyan.dev is the build the
    # FFmpeg project itself links for Windows and its zip is the smaller of
    # the two, but its server throughput is wildly variable -- measured at
    # over fifteen minutes for 80 MB during development, which is far too
    # long to leave an installer sitting on one status message. GitHub's
    # release CDN is consistently quick, so it leads and gyan.dev backs it
    # up. Each attempt gets its own timeout, so a stalled mirror falls
    # through to the next instead of hanging setup.
    $sources = @(
        'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip',
        'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
    )

    $work = Join-Path $env:TEMP ("anytrim-ffmpeg-{0}" -f $PID)
    New-Item -ItemType Directory -Force -Path $work | Out-Null
    $zip = Join-Path $work 'ffmpeg.zip'

    foreach ($url in $sources) {
        Say "  ffmpeg    downloading from $(([uri]$url).Host) - the big one, ~1 min..." 'Yellow'
        if (-not (Get-File $url $zip)) { continue }

        try {
            Expand-Archive -LiteralPath $zip -DestinationPath $work -Force
        } catch {
            Say "    unzip failed: $($_.Exception.Message)" 'DarkYellow'
            continue
        }

        $ok = $true
        foreach ($name in @('ffmpeg', 'ffprobe')) {
            $hit = Get-ChildItem $work -Recurse -Filter "$name.exe" `
                   -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($hit) {
                Copy-Item -LiteralPath $hit.FullName `
                          -Destination (Join-Path $Dest "$name.exe") -Force
            } else {
                $ok = $false
            }
        }

        Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
        if ($ok) {
            Say "  ffmpeg    installed  ($(Join-Path $Dest 'ffmpeg.exe'))" 'Green'
            Say "  ffprobe   installed" 'Green'
            return $true
        }
    }

    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue

    if (Install-ViaWinget 'Gyan.FFmpeg' 'ffmpeg') {
        Say "  ffmpeg    installed via winget" 'Green'
        return $true
    }
    Say "  ffmpeg    NOT installed - get it from" 'Red'
    Say "            https://www.gyan.dev/ffmpeg/builds/" 'Red'
    return $false
}

# ---------------------------------------------------------------------------
# Deno - the JavaScript engine yt-dlp runs YouTube's challenge in. One .exe
# inside a zip, so unpack it and lift the single file out.
#
# Node is not used as a fallback on purpose. It nearly always arrives via a
# version manager (nvm4w, fnm) that puts a junction on PATH, and Windows 11
# 24H2 refuses to traverse a junction a non-elevated process created -- the
# call dies with WinError 448, "untrusted mount point", which is not
# something a user can be asked to fix.
# ---------------------------------------------------------------------------
function Install-Deno {
    $existing = Find-Tool 'deno'
    if ($existing -and -not $Force) {
        Say "  deno      already present  ($existing)" 'Green'
        return $true
    }

    Say "  deno      downloading latest release, ~40 MB..." 'Yellow'
    $work = Join-Path $env:TEMP ("anytrim-deno-{0}" -f $PID)
    New-Item -ItemType Directory -Force -Path $work | Out-Null
    $zip = Join-Path $work 'deno.zip'
    $url = 'https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip'

    if (Get-File $url $zip) {
        try {
            Expand-Archive -LiteralPath $zip -DestinationPath $work -Force
            $hit = Get-ChildItem $work -Recurse -Filter 'deno.exe' `
                   -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($hit) {
                Copy-Item -LiteralPath $hit.FullName `
                          -Destination (Join-Path $Dest 'deno.exe') -Force
                Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
                Say "  deno      installed  ($(Join-Path $Dest 'deno.exe'))" 'Green'
                return $true
            }
            Say "    deno.exe was not in the archive" 'DarkYellow'
        } catch {
            Say "    unzip failed: $($_.Exception.Message)" 'DarkYellow'
        }
    }
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue

    if (Install-ViaWinget 'DenoLand.Deno' 'deno') {
        Say "  deno      installed via winget" 'Green'
        return $true
    }
    Say "  deno      NOT installed - YouTube links will fail. Get it from" 'Red'
    Say "            https://github.com/denoland/deno/releases" 'Red'
    return $false
}

# ---------------------------------------------------------------------------

Say ""
Say "anYTrim - setting up yt-dlp, FFmpeg and Deno" 'Cyan'
Say "Target folder: $Dest" 'DarkGray'
Say ""

if (-not (Test-Path -LiteralPath $Dest)) {
    New-Item -ItemType Directory -Force -Path $Dest | Out-Null
}

$ytOk = Install-YtDlp
$ffOk = Install-FFmpeg
$jsOk = Install-Deno

Say ""
if ($ytOk -and $ffOk -and $jsOk) {
    Say "All set. anYTrim is ready to use." 'Green'
} else {
    Say "Some tools are missing. anYTrim will start, but open" 'Yellow'
    Say "Settings -> Toolchain and press 'Install missing tools' to retry." 'Yellow'
}
Say "Log: $logFile" 'DarkGray'
Say ""

exit 0

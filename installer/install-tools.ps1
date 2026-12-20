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
       Leave it alone; nothing is downloaded twice. yt-dlp is the
       exception: it is updated in place, because YouTube stops working
       with a yt-dlp a few weeks old. The copy beside the app updates
       itself (yt-dlp -U); a winget copy is upgraded through winget.
    2. Download the official build straight from its publisher into the
       application folder. anYTrim looks beside its own .exe first, so this
       needs no PATH entry and no administrator rights. Every download is
       checked against the SHA-256 the publisher lists beside it; a file
       whose checksum is missing or wrong is deleted and never installed.
    3. If that fails, fall back to winget, which checks its own hashes.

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

# The SHA-256 a publisher lists for one file, from its checksum file.
# Handles both shapes in use: sha256sum lines ("<hash>  <name>", yt-dlp and
# BtbN) and a file holding a single hash (Deno writes Get-FileHash output,
# gyan.dev a bare hash). Returns $null when no hash can be pinned to the
# file, which the caller treats as "do not install".
function Get-PublishedSha256([string]$sumsUrl, [string]$fileName) {
    $sums = Join-Path $env:TEMP ("anytrim-sums-{0}.txt" -f $PID)
    try {
        if (-not (Get-File $sumsUrl $sums)) { return $null }
        $text = Get-Content -LiteralPath $sums -Raw
    } finally {
        Remove-Item -LiteralPath $sums -Force -ErrorAction SilentlyContinue
    }
    foreach ($line in ($text -split "`r?`n")) {
        if ($line -match '^\s*([0-9A-Fa-f]{64})\s+\*?(.+?)\s*$' -and
            $Matches[2] -eq $fileName) {
            return $Matches[1].ToUpperInvariant()
        }
    }
    $all = @([regex]::Matches($text, '\b[0-9A-Fa-f]{64}\b') |
             ForEach-Object { $_.Value.ToUpperInvariant() } | Select-Object -Unique)
    if ($all.Count -eq 1) { return $all[0] }
    return $null
}

# Download $url to $outFile and keep it only if its SHA-256 matches the one
# published at $sumsUrl. The checksum is fetched first, so a failure there
# costs nothing; a mismatch deletes the download.
function Get-VerifiedFile([string]$url, [string]$sumsUrl, [string]$fileName,
                          [string]$outFile) {
    $expected = Get-PublishedSha256 $sumsUrl $fileName
    if (-not $expected) {
        Say "    no published checksum for $fileName at $sumsUrl - not installing it" 'DarkYellow'
        return $false
    }
    if (-not (Get-File $url $outFile)) { return $false }
    $actual = (Get-FileHash -LiteralPath $outFile -Algorithm SHA256).Hash
    if ($actual -ne $expected) {
        Say "    checksum mismatch for $fileName - discarded" 'DarkYellow'
        Say "      expected $expected" 'DarkYellow'
        Say "      got      $actual" 'DarkYellow'
        Remove-Item -LiteralPath $outFile -Force -ErrorAction SilentlyContinue
        return $false
    }
    Say "    checksum ok ($fileName)" 'DarkGray'
    return $true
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
# A yt-dlp that is present but old fails on YouTube within weeks, so
# "present" is not enough. Only the copy beside the app is ours to replace;
# yt-dlp -U fetches the newest stable release and checks it against
# SHA2-256SUMS itself. A winget copy goes through winget. Anything else
# (pip, scoop) belongs to its own manager and is left alone.
function Update-YtDlp([string]$exe) {
    $dir = [IO.Path]::GetFullPath((Split-Path -Parent $exe)).TrimEnd('\')
    if ($dir -ieq [IO.Path]::GetFullPath($Dest).TrimEnd('\')) {
        Say "  yt-dlp    present, checking for a newer release..." 'Yellow'
        $out = (& $exe -U 2>&1 | Out-String).Trim()
        if ($LASTEXITCODE -eq 0) {
            Say "  yt-dlp    up to date  ($exe)" 'Green'
        } else {
            Say "    yt-dlp -U failed: $out" 'DarkYellow'
            Say "  yt-dlp    present but could not be updated  ($exe)" 'Yellow'
        }
    } elseif ($exe -like '*\Microsoft\WinGet\*' -and
              (Get-Command winget -ErrorAction SilentlyContinue)) {
        Say "  yt-dlp    present via winget, upgrading if needed..." 'Yellow'
        try {
            winget upgrade --id yt-dlp.yt-dlp --source winget --exact `
                --accept-package-agreements --accept-source-agreements `
                --disable-interactivity --silent | Out-Null
        } catch { }
        Say "  yt-dlp    checked  ($exe)" 'Green'
    } else {
        Say "  yt-dlp    already present  ($exe) - update it with the tool that installed it" 'Green'
    }
}

function Install-YtDlp {
    $existing = Find-Tool 'yt-dlp'
    if ($existing -and -not $Force) {
        Update-YtDlp $existing
        return $true
    }

    Say "  yt-dlp    downloading latest release..." 'Yellow'
    $target = Join-Path $Dest 'yt-dlp.exe'
    $tmp = Join-Path $env:TEMP ("yt-dlp-{0}.exe" -f $PID)
    $base = 'https://github.com/yt-dlp/yt-dlp/releases/latest/download'

    if ((Get-VerifiedFile "$base/yt-dlp.exe" "$base/SHA2-256SUMS" 'yt-dlp.exe' $tmp) -and
        (Get-Item -LiteralPath $tmp).Length -gt 1MB) {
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
    # through to the next instead of hanging setup. Each publisher lists
    # SHA-256 sums beside its builds, and a zip is only unpacked once its
    # sum matches.
    $btbn = 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest'
    $gyan = 'https://www.gyan.dev/ffmpeg/builds'
    $sources = @(
        @{ Url = "$btbn/ffmpeg-master-latest-win64-gpl.zip"
           Sums = "$btbn/checksums.sha256"
           Name = 'ffmpeg-master-latest-win64-gpl.zip' },
        @{ Url = "$gyan/ffmpeg-release-essentials.zip"
           Sums = "$gyan/ffmpeg-release-essentials.zip.sha256"
           Name = 'ffmpeg-release-essentials.zip' }
    )

    $work = Join-Path $env:TEMP ("anytrim-ffmpeg-{0}" -f $PID)
    New-Item -ItemType Directory -Force -Path $work | Out-Null
    $zip = Join-Path $work 'ffmpeg.zip'

    foreach ($src in $sources) {
        Say "  ffmpeg    downloading from $(([uri]$src.Url).Host) - the big one, ~1 min..." 'Yellow'
        if (-not (Get-VerifiedFile $src.Url $src.Sums $src.Name $zip)) { continue }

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
    $base = 'https://github.com/denoland/deno/releases/latest/download'
    $name = 'deno-x86_64-pc-windows-msvc.zip'

    if (Get-VerifiedFile "$base/$name" "$base/$name.sha256sum" $name $zip) {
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

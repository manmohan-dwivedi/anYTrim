<#
  setup.ps1 -- first-time setup for anYTrim.

  Creates the virtualenv, installs PySide6, checks that yt-dlp and ffmpeg
  are reachable (offering to install them via winget), and optionally drops
  a shortcut on the Desktop and Start menu.

  Run:  powershell -ExecutionPolicy Bypass -File setup.ps1
#>
param(
  [switch]$NoShortcut,
  [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Say($msg, $color = "Gray") { Write-Host $msg -ForegroundColor $color }

Say "`nanYTrim setup" "Cyan"
Say ("-" * 48)

# --- 1. find a Python ------------------------------------------------------
if (-not $Python) {
  foreach ($cand in @("C:\Python314\python.exe", "C:\Python313\python.exe",
                      "C:\Python312\python.exe")) {
    if (Test-Path -LiteralPath $cand) { $Python = $cand; break }
  }
}
if (-not $Python) {
  $cmd = Get-Command python -ErrorAction SilentlyContinue
  if ($cmd) { $Python = $cmd.Source }
}
if (-not $Python -or -not (Test-Path -LiteralPath $Python)) {
  Say "No Python found. Install it with:  winget install Python.Python.3.13" "Red"
  exit 1
}
$pyver = & $Python -c "import sys;print('.'.join(map(str,sys.version_info[:3])))"
Say "Python      $pyver  ($Python)" "Green"

# --- 2. virtualenv --------------------------------------------------------
if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
  Say "Creating virtualenv..."
  & $Python -m venv .venv
}
$venvPy = Join-Path $root ".venv\Scripts\python.exe"

Say "Installing dependencies (PySide6, ~100 MB first time)..."
& $venvPy -m pip install --quiet --upgrade pip
& $venvPy -m pip install --quiet -r requirements.txt
if ($LASTEXITCODE -ne 0) { Say "pip install failed." "Red"; exit 1 }

$qt = & $venvPy -c "import PySide6;print(PySide6.__version__)" 2>$null
Say "PySide6     $qt" "Green"

# --- 3. external tools ----------------------------------------------------
function Resolve-Tool($name) {
  $c = Get-Command $name -ErrorAction SilentlyContinue
  if ($c) { return $c.Source }
  $shim = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\$name.exe"
  if (Test-Path -LiteralPath $shim) { return $shim }
  return $null
}

$ytdlp = Resolve-Tool "yt-dlp"
if (-not $ytdlp) {
  Say "yt-dlp not found. Installing via winget..." "Yellow"
  winget install --id yt-dlp.yt-dlp --source winget `
    --accept-package-agreements --accept-source-agreements --disable-interactivity
  $ytdlp = Resolve-Tool "yt-dlp"
}
if ($ytdlp) {
  $v = & $ytdlp --version 2>$null
  Say "yt-dlp      $v" "Green"
} else {
  Say "yt-dlp still missing. Install manually: winget install yt-dlp.yt-dlp" "Red"
}

$ffmpeg = Resolve-Tool "ffmpeg"
if (-not $ffmpeg) {
  # The yt-dlp.FFmpeg winget package installs into a versioned folder that
  # is not added to PATH, so look there before giving up.
  $hit = Get-ChildItem (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages") `
          -Recurse -Filter "ffmpeg.exe" -ErrorAction SilentlyContinue |
         Select-Object -First 1
  if ($hit) { $ffmpeg = $hit.FullName }
}
if (-not $ffmpeg) {
  Say "ffmpeg not found. Installing via winget..." "Yellow"
  winget install --id Gyan.FFmpeg --source winget `
    --accept-package-agreements --accept-source-agreements --disable-interactivity
  $ffmpeg = Resolve-Tool "ffmpeg"
}
if ($ffmpeg) {
  Say "ffmpeg      $ffmpeg" "Green"
} else {
  Say "ffmpeg missing -- merging and audio conversion will not work." "Yellow"
}

# --- 4. shortcuts ---------------------------------------------------------
if (-not $NoShortcut) {
  $target = Join-Path $root "anYTrim.bat"
  $icon = Join-Path $root "anytrim\ui\assets\anytrim.ico"
  $ws = New-Object -ComObject WScript.Shell
  foreach ($dir in @([Environment]::GetFolderPath("Desktop"),
                     (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"))) {
    try {
      $lnk = $ws.CreateShortcut((Join-Path $dir "anYTrim.lnk"))
      $lnk.TargetPath = $target
      $lnk.WorkingDirectory = $root
      $lnk.Description = "anYTrim - YouTube downloader"
      if (Test-Path -LiteralPath $icon) { $lnk.IconLocation = $icon }
      $lnk.Save()
      Say "Shortcut    $dir\anYTrim.lnk" "Green"
    } catch {
      Say "Could not create shortcut in $dir" "Yellow"
    }
  }
}

Say ("-" * 48)
Say "Done. Start it with anYTrim.bat, the Desktop shortcut, or:" "Cyan"
Say "  .venv\Scripts\pythonw.exe -m anytrim`n"

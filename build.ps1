<#
  build.ps1 -- package anYTrim into a standalone folder with a .exe.

  Produces dist\anYTrim\anYTrim.exe. One-folder (not one-file) on purpose:
  one-file builds unpack ~150 MB of Qt to a temp dir on every launch, which
  makes startup slow and trips some antivirus heuristics.

  Optionally copies yt-dlp.exe, ffmpeg.exe and deno.exe in beside the app, which makes
  the folder fully portable -- anYTrim looks for binaries next to itself first.

  With -Installer it then compiles installer\anYTrim.iss into a single
  setup executable with a matching uninstaller (requires Inno Setup 6).

  Run:  powershell -ExecutionPolicy Bypass -File build.ps1
        powershell -ExecutionPolicy Bypass -File build.ps1 -Portable
        powershell -ExecutionPolicy Bypass -File build.ps1 -Installer
#>
param(
  [switch]$Portable,   # bundle yt-dlp + ffmpeg + deno into the output folder
  [switch]$Installer,  # also build dist\anYTrim-Setup-<version>.exe
  [switch]$Clean
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$venvPy = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPy)) {
  Write-Host "Run setup.ps1 first." -ForegroundColor Red
  exit 1
}

# ---------------------------------------------------------------------------
# Authenticode signing.
#
# An unsigned installer makes SmartScreen say "unknown publisher", and that
# scares people off far more effectively than any wording in a README. The
# only real fix is a certificate; this wires one in when it exists and gets
# out of the way when it does not, so an ordinary contributor's build is
# never blocked by a secret they do not have.
# ---------------------------------------------------------------------------
function Find-SignTool {
  $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  # The Windows SDK installs a per-architecture copy under a versioned path.
  $roots = @("${env:ProgramFiles(x86)}\Windows Kits\10\bin",
             "$env:ProgramFiles\Windows Kits\10\bin")
  foreach ($r in $roots) {
    if (-not (Test-Path -LiteralPath $r)) { continue }
    $hit = Get-ChildItem $r -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
           Where-Object { $_.FullName -match '\\x64\\' } |
           Sort-Object FullName -Descending | Select-Object -First 1
    if ($hit) { return $hit.FullName }
  }
  return $null
}

function Invoke-SignFile([string]$path) {
  if (-not $Sign) { return }
  if (-not (Test-Path -LiteralPath $path)) { return }

  $signtool = Find-SignTool
  if (-not $signtool) {
    Write-Host "  signtool.exe not found - install the Windows SDK" -ForegroundColor Yellow
    return
  }

  $common = @("sign", "/fd", "SHA256", "/td", "SHA256", "/tr", $TimestampUrl, "/v")
  if ($SignThumbprint) {
    $args = $common + @("/sha1", $SignThumbprint, $path)
  } elseif ($SignPfx) {
    $args = $common + @("/f", $SignPfx)
    if ($env:ANYTRIM_SIGN_PFX_PASSWORD) {
      $args += @("/p", $env:ANYTRIM_SIGN_PFX_PASSWORD)
    }
    $args += $path
  } else {
    Write-Host "  -Sign given but no certificate configured." -ForegroundColor Yellow
    Write-Host "  Set ANYTRIM_SIGN_THUMBPRINT (a cert in your store) or ANYTRIM_SIGN_PFX (a file)." -ForegroundColor Yellow
    return
  }

  & $signtool @args | Out-Null
  if ($LASTEXITCODE -eq 0) {
    Write-Host "  signed: $(Split-Path -Leaf $path)" -ForegroundColor Green
  } else {
    # Deliberately not fatal: a signing outage should not destroy a build
    # that is otherwise good. The warning is loud enough to notice.
    Write-Host "  SIGNING FAILED for $(Split-Path -Leaf $path)" -ForegroundColor Red
  }
}

if ($Clean) {
  Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
}

# ---------------------------------------------------------------------------
# Identity, read once from anytrim/about.py. Used for the Windows version
# resource below and, further down, for the installer's defines.
# ---------------------------------------------------------------------------
$meta = & $venvPy -c "import sys; sys.path.insert(0,'.'); import anytrim.about as a; print(a.VERSION); print(a.PUBLISHER); print(a.REPO_URL); print(a.APP_NAME); print(a.TAGLINE)"
if ($LASTEXITCODE -ne 0 -or -not $meta) {
  Write-Host "Could not read anytrim/about.py" -ForegroundColor Red; exit 1
}
$version   = $meta[0].Trim()
$publisher = $meta[1].Trim()
$repoUrl   = $meta[2].Trim()
$appName   = $meta[3].Trim()
$tagline   = $meta[4].Trim()

# Without this, Windows shows a blank Details tab on the .exe and SmartScreen
# has nothing to name. PyInstaller wants it as a literal VSVersionInfo.
$numVersion = ($version -split '-')[0]       # 1.1.0-alpha -> 1.1.0: Windows wants numbers
$v4 = ($numVersion -split '\.') + @('0','0','0','0')
$fileVers = "$($v4[0]), $($v4[1]), $($v4[2]), 0"
New-Item -ItemType Directory -Force -Path (Join-Path $root "build") | Out-Null
$versionFile = Join-Path $root "build\version_info.txt"
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($fileVers), prodvers=($fileVers),
                    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '$publisher'),
      StringStruct('FileDescription', '$appName - $tagline'),
      StringStruct('FileVersion', '$version'),
      StringStruct('InternalName', '$appName'),
      StringStruct('OriginalFilename', '$appName.exe'),
      StringStruct('ProductName', '$appName'),
      StringStruct('ProductVersion', '$version'),
      StringStruct('Comments', '$repoUrl')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Out-File -FilePath $versionFile -Encoding utf8

Write-Host "Installing PyInstaller..." -ForegroundColor Cyan
& $venvPy -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Host "pip failed" -ForegroundColor Red; exit 1 }

$args = @(
  "-m", "PyInstaller",
  "--noconfirm",
  "--windowed",                  # no console window
  "--name", "anYTrim",
  "--contents-directory", "lib", # keeps the output folder tidy
  # QtMultimedia is imported inside a try/except because preview audio is
  # optional. PyInstaller currently finds it anyway, but naming it means a
  # future version cannot silently drop sound from the packaged build.
  "--hidden-import", "PySide6.QtMultimedia",
  # QtNetwork carries the single-instance socket. PyInstaller finds it on
  # its own, but it is cheap insurance against an exclude-module above
  # growing a sibling that takes it out.
  "--hidden-import", "PySide6.QtNetwork",
  "--version-file", $versionFile,
  # The icon and the header mark. Resolved at runtime through
  # anytrim/ui/resources.py, which knows about PyInstaller's unpack dir.
  "--add-data", "anytrim\ui\assets;anytrim/ui/assets",
  # Qt modules anYTrim never touches. Dropping them saves ~80 MB.
  "--exclude-module", "PySide6.QtWebEngineCore",
  "--exclude-module", "PySide6.QtWebEngineWidgets",
  "--exclude-module", "PySide6.Qt3DCore",
  "--exclude-module", "PySide6.QtQuick",
  "--exclude-module", "PySide6.QtQml",
  "--exclude-module", "PySide6.QtCharts",
  "--exclude-module", "PySide6.QtDataVisualization",
  "--exclude-module", "tkinter",
  "--exclude-module", "unittest",
  "packaging\launcher.py"
)

$icon = Join-Path $root "anytrim\ui\assets\anytrim.ico"
if (Test-Path -LiteralPath $icon) { $args += @("--icon", $icon) }

Write-Host "Building..." -ForegroundColor Cyan
& $venvPy @args
if ($LASTEXITCODE -ne 0) { Write-Host "PyInstaller failed" -ForegroundColor Red; exit 1 }

$outDir = Join-Path $root "dist\anYTrim"

if ($Portable) {
  Write-Host "Bundling external tools..." -ForegroundColor Cyan
  foreach ($name in @("yt-dlp", "ffmpeg", "ffprobe", "deno")) {
    # Beside the repo root first: that is where install-tools.ps1 -Dest $root
    # puts a tool, and where the frozen app looks for it. yt-dlp lives only
    # there -- it has no winget shim and is not on PATH -- so skipping this
    # step shipped a bundle without the one tool anYTrim cannot work without.
    $local = Join-Path $root "$name.exe"
    $src = if (Test-Path -LiteralPath $local) { $local }
           else { (Get-Command $name -ErrorAction SilentlyContinue).Source }
    if (-not $src) {
      $shim = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\$name.exe"
      if (Test-Path -LiteralPath $shim) { $src = $shim }
    }
    if ($src) {
      Copy-Item -LiteralPath $src -Destination (Join-Path $outDir "$name.exe") -Force
      Write-Host "  + $name.exe" -ForegroundColor Green
    } else {
      Write-Host "  - $name not found, skipped" -ForegroundColor Yellow
    }
  }
}

Invoke-SignFile (Join-Path $outDir "anYTrim.exe")

$size = [math]::Round(
  ((Get-ChildItem -LiteralPath $outDir -Recurse -File |
    Measure-Object Length -Sum).Sum / 1MB), 1)
Write-Host "`nBuilt: $outDir\anYTrim.exe  ($size MB total)" -ForegroundColor Green

# ---------------------------------------------------------------------------
# Optional: wrap the folder in a single setup .exe with an uninstaller.
# ---------------------------------------------------------------------------
if ($Installer) {
  # Inno Setup installs per-user by default, so check both locations rather
  # than assuming Program Files.
  $iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
  ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1

  if (-not $iscc) {
    Write-Host "`nInno Setup not found. Install it with:" -ForegroundColor Red
    Write-Host "  winget install JRSoftware.InnoSetup"
    exit 1
  }

  Write-Host "`nCompiling installer for $version..." -ForegroundColor Cyan
  & $iscc "/DAppVersion=$version" "/DAppNumVersion=$numVersion" "/DAppPublisher=$publisher" "/DAppUrl=$repoUrl" `
          (Join-Path $root "installer\anYTrim.iss")
  if ($LASTEXITCODE -ne 0) {
    Write-Host "Inno Setup failed" -ForegroundColor Red
    exit 1
  }

  $setup = Join-Path $root "dist\anYTrim-Setup-$version.exe"
  if (Test-Path -LiteralPath $setup) {
    $mb = [math]::Round((Get-Item -LiteralPath $setup).Length / 1MB, 1)
    Write-Host "`nInstaller: $setup  ($mb MB)" -ForegroundColor Green

    # Until the installer is signed, this hash is the only way a cautious
    # user can check that what they downloaded is what was built. Attach it
    # to the release.
    $hash = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash
    $sumFile = Join-Path $root "dist\anYTrim-Setup-$version.exe.sha256"
    "$hash *anYTrim-Setup-$version.exe" | Out-File $sumFile -Encoding ascii
    Write-Host "SHA-256:   $hash" -ForegroundColor Gray
  }
}

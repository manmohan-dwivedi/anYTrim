; anYTrim installer — Inno Setup 6
;
; Build it with:  powershell -ExecutionPolicy Bypass -File build.ps1 -Installer
; which packages dist\anYTrim first and then calls ISCC with the defines
; below. Running this script on its own expects dist\anYTrim to exist.
;
; Design notes
;   * Per-user install by default, so no UAC prompt. Anyone who wants a
;     machine-wide install can elevate from the privileges dialog.
;   * The external tools (yt-dlp, ffmpeg, ffprobe, deno) are fetched during
;     installation by install-tools.ps1 and land in {app}, where anYTrim
;     looks before anywhere else. No PATH entry needed, no admin needed.
;     Python is not required at all — the .exe carries its own interpreter.
;   * Uninstall ASKS before touching settings and history. Those are the
;     user's records, not ours to delete silently. Downloaded videos and
;     clips live outside {app} and are never touched.

#define AppName      "anYTrim"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef AppNumVersion
  #define AppNumVersion AppVersion
#endif
#ifndef AppPublisher
  #define AppPublisher "anYTrim"
#endif
#ifndef AppUrl
  #define AppUrl "https://github.com"
#endif
#define AppExe       "anYTrim.exe"
#ifndef SourceDir
  #define SourceDir  "..\dist\anYTrim"
#endif
#ifndef OutputDir
  #define OutputDir  "..\dist"
#endif

[Setup]
; Keep this GUID stable forever: it is how Windows recognises upgrades.
AppId={{7E3B9A42-1C58-4D7F-A0E6-2B9154C8D3F1}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppUrl}
AppSupportURL={#AppUrl}/issues
AppUpdatesURL={#AppUrl}/releases
VersionInfoVersion={#AppNumVersion}
VersionInfoDescription={#AppName} — download and losslessly clip video

DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes

; Per-user by default, so no UAC prompt for the common case. "dialog" lets
; anyone who wants a machine-wide install elevate and get one.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

OutputDir={#OutputDir}
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\anytrim\ui\assets\anytrim.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

UninstallDisplayName={#AppName} {#AppVersion}
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; \
    GroupDescription: "Shortcuts:"
Name: "addtopath";   Description: "Add anYTrim to &PATH (enables the anytrim command line)"; \
    GroupDescription: "Command line:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; \
    Flags: ignoreversion recursesubdirs createallsubdirs
Source: "install-tools.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md";  DestDir: "{app}"; Flags: ignoreversion isreadme
Source: "..\LICENSE";    DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\docs\USER-GUIDE.md"; DestDir: "{app}\docs"; \
    Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#AppName}";            Filename: "{app}\{#AppExe}"
Name: "{group}\{#AppName} user guide"; Filename: "{app}\docs\USER-GUIDE.md"
Name: "{group}\Uninstall {#AppName}";  Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}";      Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
; Not optional, and not a task the user can untick: without these two
; binaries the application cannot do anything at all. The script skips
; whatever is already on the machine, so a second install is quick.
Filename: "powershell.exe"; \
    Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\install-tools.ps1"" -Dest ""{app}"" -Quiet"; \
    StatusMsg: "Downloading yt-dlp, FFmpeg and Deno (one-off, needs internet)..."; \
    Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; \
    Flags: nowait postinstall skipifsilent
; The in-app updater runs setup silently with /update=1. Someone who asked
; for a new version did not ask to be left without the app, so start it
; again. Keyed on the switch rather than on silent mode, so a scripted
; silent install by an administrator does not suddenly launch anything.
Filename: "{app}\{#AppExe}"; Flags: nowait runasoriginaluser; Check: IsUpdate

[UninstallDelete]
; Inno removes only what it installed. The tool binaries arrive afterwards,
; so name them here or the folder is left behind holding ~300 MB.
Type: files; Name: "{app}\yt-dlp.exe"
Type: files; Name: "{app}\ffmpeg.exe"
Type: files; Name: "{app}\ffprobe.exe"
Type: files; Name: "{app}\deno.exe"
Type: dirifempty; Name: "{app}\docs"
Type: dirifempty; Name: "{app}"

[Code]
{ True when the in-app updater started setup. See the [Run] section. }
function IsUpdate(): Boolean;
begin
  Result := ExpandConstant('{param:update|0}') = '1';
end;

{ ---------------------------------------------------------------------------
  PATH handling. Windows keeps the per-user PATH in HKCU\Environment; the
  machine-wide one lives under HKLM. Which we touch depends on how setup was
  launched, so both the add and the remove ask IsAdminInstallMode().
  --------------------------------------------------------------------------- }

function PathRoot(): Integer;
begin
  if IsAdminInstallMode then Result := HKEY_LOCAL_MACHINE
  else Result := HKEY_CURRENT_USER;
end;

function PathKey(): String;
begin
  if IsAdminInstallMode then
    Result := 'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
  else
    Result := 'Environment';
end;

function PathContains(const Existing, Dir: String): Boolean;
begin
  Result := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Existing) + ';') > 0;
end;

procedure AddToPath(const Dir: String);
var
  Existing: String;
begin
  if not RegQueryStringValue(PathRoot(), PathKey(), 'Path', Existing) then
    Existing := '';
  if PathContains(Existing, Dir) then
    Exit;
  if (Existing <> '') and (Copy(Existing, Length(Existing), 1) <> ';') then
    Existing := Existing + ';';
  RegWriteExpandStringValue(PathRoot(), PathKey(), 'Path', Existing + Dir);
end;

procedure RemoveFromPath(const Dir: String);
var
  Existing, Rebuilt, Part: String;
  P: Integer;
begin
  if not RegQueryStringValue(PathRoot(), PathKey(), 'Path', Existing) then
    Exit;
  Rebuilt := '';
  Existing := Existing + ';';
  repeat
    P := Pos(';', Existing);
    Part := Trim(Copy(Existing, 1, P - 1));
    Existing := Copy(Existing, P + 1, Length(Existing));
    if (Part <> '') and (Uppercase(Part) <> Uppercase(Dir)) then
    begin
      if Rebuilt <> '' then Rebuilt := Rebuilt + ';';
      Rebuilt := Rebuilt + Part;
    end;
  until Existing = '';
  RegWriteExpandStringValue(PathRoot(), PathKey(), 'Path', Rebuilt);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('addtopath') then
    AddToPath(ExpandConstant('{app}'));
end;

{ ---------------------------------------------------------------------------
  Uninstall. Settings and history belong to the user, so we ask rather than
  assume. Answering No leaves %APPDATA%\anYTrim intact for a reinstall.
  --------------------------------------------------------------------------- }

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep <> usUninstall then
    Exit;

  RemoveFromPath(ExpandConstant('{app}'));

  DataDir := ExpandConstant('{userappdata}\anYTrim');
  if DirExists(DataDir) then
  begin
    if SuppressibleMsgBox(
         'Also remove your anYTrim settings and download history?' #13#10#13#10 +
         'Your downloaded videos and clips are never touched — only the ' +
         'records in:' #13#10 + DataDir,
         mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(DataDir, True, True, True);
  end;
end;

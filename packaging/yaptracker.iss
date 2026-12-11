; YapTracker-<version>-setup.exe (#44): the same install as tools/update.ps1 (#317), as a
; double-click. Per user, no admin rights, into %LOCALAPPDATA%\YapTracker\app; the same Start
; menu entry, desktop icon (offered once), Apps entry and uninstall.ps1, so the setup and
; update.ps1 each update what the other installed. %LOCALAPPDATA%\YapTracker\data is never touched.
; Built in CI (ci.yml): ISCC /DAppVersion=1.4.0-pre.900 /DFileVersion=1.4.0.900 packaging\yaptracker.iss
; Unsigned for now (SignPath comes later, #44). ASCII only.

#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif
#ifndef FileVersion
  #define FileVersion "0.0.0.0"
#endif
; PyInstaller's one-folder app; paths are relative to this file's folder
#ifndef AppDir
  #define AppDir "..\dist\YapTracker"
#endif

[Setup]
AppId={{6B0F3C2E-4A7D-4E59-9C1B-2D8E5F7A9C31}
AppName=YapTracker
AppVersion={#AppVersion}
AppVerName=YapTracker {#AppVersion}
AppPublisher=YapTracker
AppPublisherURL=https://github.com/6uhrmittag/Overwatch-YapTracker
; Always here: the app finds its install root as <root>\app (updates.py), update.ps1 too.
DefaultDirName={localappdata}\YapTracker\app
DisableDirPage=yes
UsePreviousAppDir=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Uninstalling is uninstall.ps1's job, the same for both ways in (Apps entry below), and an
; uninstaller in app\ would be thrown away by update.ps1's next folder swap anyway.
Uninstallable=no
CloseApplications=yes
RestartApplications=no
OutputDir=..\dist
OutputBaseFilename=YapTracker-{#AppVersion}-setup
SetupIconFile=..\src\yaptracker\ui\static\yaptracker.ico
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
VersionInfoVersion={#FileVersion}
VersionInfoProductName=YapTracker
VersionInfoProductVersion={#FileVersion}
VersionInfoProductTextVersion={#AppVersion}
VersionInfoTextVersion={#AppVersion}
VersionInfoCompany=YapTracker
VersionInfoDescription=YapTracker Setup

[Messages]
FinishedHeadingLabel=GG, YapTracker is in!
FinishedLabelNoIcons=YapTracker is installed. Your chat log, players and notes live in %LOCALAPPDATA%\YapTracker\data: updates and uninstalling never touch them.
FinishedLabel=YapTracker is installed and starting. Your chat log, players and notes live in %LOCALAPPDATA%\YapTracker\data: updates and uninstalling never touch them.

[Tasks]
; Both only when they're new: the icon is offered once (deleted, it stays gone), and the
; autostart answer of an earlier install is the app's own setting by now.
Name: "desktopicon"; Description: "Put an icon on the desktop"; Check: DesktopIconNew
Name: "autostart"; Description: "Start YapTracker with Windows (it waits quietly until Overwatch starts)"; Check: IsFresh

[InstallDelete]
; A clean app folder, like update.ps1's swap: no files left over from the version before.
Type: filesandordirs; Name: "{app}\*"

[Files]
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\tools\uninstall.ps1"; DestDir: "{code:Root}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\YapTracker"; Filename: "{app}\YapTracker.exe"; WorkingDir: "{app}"; Comment: "YapTracker - remembers who you yapped with"
Name: "{userdesktop}\YapTracker"; Filename: "{app}\YapTracker.exe"; WorkingDir: "{app}"; Comment: "YapTracker - remembers who you yapped with"; Tasks: desktopicon

[Registry]
; Windows Settings -> Apps, the very values update.ps1's Set-WindowsEntries writes (#317).
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\YapTracker"; ValueType: string; ValueName: "DisplayName"; ValueData: "YapTracker"
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\YapTracker"; ValueType: string; ValueName: "DisplayVersion"; ValueData: "{#AppVersion}"
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\YapTracker"; ValueType: string; ValueName: "Publisher"; ValueData: "YapTracker"
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\YapTracker"; ValueType: string; ValueName: "DisplayIcon"; ValueData: "{app}\YapTracker.exe,0"
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\YapTracker"; ValueType: string; ValueName: "InstallLocation"; ValueData: "{code:Root}"
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\YapTracker"; ValueType: string; ValueName: "URLInfoAbout"; ValueData: "https://github.com/6uhrmittag/Overwatch-YapTracker"
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\YapTracker"; ValueType: string; ValueName: "UninstallString"; ValueData: "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""{code:Root}\uninstall.ps1"" -InstallRoot ""{code:Root}"""
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\YapTracker"; ValueType: dword; ValueName: "NoModify"; ValueData: 1
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\YapTracker"; ValueType: dword; ValueName: "NoRepair"; ValueData: 1
; The desktop icon was offered (update.ps1's mark): a later install doesn't bring it back.
Root: HKCU; Subkey: "Software\YapTracker"; ValueType: dword; ValueName: "DesktopIconOffered"; ValueData: 1

[Run]
; Start it, like update.ps1. A fresh install passes the "Start with Windows?" answer on; the
; app stores it itself (this setup never writes the data folder).
Filename: "{app}\YapTracker.exe"; Parameters: "--autostart on"; WorkingDir: "{app}"; Flags: nowait skipifsilent; Check: StartWith('on')
Filename: "{app}\YapTracker.exe"; Parameters: "--autostart off"; WorkingDir: "{app}"; Flags: nowait skipifsilent; Check: StartWith('off')
Filename: "{app}\YapTracker.exe"; WorkingDir: "{app}"; Flags: nowait skipifsilent; Check: StartWith('')

[Code]
var
  Known, Fresh, IconNew: Boolean;

{ What was there before anything was copied: asked first on the tasks page, kept for [Run]. }
procedure LookAround;
begin
  if Known then Exit;
  Fresh := not FileExists(AddBackslash(WizardDirValue) + 'YapTracker.exe');
  IconNew := not RegValueExists(HKCU, 'Software\YapTracker', 'DesktopIconOffered');
  Known := True;
end;

function IsFresh: Boolean;
begin
  LookAround;
  Result := Fresh;
end;

function DesktopIconNew: Boolean;
begin
  LookAround;
  Result := IconNew;
end;

function StartWith(Choice: String): Boolean;
begin
  if not IsFresh then
    Result := Choice = ''
  else if WizardIsTaskSelected('autostart') then
    Result := Choice = 'on'
  else
    Result := Choice = 'off';
end;

{ <root>, the folder above app\: uninstall.ps1 and the Apps entry live there, data\ next to it. }
function Root(Param: String): String;
begin
  Result := ExtractFileDir(RemoveBackslash(ExpandConstant('{app}')));
end;

{ Only ever ...\YapTracker\app: the app folder is emptied first, so never anything else. }
function IsAppFolder(Dir: String): Boolean;
begin
  Dir := RemoveBackslash(Dir);
  Result := (CompareText(ExtractFileName(Dir), 'app') = 0) and
    (CompareText(ExtractFileName(ExtractFileDir(Dir)), 'YapTracker') = 0);
end;

{ Close a running YapTracker of this install, as update.ps1's Stop-YapTracker does: politely,
  then after 10 s for good. 64-bit PowerShell, or it can't see the 64-bit app's path. }
procedure CloseYapTracker;
var
  Dir, Script: String;
  Code: Integer;
begin
  Dir := AddBackslash(ExpandConstant('{app}'));
  StringChangeEx(Dir, '''', '''''', True);
  Script := '$d = ''' + Dir + '''; ' +
    '$p = @(Get-Process -Name YapTracker -ErrorAction SilentlyContinue | ' +
    'Where-Object { $_.Path -and $_.Path.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) }); ' +
    'foreach ($x in $p) { [void]$x.CloseMainWindow() }; ' +
    'foreach ($x in $p) { if (-not $x.WaitForExit(10000)) { Stop-Process -Id $x.Id -Force } }';
  Exec(ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "' + Script + '"',
    '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not IsAppFolder(ExpandConstant('{app}')) then begin
    Result := 'YapTracker installs only into a folder YapTracker\app, not ' + ExpandConstant('{app}') + '.';
    Exit;
  end;
  LookAround;
  CloseYapTracker;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  { The installed version, where update.ps1 looks for it. }
  if CurStep = ssPostInstall then
    SaveStringToFile(ExpandConstant('{app}\release.txt'), 'v{#AppVersion}' + #13#10, False);
end;

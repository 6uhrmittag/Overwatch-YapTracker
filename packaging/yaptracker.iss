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
; app stores it itself (this setup never writes the data folder). A silent run starts nothing
; from here; with /RELAUNCH (the app's own Update now, #773) the code below starts it, and
; checks that it did (CurStepChanged).
Filename: "{app}\YapTracker.exe"; Parameters: "--autostart on"; WorkingDir: "{app}"; Flags: nowait skipifsilent; Check: StartWith('on')
Filename: "{app}\YapTracker.exe"; Parameters: "--autostart off"; WorkingDir: "{app}"; Flags: nowait skipifsilent; Check: StartWith('off')
Filename: "{app}\YapTracker.exe"; WorkingDir: "{app}"; Flags: nowait skipifsilent; Check: StartWith('')

[Code]
var
  Known, Fresh, IconNew, Moved, Done, HadApp: Boolean;
  AppPath, OldPath: String;

{ What was there before anything was copied: asked first on the tasks page, kept for [Run]. }
procedure LookAround;
begin
  if Known then Exit;
  { Only the exe gone (a virus scanner took it, #737) is a repair, not a first install: the app
    keeps its autostart answer in the data folder. }
  Fresh := not FileExists(AddBackslash(WizardDirValue) + 'YapTracker.exe') and
    not FileExists(AddBackslash(WizardDirValue) + 'release.txt');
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

{ A switch on the setup's command line, e.g. /RELAUNCH. }
function HasSwitch(Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then
      Result := True;
end;

{ /RELAUNCH on the command line: Update now in the app (#773) runs the setup silently and wants
  YapTracker started again afterwards, the new one or, if the setup didn't finish, the old one. }
function Relaunch: Boolean;
begin
  Result := HasSwitch('/RELAUNCH');
end;

{ /UPDATE: Update now in the app (#773) chose this version as newer by the release list's order,
  which this setup can't see: a stable release built from a test version sorts right after that
  one (#515), so a later test version is newer although its name says less. No step-back
  question then. }
function FromApp: Boolean;
begin
  Result := HasSwitch('/UPDATE');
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
  then after 10 s for good. 64-bit PowerShell, or it can't see the 64-bit app's path.
  Dir: the app folder. AndClose False: only wait (up to 20 s) for one that is quitting by itself. }
procedure CloseYapTrackerIn(Dir: String; AndClose: Boolean);
var
  Script, After: String;
  Code: Integer;
begin
  Dir := AddBackslash(Dir);
  StringChangeEx(Dir, '''', '''''', True);
  if AndClose then
    After := 'foreach ($x in $p) { [void]$x.CloseMainWindow() }; ' +
      'foreach ($x in $p) { if (-not $x.WaitForExit(10000)) { Stop-Process -Id $x.Id -Force } }'
  else
    After := 'foreach ($x in $p) { [void]$x.WaitForExit(20000) }';
  Script := '$d = ''' + Dir + '''; ' +
    '$p = @(Get-Process -Name YapTracker -ErrorAction SilentlyContinue | ' +
    'Where-Object { $_.Path -and $_.Path.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) }); ' +
    After;
  Exec(ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "' + Script + '"',
    '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

procedure CloseYapTracker;
begin
  CloseYapTrackerIn(ExpandConstant('{app}'), True);
end;

{ Digits at the start of S, taken off it. }
function TakeNumber(var S: String; var N: Integer): Boolean;
var
  I: Integer;
begin
  I := 1;
  while (I <= Length(S)) and (S[I] >= '0') and (S[I] <= '9') do
    I := I + 1;
  Result := I > 1;
  if Result then begin
    N := StrToInt(Copy(S, 1, I - 1));
    Delete(S, 1, I - 1);
  end;
end;

{ A number that sorts like the version, as update.ps1's Get-VersionKey: v1.4.0-pre.5 before
  v1.4.0-pre.12 before v1.4.0. -1 for anything that isn't a version. }
function VersionKey(V: String): Int64;
var
  Major, Minor, Patch, Pre, Stable: Integer;
  Key: Int64;
begin
  Result := -1;
  V := Trim(V);
  if (Length(V) > 0) and ((V[1] = 'v') or (V[1] = 'V')) then
    Delete(V, 1, 1);
  if not TakeNumber(V, Major) or (Copy(V, 1, 1) <> '.') then Exit;
  Delete(V, 1, 1);
  if not TakeNumber(V, Minor) or (Copy(V, 1, 1) <> '.') then Exit;
  Delete(V, 1, 1);
  if not TakeNumber(V, Patch) then Exit;
  Stable := 1;
  Pre := 0;
  if Copy(V, 1, 5) = '-pre.' then begin
    Delete(V, 1, 5);
    if not TakeNumber(V, Pre) then Exit;
    Stable := 0;
  end;
  Key := Major;
  Key := ((Key * 1000 + Minor) * 1000 + Patch) * 10 + Stable;
  Result := Key * 1000000 + Pre;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Raw: AnsiString;
  Installed: String;
  Attempt: Integer;
begin
  Result := '';
  if Moved then Exit;  { back and next again: the old app is aside already, keep it }
  AppPath := RemoveBackslash(ExpandConstant('{app}'));
  OldPath := Root('') + '\app.old';
  if not IsAppFolder(AppPath) then begin
    Result := 'YapTracker installs only into a folder YapTracker\app, not ' + AppPath + '.';
    Exit;
  end;
  HadApp := FileExists(AppPath + '\YapTracker.exe');  { a YapTracker to go back to (StartOldApp) }
  { Never a step back by itself, like update.ps1: an old setup.exe left in Downloads. Without
    YapTracker.exe (#737) there's nothing to keep: it installs. }
  if not FromApp and FileExists(AppPath + '\YapTracker.exe') and LoadStringFromFile(AppPath + '\release.txt', Raw) then begin
    Installed := Trim(String(Raw));
    if (VersionKey(Installed) > VersionKey('{#AppVersion}')) and
       (SuppressibleMsgBox('YapTracker ' + Installed + ' is installed, newer than this setup ({#AppVersion}). ' +
         'Put the older one in its place anyway?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES) then begin
      Result := 'Kept YapTracker ' + Installed + ': it is newer than this setup ({#AppVersion}).';
      Exit;
    end;
  end;
  LookAround;
  CloseYapTracker;
  { The old app goes aside, not away (update.ps1 swaps the same way): a cancelled or failed
    setup puts it back (DeinitializeSetup), and no file of the old version stays in the new one. }
  if FileExists(OldPath + '\YapTracker.exe') and not FileExists(AppPath + '\YapTracker.exe') then begin
    { A setup before couldn't put the old app back: app.old is the one that works. }
    DelTree(AppPath, True, True, True);
    Moved := True;
    Exit;
  end;
  if DirExists(OldPath) then
    DelTree(OldPath, True, True, True);
  if DirExists(AppPath) then begin
    { WebView2's helpers can hold the folder for a moment after the app is gone. }
    for Attempt := 1 to 20 do begin
      if RenameFile(AppPath, OldPath) then Break;
      Sleep(500);
    end;
    if DirExists(AppPath) then begin
      Result := 'Couldn''t move the old YapTracker in ' + AppPath + ' aside. Is it still running? Close it and try again.';
      Exit;
    end;
    Moved := True;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Choice: String;
  Code: Integer;
begin
  if CurStep = ssPostInstall then begin
    { The installed version, where update.ps1 looks for it. }
    SaveStringToFile(AppPath + '\release.txt', 'v{#AppVersion}' + #13#10, False);
    { Update now's setup (silent, /RELAUNCH) starts the new YapTracker itself, and only calls it
      done when that worked: a new exe that is gone or blocked (a virus scanner, #737) must not
      cost the old app. Done stays False then: DeinitializeSetup puts the old one back and
      starts it. }
    if WizardSilent and Relaunch then begin
      Choice := '';
      if IsFresh then begin
        if WizardIsTaskSelected('autostart') then Choice := '--autostart on' else Choice := '--autostart off';
      end;
      if not Exec(AppPath + '\YapTracker.exe', Choice, AppPath, SW_SHOWNORMAL, ewNoWait, Code) then begin
        Log('Could not start the new YapTracker (' + SysErrorMessage(Code) + '): the old one comes back');
        Exit;
      end;
    end;
    Done := True;
    if Moved then
      DelTree(OldPath, True, True, True);
  end;
end;

{ Update now's setup (/RELAUNCH) didn't finish: the YapTracker that quit for it starts again, so
  nobody is left without one. Only the one that was there before (HadApp), never a half-copied
  or a foreign exe. It may still be on its way out (a refusal comes within a second): waited
  for first, or the new start would find the old one running and step aside. }
procedure StartOldApp;
var
  Code: Integer;
begin
  if not (Relaunch and HadApp and FileExists(AppPath + '\YapTracker.exe')) then Exit;
  CloseYapTrackerIn(AppPath, False);
  Exec(AppPath + '\YapTracker.exe', '', AppPath, SW_SHOWNORMAL, ewNoWait, Code);
end;

procedure DeinitializeSetup;
var
  Attempt: Integer;
begin
  if Done then Exit;
  { Cancelled or failed after the old app went aside: Inno took its own files back, the old app
    goes back in place. A virus scanner can hold a fresh file for a moment: try for 10 s. }
  if not Moved then begin
    StartOldApp;  { refused or failed before anything was touched }
    Exit;
  end;
  for Attempt := 1 to 20 do begin
    if DirExists(AppPath) then
      DelTree(AppPath, True, True, True);
    if not DirExists(AppPath) then
      if RenameFile(OldPath, AppPath) then begin
        StartOldApp;
        Exit;
      end;
    Sleep(500);
  end;
  Log('Could not put the old app back from ' + OldPath);
  SuppressibleMsgBox('The setup didn''t finish, and the YapTracker you had couldn''t be put back. ' +
    'It''s safe in ' + OldPath + ': run the setup again, or rename that folder to "app".',
    mbError, MB_OK, IDOK);
end;

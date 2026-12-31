; Waver installer (Inno Setup 6). Built by .github/workflows/release.yml:
;   ISCC.exe packaging\waver.iss /DMyVersion=2.1.N
; Installs per user (no admin prompt) to %LOCALAPPDATA%\Programs\Waver, with FFmpeg included.
; Clips, settings and projects live outside the install folder, so upgrades and uninstalls never touch them.

#ifndef MyVersion
  #define MyVersion "2.1.0"
#endif

[Setup]
AppId={{6E7A2C4B-9C2B-4B1E-8F3D-57A1C0D9E2B4}
AppName=Waver
AppVersion={#MyVersion}
AppVerName=Waver {#MyVersion}
AppPublisher=Waver
AppPublisherURL=https://github.com/b-neless/clipper
AppSupportURL=https://github.com/b-neless/clipper/issues
AppUpdatesURL=https://github.com/b-neless/clipper/releases
AppCopyright=Waver contributors
VersionInfoVersion={#MyVersion}
VersionInfoProductName=Waver
VersionInfoDescription=Waver setup
DefaultDirName={localappdata}\Programs\Waver
DisableDirPage=auto
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
OutputDir=..\dist-installer
OutputBaseFilename=Waver-Setup
SetupIconFile=..\brand\waver.ico
UninstallDisplayIcon={app}\Waver.exe
UninstallDisplayName=Waver
WizardStyle=modern
WizardImageFile=..\brand\installer-wizard.bmp,..\brand\installer-wizard-2x.bmp
WizardSmallImageFile=..\brand\installer-small.bmp,..\brand\installer-small-2x.bmp
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=force
RestartApplications=no
SetupMutex=WaverSetupRunning
ChangesAssociations=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel1=Welcome to Waver
WelcomeLabel2=Waver keeps your best gaming moments ready to save, edit and share.%n%nEverything it needs is included, so there's nothing else to install. Your clips stay on this PC.

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[InstallDelete]
; clear the previous version's program files first, so no stale code is left behind (user data lives elsewhere)
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\ffmpeg"

[Files]
Source: "..\dist\Waver\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\staging\ffmpeg\*"; DestDir: "{app}\ffmpeg"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Waver"; Filename: "{app}\Waver.exe"; AppUserModelID: "Waver.Waver"
Name: "{autodesktop}\Waver"; Filename: "{app}\Waver.exe"; Tasks: desktopicon; AppUserModelID: "Waver.Waver"

[Run]
Filename: "{app}\Waver.exe"; Description: "Open Waver"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Waver.exe"; Flags: nowait; Check: RelaunchAfterUpdate
Filename: "{app}\Waver.exe"; Parameters: "--minimized"; Flags: nowait; Check: RelaunchToTray

[UninstallRun]
; Waver itself keeps its sign-in entry (Settings > Open Waver when Windows starts), so uninstalling removes it.
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM Waver.exe"; Flags: runhidden; RunOnceId: "StopWaver"
Filename: "{sys}\reg.exe"; Parameters: "delete ""HKCU\Software\Microsoft\Windows\CurrentVersion\Run"" /v Waver /f"; Flags: runhidden; RunOnceId: "RemoveStartup"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\ffmpeg"

[Code]
// Silent updates started by Waver pass /RELAUNCH=1 so Waver opens again when the install finishes.
function RelaunchAfterUpdate(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;

// An update Waver installed by itself while it sat in the tray (/RELAUNCH=2): reopen it in the tray.
function RelaunchToTray(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:RELAUNCH|0}') = '2');
end;

// Make sure no Waver (or its FFmpeg) still holds files we're about to replace.
// Only programs running from the install folder are closed. An update is started BY Waver, so closing
// "Waver.exe and everything it started" (taskkill /T) closed this installer too and the update never happened.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Dir, Cmd: String;
begin
  Dir := ExpandConstant('{app}') + '\';
  StringChangeEx(Dir, '''', '''''', True);  // double any quote mark in the path for PowerShell
  Cmd := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$d = ''' + Dir + '''; ' +
         'Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) } | ' +
         'Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 500"';
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Cmd, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;

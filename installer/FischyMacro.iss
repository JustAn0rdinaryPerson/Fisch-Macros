; Inno Setup script for the Parallax installer (FischyMacro-Setup-<version>.exe).
; Built by .github/workflows/ci.yml, or by hand after installer\build.bat:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.1.0 installer\FischyMacro.iss
; Settings, history and logs live in %APPDATA%\FischyMacro, not in the install folder, so
; updating or uninstalling never touches them.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
; Never change AppId: Windows uses it to recognise updates of the same app.
AppId={{C9C1B8A0-3659-4145-8462-525852F5FF7B}
AppName=Parallax
AppVersion={#AppVersion}
AppVerName=Parallax {#AppVersion}
AppPublisher=Parallax contributors
AppPublisherURL=https://github.com/JustAn0rdinaryPerson/Fisch-Macros
AppSupportURL=https://github.com/JustAn0rdinaryPerson/Fisch-Macros/issues
AppUpdatesURL=https://github.com/JustAn0rdinaryPerson/Fisch-Macros/releases
VersionInfoVersion={#AppVersion}
; Installs for the current user by default (no admin prompt). The first page lets people
; install for everyone instead, which asks for admin.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\Parallax
DisableDirPage=no
DisableProgramGroupPage=yes
DefaultGroupName=Parallax
UninstallDisplayName=Parallax
UninstallDisplayIcon={app}\FischyMacro.exe
SetupIconFile=..\fisch_macro\assets\icon.ico
; Tells Windows to refresh its icon cache after installing, so shortcuts show a new app icon
; right away instead of the old one Windows remembered for this path.
ChangesAssociations=yes
LicenseFile=..\LICENSE
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; The uninstaller offers to delete %APPDATA%\FischyMacro (see [Code]); that is meant.
UsedUserAreasWarning=no
CloseApplications=yes
RestartApplications=no
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist\installer
OutputBaseFilename=FischyMacro-Setup-{#AppVersion}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
; Clear the previous version's program files so nothing old is left behind after an update.
Type: filesandordirs; Name: "{app}\_internal"
; The app was called Fischy Macro before Dec 2026: remove the shortcuts under the old name.
Type: files; Name: "{autoprograms}\Fischy Macro.lnk"
Type: files; Name: "{autodesktop}\Fischy Macro.lnk"

[Files]
Source: "..\dist\FischyMacro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; AppUserModelID matches the one the app sets for itself (app.py), so Windows ties the running
; app's taskbar button to these shortcuts and shows their (shark) icon instead of a generic one.
Name: "{autoprograms}\Parallax"; Filename: "{app}\FischyMacro.exe"; AppUserModelID: "FischyMacro.App"
Name: "{autodesktop}\Parallax"; Filename: "{app}\FischyMacro.exe"; AppUserModelID: "FischyMacro.App"; Tasks: desktopicon

[Run]
; Windows' own icon cache refresh, for shortcuts that still show the previous icon.
Filename: "{sys}\ie4uinit.exe"; Parameters: "-show"; Flags: runhidden nowait skipifdoesntexist
Filename: "{app}\FischyMacro.exe"; Description: "Open Parallax"; Flags: nowait postinstall skipifsilent runasoriginaluser
; The in-app updater runs setup silently with /RELAUNCH=1 so the app comes back by itself.
Filename: "{app}\FischyMacro.exe"; Flags: nowait runasoriginaluser; Check: ShouldRelaunch

[UninstallDelete]
; Downloaded update installers are never worth keeping.
Type: filesandordirs; Name: "{userappdata}\FischyMacro\updates"

[Code]
function ShouldRelaunch(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;

// After the program files are removed, ask whether to delete the user's own data too.
// The default (and a silent uninstall) keeps it, so reinstalling later brings everything back.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data, OldData: String;
begin
  if CurUninstallStep <> usPostUninstall then
    exit;
  Data := ExpandConstant('{userappdata}\FischyMacro');
  OldData := ExpandConstant('{userappdata}\FischMacro');
  if not DirExists(Data) and not DirExists(OldData) then
    exit;
  if SuppressibleMsgBox('Parallax has been removed.' + #13#10#13#10 +
      'Do you also want to delete your settings, profiles, catch history, learned rod data, ' +
      'logs and screenshots?' + #13#10#13#10 +
      'Choose No to keep them in ' + Data + ', so they come back if you reinstall later.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
  begin
    DelTree(Data, True, True, True);
    DelTree(OldData, True, True, True);
  end;
end;

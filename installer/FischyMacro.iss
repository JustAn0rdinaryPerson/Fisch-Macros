; Inno Setup script for the Fischy Macro installer (FischyMacro-Setup-<version>.exe).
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
AppName=Fischy Macro
AppVersion={#AppVersion}
AppVerName=Fischy Macro {#AppVersion}
AppPublisher=Fischy Macro contributors
AppPublisherURL=https://github.com/JustAn0rdinaryPerson/Fisch-Macros
AppSupportURL=https://github.com/JustAn0rdinaryPerson/Fisch-Macros/issues
AppUpdatesURL=https://github.com/JustAn0rdinaryPerson/Fisch-Macros/releases
VersionInfoVersion={#AppVersion}
; Installs for the current user by default (no admin prompt). The first page lets people
; install for everyone instead, which asks for admin.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\Fischy Macro
DisableDirPage=no
DisableProgramGroupPage=yes
DefaultGroupName=Fischy Macro
UninstallDisplayName=Fischy Macro
UninstallDisplayIcon={app}\FischyMacro.exe
SetupIconFile=..\fisch_macro\assets\icon.ico
LicenseFile=..\LICENSE
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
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

[Files]
Source: "..\dist\FischyMacro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Fischy Macro"; Filename: "{app}\FischyMacro.exe"
Name: "{autodesktop}\Fischy Macro"; Filename: "{app}\FischyMacro.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\FischyMacro.exe"; Description: "Open Fischy Macro"; Flags: nowait postinstall skipifsilent runasoriginaluser
; The in-app updater runs setup silently with /RELAUNCH=1 so the app comes back by itself.
Filename: "{app}\FischyMacro.exe"; Flags: nowait runasoriginaluser; Check: ShouldRelaunch

[Code]
function ShouldRelaunch(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;

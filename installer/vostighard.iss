; Windows installer, built by `python -m tools.build_windows` with Inno Setup 6 after PyInstaller.
; Per user (no administrator): the program in %LOCALAPPDATA%\Programs\Vostighard; the database,
; covers and settings live elsewhere (%LOCALAPPDATA%\Vostighard) and stay after uninstalling.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Vostighard"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"
#define RunName "Vostighard Servidor"

[Setup]
AppId={{6B0E7C1D-3F2A-4E8B-9C51-7A2D4F6E8B93}
AppName=Vostighard
AppVersion={#AppVersion}
AppVerName=Vostighard {#AppVersion}
AppPublisher=Facundo Fleitas
AppPublisherURL=https://github.com/FacundoIFleitas/Vostighard
DefaultDirName={localappdata}\Programs\Vostighard
DefaultGroupName=Vostighard
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=vostighard-setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\Vostighard.exe
UninstallDisplayName=Vostighard
CloseApplications=force
RestartApplications=no
LicenseFile=..\LICENSE
#ifdef SetupIcon
SetupIconFile={#SetupIcon}
#endif

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Acceso directo en el escritorio"; Flags: unchecked
Name: "server"; Description: "Servidor para el celular: arranca solo con Windows (después vinculá el celular en Configuración → Celulares)"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; a new version replaces the whole bundle: no stale modules from the previous one
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\Vostighard"; Filename: "{app}\Vostighard.exe"
Name: "{group}\Desinstalar Vostighard"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Vostighard"; Filename: "{app}\Vostighard.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "{#RunKey}"; ValueType: string; ValueName: "{#RunName}"; ValueData: """{app}\Vostighard.exe"" server --port 8765"; Tasks: server

[Run]
Filename: "{app}\Vostighard.exe"; Parameters: "server --port 8765"; Flags: nowait runhidden; Tasks: server
Filename: "{app}\Vostighard.exe"; Description: "Abrir Vostighard"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; the server has no window: stop it so its files can be deleted
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM Vostighard.exe"; Flags: runhidden; RunOnceId: "StopVostighard"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { the app itself can turn the server on later (Configuración → Celulares), so always take it out }
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, '{#RunKey}', '{#RunName}');
end;

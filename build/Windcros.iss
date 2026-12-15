; Windcros Inno Setup installer script (Windows)
#ifndef MyAppVersion
#define MyAppVersion "0.0.0"
#endif
#define MyAppName "Windcros"
#define MyAppPublisher "Windcros"
#define MyAppExeName "Windcros.exe"

[Setup]
AppId={{7B8E3A2F-4C5D-4E6F-9A1B-2C3D4E5F6071}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Windcros
DisableProgramGroupPage=yes
; NOTE: paths in this script are relative to the .iss file location (build/),
; so repo-root files are referenced as ..\LICENSE, ..\dist\..., etc.
LicenseFile=..\LICENSE
OutputDir=..\dist-artifacts
OutputBaseFilename=Windcros-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\Windcros\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Windcros"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\Windcros"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,Windcros}"; Flags: nowait postinstall skipifsilent

; AnyFile Desk - Inno Setup Installer Script
; Builds a compact, solid-compressed offline Windows installer

#define MyAppName "AnyFile Desk"
#define MyAppVersion "1.1.1"
#define MyAppPublisher "AnyFile Desk Contributors"
#define MyAppURL "https://github.com/NoobNo3/anyfile-desk"
#define MyAppExeName "AnyFileDesk.exe"

[Setup]
AppId={{A7E4C910-5B21-4D88-9F1A-6C4E8A31D20F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoDescription=AnyFile Desk Offline File Converter & Compressor Installer
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
InfoBeforeFile=INCLUDED_ENGINES.txt
OutputDir=..\Output
OutputBaseFilename=AnyFileDesk_Setup
SetupIconFile=..\assets\AnyFileDesk.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Types]
Name: "full"; Description: "Complete Offline Installation (All Engines Included)"

[Components]
Name: "core"; Description: "AnyFile Desk Core - Desktop UI, Image, PDF & Document Engines (Required)"; Types: full; Flags: fixed
Name: "ffmpeg"; Description: "FFmpeg Engine - Offline Video & Audio Conversion/Compression (Required)"; Types: full; Flags: fixed
Name: "qpdf"; Description: "qpdf Engine - Offline PDF Optimizer & Unlocker (Required)"; Types: full; Flags: fixed

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Core PyInstaller app bundle
Source: "..\dist\AnyFileDesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: core
Source: "..\THIRD_PARTY_LICENSES.txt"; DestDir: "{app}"; Flags: ignoreversion; Components: core
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion; Components: core

; Bundled FFmpeg binaries (external GPL v3 CLI subprocesses)
Source: "..\vendor\bin\ffmpeg.exe"; DestDir: "{app}\bin"; Flags: ignoreversion skipifsourcedoesntexist; Components: ffmpeg
Source: "..\vendor\bin\ffprobe.exe"; DestDir: "{app}\bin"; Flags: ignoreversion skipifsourcedoesntexist; Components: ffmpeg

; Bundled qpdf binaries + DLLs (external Apache 2.0 CLI subprocess)
Source: "..\vendor\bin\qpdf\*"; DestDir: "{app}\bin\qpdf"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist; Components: qpdf

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Third-Party Licenses"; Filename: "{app}\THIRD_PARTY_LICENSES.txt"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent


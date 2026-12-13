; AnyFile Desk - Inno Setup Installer Script
; Builds a single offline Windows installer (AnyFileDesk_Setup.exe)

#define MyAppName "AnyFile Desk"
#define MyAppVersion "1.0.0"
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
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\Output
OutputBaseFilename=AnyFileDesk_Setup
SetupIconFile=..\assets\AnyFileDesk.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Types]
Name: "full"; Description: "Full installation (Recommended - All File Types)"
Name: "compact"; Description: "Compact installation (Images, PDF & Documents only)"
Name: "custom"; Description: "Custom installation"; Flags: iscustom

[Components]
Name: "core"; Description: "AnyFile Desk Core (Images, PDF & Document Engines)"; Types: full compact custom; Flags: fixed
Name: "ffmpeg"; Description: "FFmpeg Engine (Video & Audio Compression/Conversion)"; Types: full
Name: "qpdf"; Description: "qpdf Engine (Advanced Lossless PDF Structure Optimizer)"; Types: full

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

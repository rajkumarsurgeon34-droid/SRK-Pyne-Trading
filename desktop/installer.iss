; Inno Setup script — builds dist\SRK-Pyne-Trading-Setup.exe
#define AppName "SRK Pyne Trading"
#define AppVersion "1.0.1"

[Setup]
AppId={{6C2F7E1A-5B8D-4E1F-9A3C-5352B50594E0}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Dr. M. Rajkumar (SRK)
DefaultDirName={autopf}\SRK Pyne Trading
DefaultGroupName=SRK Pyne Trading
OutputDir=..\dist
OutputBaseFilename=SRK-Pyne-Trading-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\SRK Pyne Trading.exe
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
PrivilegesRequiredOverridesAllowed=dialog

[Files]
Source: "..\dist\SRK Pyne Trading\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\SRK Pyne Trading"; Filename: "{app}\SRK Pyne Trading.exe"
Name: "{group}\SRK Pyne Trading (this PC only, no phone)"; Filename: "{app}\SRK Pyne Trading.exe"; Parameters: "--no-phone"
Name: "{autodesktop}\SRK Pyne Trading"; Filename: "{app}\SRK Pyne Trading.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Run]
Filename: "{app}\SRK Pyne Trading.exe"; Description: "Open SRK Pyne Trading"; Flags: nowait postinstall skipifsilent

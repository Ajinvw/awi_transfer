; Inno Setup script. Uninstalling never touches copied files or %LOCALAPPDATA%\AWI Transfer (job history).
#ifndef AppVersion
  #error Pass the version: iscc /DAppVersion=1.2.3 installer.iss (build.ps1 does this)
#endif
[Setup]
AppId={{7B0C5B52-8C2E-4B7B-9D55-AF1B6C0E7A31}
AppName=AWI Transfer
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}.0
MinVersion=10.0.17763
SetupIconFile=awi.ico
WizardStyle=modern
AppPublisher=AWI Transfer
DefaultDirName={autopf}\AWI Transfer
DefaultGroupName=AWI Transfer
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=AWITransferSetup
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\AWITransfer.exe

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\AWITransfer\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\AWI Transfer"; Filename: "{app}\AWITransfer.exe"
Name: "{autodesktop}\AWI Transfer"; Filename: "{app}\AWITransfer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AWITransfer.exe"; Description: "Start AWI Transfer"; Flags: nowait postinstall skipifsilent

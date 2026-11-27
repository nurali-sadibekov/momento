; Inno Setup script. Driven by build.bat, which passes:
;   /DAppVersion=<any text>   /DSourceExe=<path to the built Momento exe>   /DOutputDir=<folder>
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E2B1C0A-3F5D-4B8E-9A47-5C1D2E7F0B93}
AppName=Momento
AppVersion={#AppVersion}
AppPublisher=Momento
DefaultDirName={autopf}\Momento
DefaultGroupName=Momento
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#OutputDir}
OutputBaseFilename=Momento-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\Momento.exe
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "{#SourceExe}"; DestDir: "{app}"; DestName: "Momento.exe"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Momento"; Filename: "{app}\Momento.exe"
Name: "{autodesktop}\Momento"; Filename: "{app}\Momento.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Momento.exe"; Description: "Launch Momento"; Flags: nowait postinstall skipifsilent

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{B6A2C5D4-7E1F-4A3B-9C0D-5F2E8A1B7C33}
AppName=Hauler
AppVersion={#AppVersion}
AppPublisher=Mustdusty8484
AppPublisherURL=https://github.com/Mustdusty8484/Hauler
DefaultDirName={autopf}\Hauler
DefaultGroupName=Hauler
OutputDir=..\dist
OutputBaseFilename=HaulerSetup
Compression=lzma
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
WizardStyle=modern
UninstallDisplayIcon={app}\Hauler.exe

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "plugin"; Description: "Install the Roblox Studio plugin"; GroupDescription: "Roblox Studio:"

[Files]
Source: "..\dist\Hauler.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\plugin\Hauler.plugin.lua"; DestDir: "{localappdata}\Roblox\Plugins"; DestName: "Hauler.lua"; Flags: ignoreversion; Tasks: plugin

[Icons]
Name: "{group}\Hauler"; Filename: "{app}\Hauler.exe"
Name: "{autodesktop}\Hauler"; Filename: "{app}\Hauler.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Hauler.exe"; Description: "Launch Hauler"; Flags: nowait postinstall skipifsilent

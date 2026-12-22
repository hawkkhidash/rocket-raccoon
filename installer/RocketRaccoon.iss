; Rocket Raccoon AI Assistant — Windows Setup Installer Script (Inno Setup 6)
; Packages ONLY clean application binaries (_internal, RocketRaccoon.exe, .env.example).
; Never bundles user secrets, database, logs, screenshots, or cached voice models.

#define MyAppName "Rocket Raccoon AI Assistant"
#define MyAppShortName "Rocket Raccoon"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "hawkkhidash"
#define MyAppURL "https://github.com/hawkkhidash/rocket-raccoon"
#define MyAppExeName "RocketRaccoon.exe"

[Setup]
AppId={{8F6C2B5E-9A14-4D3A-B27E-9E2C47F11B09}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\RocketRaccoon
DefaultGroupName={#MyAppShortName}
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installer
OutputBaseFilename=RocketRaccoon-Setup
SetupIconFile=..\ui\assets\rocket_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\RocketRaccoon\RocketRaccoon.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\RocketRaccoon\.env.example"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\RocketRaccoon\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
Name: "{app}\database"
Name: "{app}\logs"
Name: "{app}\models"
Name: "{app}\screenshots"

[Icons]
Name: "{autoprograms}\{#MyAppShortName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppShortName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppShortName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

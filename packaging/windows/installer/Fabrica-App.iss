
#define MyAppName "FÁBRICA - APP"
#define MyAppVersion "1.1.0-preview"
#define MyAppPublisher "Fábrica App"
#define MyAppExeName "Fabrica-App.exe"

[Setup]
AppId={{A4D7C16B-4A12-4A3D-9F4C-9B4E53FD9201}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Fabrica-App
DefaultGroupName=Fabrica-App
OutputDir=output
OutputBaseFilename=Fabrica-App-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}

[Files]
Source: "..\..\..\dist\Fabrica-App\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\FÁBRICA - APP"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\FÁBRICA - APP"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"; Flags: unchecked

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Executar FÁBRICA - APP"; Flags: nowait postinstall skipifsilent

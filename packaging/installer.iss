; Instalador do Fábrica App (Inno Setup 6).
; Uso: iscc /DAppVersion=3.0.0 packaging\installer.iss
#ifndef AppVersion
  #define AppVersion "3.0.0"
#endif

[Setup]
AppId={{7C6A1E52-3B7B-4E0B-9C51-2F0A9B7E3F10}
AppName=Fábrica App
AppVersion={#AppVersion}
AppPublisher=Aldeir de Moura Costa
DefaultDirName={autopf}\Fabrica App
DefaultGroupName=Fábrica App
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=output
OutputBaseFilename=FabricaApp-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayIcon={app}\FabricaApp.exe
SetupIconFile=app.ico

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "..\dist\FabricaApp\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Fábrica App"; Filename: "{app}\FabricaApp.exe"
Name: "{autodesktop}\Fábrica App"; Filename: "{app}\FabricaApp.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\FabricaApp.exe"; Description: "Abrir o Fábrica App"; Flags: nowait postinstall skipifsilent

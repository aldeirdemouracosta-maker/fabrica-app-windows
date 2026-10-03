; Instalador do Fábrica App (Inno Setup 6).
; Uso: iscc /DAppVersion=3.4.2 packaging\installer.iss
#ifndef AppVersion
  #define AppVersion "3.4.2"
#endif

[Setup]
AppId={{7C6A1E52-3B7B-4E0B-9C51-2F0A9B7E3F10}
AppName=Fábrica App
AppVersion={#AppVersion}
AppPublisher=Aldeir de Moura Costa
AppCopyright=© 2026 Aldeir de Moura Costa. Todos os direitos reservados.
; Contrato de licença: o instalador só continua se o usuário aceitar.
LicenseFile=..\fabrica\legal\LICENCA.txt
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
Source: "..\fabrica\legal\*.txt"; DestDir: "{app}\Licencas"; Flags: ignoreversion

[Icons]
Name: "{group}\Fábrica App"; Filename: "{app}\FabricaApp.exe"
Name: "{autodesktop}\Fábrica App"; Filename: "{app}\FabricaApp.exe"; Tasks: desktopicon
Name: "{group}\Licença e avisos de terceiros"; Filename: "{app}\Licencas"

[Run]
Filename: "{app}\FabricaApp.exe"; Description: "Abrir o Fábrica App"; Flags: nowait postinstall skipifsilent

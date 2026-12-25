; Inno Setup Script for StatementParser
[Setup]
AppName=StatementParser
AppVersion=1.0.0
AppPublisher=StatementParser
DefaultDirName={autopf}\StatementParser
DefaultGroupName=StatementParser
OutputDir=..\..\dist\installer
OutputBaseFilename=StatementParser_Setup_1.0.0
SetupIconFile=..\assets\icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\StatementParser\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\StatementParser"; Filename: "{app}\StatementParser.exe"
Name: "{autodesktop}\StatementParser"; Filename: "{app}\StatementParser.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\StatementParser.exe"; Description: "Launch StatementParser"; Flags: nowait postinstall skipifsilent

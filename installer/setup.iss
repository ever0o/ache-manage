; ache-manager Inno Setup script
; Build: ISCC.exe installer\setup.iss

#define MyAppName "Ache Manager"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "ache-manager"
#define MyAppExeName "ache-manager.exe"

[Setup]
AppId={{E9F2A6B3-5C4D-4E8F-9A1B-2C3D4E5F6A7B}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\AcheManager
DefaultGroupName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir=Output
OutputBaseFilename=AcheManager-Setup-{#MyAppVersion}
SetupIconFile=..\app\assets\icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
; 静默升级（/SILENT）时自动关闭正在运行的应用，重启由 [Run] 段负责
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\ache-manager\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 数据库连接配置：由已提交的模板生成（config.ini 含明文密码不入库），
; 仅首次安装写入，升级安装保留用户已改的配置不被覆盖
Source: "..\config.example.ini"; DestDir: "{app}"; DestName: "config.ini"; Flags: onlyifdoesntexist

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent
; 静默安装（应用内自动更新）完成后无条件重新启动应用
Filename: "{app}\{#MyAppExeName}"; Flags: nowait runasoriginaluser; Check: WizardSilent

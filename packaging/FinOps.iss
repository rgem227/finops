#define MyAppName "财务运营分析系统"
#define MyAppVersion "0.2.5"
#define MyAppPublisher "FinOps"
#define MyAppExeName "app\FinOps.exe"
#define MyAppPlatform "Windows_x64"

[Setup]
AppId={{9E4B8B82-8A2A-4C20-B49F-63F9BDB7D9A1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion} ({#MyAppPlatform})
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\FinOps
DefaultGroupName={#MyAppName}
OutputDir=..\build\release
OutputBaseFilename=FinOps_{#MyAppPlatform}_{#MyAppVersion}_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\finops\ui\icons\app_logo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} {#MyAppPlatform} 安装程序
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

[Files]
Source: "..\build\release\FinOps\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

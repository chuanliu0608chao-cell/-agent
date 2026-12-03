#define MyAppName "打印机排障 Agent"
#define MyAppVersion "4.6.0"
#define MyAppPublisher "PrinterAgent"
#define MyAppExeName "PrinterAgentWeb.exe"

[Setup]
AppId={{8F3A7C2E-4D6B-4E1A-9C5F-2A7B8D9E1F30}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\PrinterAgent
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=PrinterAgent_Setup_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
SetupIconFile=..\assets\printer_agent.ico
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupAppTitle=安装
SetupWindowTitle=安装 - %1
UninstallAppTitle=卸载
UninstallAppFullTitle=%1 卸载
ConfirmTitle=确认
ButtonBack=< 上一步(&B)
ButtonNext=下一步(&N) >
ButtonInstall=安装(&I)
ButtonOK=确定
ButtonCancel=取消
ButtonYes=是(&Y)
ButtonYesToAll=全部是(&A)
ButtonNo=否(&N)
ButtonNoToAll=全部否(&O)
ButtonFinish=完成(&F)
ButtonBrowse=浏览(&B)...
ButtonWizardBrowse=浏览(&R)...
ButtonNewFolder=新建文件夹(&M)
WelcomeLabel1=欢迎安装 [name]
WelcomeLabel2=本向导将安装 [name/ver] 到您的电脑。%n%n安装过程不会修改系统服务或驱动；修复动作只会在您手动确认后请求管理员权限。%n%n建议关闭正在运行的打印机相关程序，然后继续。
SelectDirDesc=[name] 应该安装到哪里？
SelectDirLabel3=安装程序将把 [name] 安装到以下文件夹。
SelectDirBrowseLabel=点击“浏览”选择其他文件夹；若直接点击“下一步”，则安装到上面的文件夹。
SelectTasksDesc=需要执行哪些附加任务？
SelectTasksLabel2=请选择安装程序要执行的附加任务，然后点击“下一步”。
ReadyLabel1=安装程序已准备好，即将开始安装 [name]。
ReadyLabel2a=点击“安装”开始安装，或点击“上一步”检查或更改设置。
ReadyLabel2b=点击“安装”开始安装。
ReadyMemoUserInfo=用户信息：
ReadyMemoDir=目标位置：
ReadyMemoType=安装类型：
ReadyMemoComponents=选定组件：
ReadyMemoGroup=开始菜单文件夹：
ReadyMemoTasks=附加任务：
InstallingLabel=正在安装 [name]，请稍候…
FinishedHeadingLabel=[name] 安装完成
FinishedLabelNoIcons=安装程序已完成 [name] 的安装。
FinishedLabel=安装程序已完成 [name] 的安装。可通过开始菜单或桌面快捷方式启动。
FinishedRestartLabel=要完成 [name] 的安装，需要重启电脑。现在重启吗？
FinishedRestartMessage=要完成 [name] 的安装，需要重启电脑。%n%n现在重启吗？
ConfirmUninstall=确定要完全删除 %1 及其所有组件吗？
UninstallStatusLabel=正在从您的电脑中删除 %1，请稍候。
UninstalledAll=%1 已成功从您的电脑中删除。
UninstalledMost=%1 卸载完成。%n%n部分元素未能删除，可手动删除。
UninstalledAndNeedsRestart=要完成 %1 的卸载，需要重启电脑。%n%n现在重启吗？
UninstallNotFound=文件“%1”不存在，无法卸载。
UninstallOpenError=无法打开文件“%1”，无法卸载。
UninstallAppRunningError=卸载程序检测到 %1 正在运行。%n%n请关闭它的所有实例，然后点击“确定”继续，或点击“取消”退出。
UninstallOnlyOnWin64=此安装只能在 64 位 Windows 上卸载。
UninstallDataCorrupted=“%1”文件已损坏，无法卸载。
UninstallDisplayNameMark=%1（%2）
UninstallDisplayNameMark32Bit=32 位
UninstallDisplayNameMark64Bit=64 位
UninstallDisplayNameMarkAllUsers=所有用户
UninstallDisplayNameMarkCurrentUser=当前用户

ConfirmDeleteSharedFileTitle=删除共享文件？
ConfirmDeleteSharedFile2=系统显示以下共享文件已不再被任何程序使用。要卸载并删除这个共享文件吗？%n%n如果有程序仍在使用该文件，删除后可能导致那些程序无法正常工作。如果不确定，请选择“否”。保留该文件不会造成损害。
SelectDirectoryLabel=请指定下一张磁盘的位置。
ButtonStopDownload=停止下载(&S)
ButtonStopExtraction=停止解压(&S)

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: unchecked

[Files]
Source: "..\dist\PrinterAgentWeb.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\PrinterAgentHelper.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\使用说明.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--route print_studio"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--route print_studio"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--route print_studio"; Description: "启动并打开打印工作台"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
# 4.6.0 起不再分发旧版 Tkinter 入口，升级/卸载时主动清理旧版残留
Type: files; Name: "{app}\PrinterAgent.exe"
Type: filesandordirs; Name: "{app}"
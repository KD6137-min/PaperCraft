; Stable per-user installation. No user-data deletion and no forced process close.
#ifndef AppVersion
  #error AppVersion must come from app.APP_VERSION
#endif
#ifndef SourceDir
  #error SourceDir is required
#endif
#ifndef OutputDir
  #error OutputDir is required
#endif
[Setup]
AppId={{1F9B6A57-048B-4DDD-A7EF-94781039E126}
AppName=答题卡生成器
AppVersion={#AppVersion}
AppVerName=答题卡生成器 {#AppVersion}
AppPublisher=PaperCraft
DefaultDirName={localappdata}\Programs\PaperCraft\AnswerCard
DefaultGroupName=答题卡生成器
PrivilegesRequired=lowest
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=answer-card-{#AppVersion}-windows-x64
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\答题卡生成器.exe
CloseApplications=no
RestartApplications=no
AppMutex=Global\PaperCraft.AnswerCard.Running
SetupMutex=Global\PaperCraft.AnswerCard.Setup
VersionInfoVersion={#AppVersion}
VersionInfoProductName=答题卡生成器
[Languages]
Name: "chinesesimp"; MessagesFile: "ChineseSimplified.isl"
[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; Flags: unchecked
[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\答题卡生成器"; Filename: "{app}\答题卡生成器.exe"; AppUserModelID: "PaperCraft.AnswerCard.Offline"
Name: "{autodesktop}\答题卡生成器"; Filename: "{app}\答题卡生成器.exe"; Tasks: desktopicon; AppUserModelID: "PaperCraft.AnswerCard.Offline"
[INI]
Filename: "{app}\installation.ini"; Section: "Installation"; Key: "Product"; String: "PaperCraft.AnswerCard"
Filename: "{app}\installation.ini"; Section: "Installation"; Key: "Version"; String: "{#AppVersion}"
[UninstallDelete]
Type: files; Name: "{app}\installation.ini"
[Code]
var InstallGate: THandle;
function CreateMutex(lpAttributes: Integer; bInitialOwner: Boolean; lpName: String): THandle;
  external 'CreateMutexW@kernel32.dll stdcall';
function WaitForSingleObject(hHandle: THandle; dwMilliseconds: Cardinal): Cardinal;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function ReleaseMutex(hHandle: THandle): Boolean;
  external 'ReleaseMutex@kernel32.dll stdcall';
function CloseHandle(hObject: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';
function InitializeSetup(): Boolean;
var WaitResult: Cardinal;
begin
  Result := False;
  InstallGate := CreateMutex(0, False, 'Global\PaperCraft.AnswerCard.InstallGate');
  if InstallGate = 0 then Exit;
  WaitResult := WaitForSingleObject(InstallGate, 0);
  Result := (WaitResult = 0) or (WaitResult = $80);
  if not Result then begin
    CloseHandle(InstallGate); InstallGate := 0;
    SuppressibleMsgBox('另一个安装或启动操作正在进行，请稍后重试。', mbError, MB_OK, IDOK);
  end;
end;
procedure DeinitializeSetup();
begin
  if InstallGate <> 0 then begin ReleaseMutex(InstallGate); CloseHandle(InstallGate); end;
end;

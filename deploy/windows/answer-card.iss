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
DisableDirPage=no
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=answer-card-{#AppVersion}-windows-x64
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\程序文件\答题卡生成器.exe
UninstallFilesDir={app}\程序文件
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
[Dirs]
Name: "{app}\我的答题卡"; Flags: uninsneveruninstall
Name: "{app}\导出文件"; Flags: uninsneveruninstall
Name: "{app}\软件数据"; Flags: uninsneveruninstall
[Files]
Source: "{#SourceDir}\update-helper.exe"; Flags: dontcopy
Source: "{#SourceDir}\*"; DestDir: "{app}\程序文件"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\答题卡生成器"; Filename: "{app}\程序文件\答题卡生成器.exe"; AppUserModelID: "PaperCraft.AnswerCard.Offline"
Name: "{autodesktop}\答题卡生成器"; Filename: "{app}\程序文件\答题卡生成器.exe"; Tasks: desktopicon; AppUserModelID: "PaperCraft.AnswerCard.Offline"
Name: "{app}\答题卡生成器"; Filename: "{app}\程序文件\答题卡生成器.exe"; WorkingDir: "{app}\程序文件"
[INI]
Filename: "{app}\程序文件\installation.ini"; Section: "Installation"; Key: "Layout"; String: "2"
Filename: "{app}\程序文件\installation.ini"; Section: "Installation"; Key: "Product"; String: "PaperCraft.AnswerCard"
Filename: "{app}\程序文件\installation.ini"; Section: "Installation"; Key: "Version"; String: "{#AppVersion}"
[UninstallRun]
Filename: "{app}\程序文件\update-helper.exe"; Parameters: "--migration uninstall --root ""{app}"" --report ""{app}\软件数据\更新\uninstall-status.json"""; Flags: runhidden waituntilterminated; RunOnceId: "PaperCraftStorageCleanup"
[UninstallDelete]
Type: files; Name: "{app}\软件数据\更新\uninstall-status.ini"
Type: files; Name: "{app}\程序文件\installation.ini"
[Code]
var
  InstallGate: THandle;
  LegacyPage: TInputFileWizardPage;
  MigrationReport: String;
  MigrationHelper: String;

function Quote(Value: String): String;
begin Result := '"' + Value + '"'; end;

function RunMigration(Action: String; Extra: String): Integer;
var Code: Integer;
begin
  if not FileExists(MigrationHelper) then ExtractTemporaryFile('update-helper.exe');
  if not Exec(MigrationHelper, '--migration ' + Action + ' --root ' + Quote(WizardDirValue) +
       ' --report ' + Quote(MigrationReport) + Extra, '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Result := -1
  else Result := Code;
end;

function MigrationMessage(): String;
begin
  Result := GetIniString('Migration', 'Message', '无法完成安全检查，未清理旧程序。', ChangeFileExt(MigrationReport, '.ini'));
end;

procedure InitializeWizard();
begin
  MigrationHelper := ExpandConstant('{tmp}\update-helper.exe');
  MigrationReport := ExpandConstant('{tmp}\portable-migration.json');
  LegacyPage := CreateInputFilePage(wpSelectDir, '迁移旧免安装版（可选）',
    '正在运行的旧版会自动检测；已关闭的旧版可以在此选择。',
    '请先保存答题卡。只有新版安装并验证成功后，才清理已核验的旧 EXE。不会删除旧文件夹、答题卡、PDF 或题图；未知版本不会删除。');
  LegacyPage.Add('旧版程序（不需要迁移可留空）：', '程序文件 (*.exe)|*.exe', '.exe');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var Code: Integer; Extra: String;
begin
  Result := '';
  { Refuse overwriting the unpublished flat-layout test installation. Its upgrade
    needs an explicit migration, not an unsafe mixed root with teacher files. }
  if FileExists(ExpandConstant('{app}\installation.ini')) then begin
    Result := '此目录是旧的内部测试安装版，请选择新的独立目录；原答题卡文件不会移动或删除。';
    Exit;
  end;
  Code := RunMigration('prepare', '');
  if Code <> 0 then begin Result := MigrationMessage(); Exit; end;
  Extra := '';
  if LegacyPage.Values[0] <> '' then Extra := ' --selected ' + Quote(LegacyPage.Values[0]);
  Code := RunMigration('scan', Extra);
  if Code <> 0 then Result := MigrationMessage();
end;

procedure CurStepChanged(CurStep: TSetupStep);
var Code: Integer;
begin
  if (CurStep = ssPostInstall) and (ExpandConstant('{param:UPDATER|0}') <> '1') then begin
    WizardForm.StatusLabel.Caption := '正在验证新版；验证成功前不会删除旧程序…';
    Code := RunMigration('finish', '');
    if Code <> 0 then SuppressibleMsgBox(MigrationMessage(), mbInformation, MB_OK, IDOK);
  end;
end;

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

function InitializeUninstall(): Boolean;
begin
  Result := False;
  if CheckForMutexes('Global\PaperCraft.AnswerCard.Updating') then begin
    SuppressibleMsgBox('正在更新答题卡生成器，请等待更新结束后再卸载。', mbInformation, MB_OK, IDOK);
    Exit;
  end;
  Result := InitializeSetup();
end;
procedure DeinitializeUninstall();
begin DeinitializeSetup(); end;

#Requires -Version 5.1
<#
  简阅 · 试卷生成器 — Windows x64 打包脚本
  用法：
    powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
    powershell -ExecutionPolicy Bypass -File .\build_windows.ps1 -OneFile
    powershell -ExecutionPolicy Bypass -File .\build_windows.ps1 -SkipTests
  输出：dist\JianYuePaperDesigner\JianYuePaperDesigner.exe（onedir，推荐）
        或 dist\JianYuePaperDesigner.exe（-OneFile）
#>
param(
    [switch]$OneFile,
    [switch]$SkipTests,
    [string]$Python = "py"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
Write-Host "== 简阅试卷生成器 Windows 构建 ==" -ForegroundColor Cyan

# 1. Python 3.11 虚拟环境
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    if ($Python -eq "py") {
        py -3.11 -m venv .venv
    } else {
        & $Python -m venv .venv
    }
}
$py = Join-Path $root ".venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "依赖安装失败" }

# 2. 测试（T01–T15，Linux/Windows 均可运行；T16 需人工在干净环境验证）
if (-not $SkipTests) {
    & $py -m pytest
    if ($LASTEXITCODE -ne 0) { throw "自动化测试失败，终止打包" }
}

# 3. 版本信息
$versionFile = Join-Path $root "build_version_info.txt"
@"
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('080404b0', [
        StringStruct('CompanyName', 'JianYue'),
        StringStruct('FileDescription', '简阅 · 试卷生成器'),
        StringStruct('FileVersion', '1.0.0'),
        StringStruct('InternalName', 'JianYuePaperDesigner'),
        StringStruct('OriginalFilename', 'JianYuePaperDesigner.exe'),
        StringStruct('ProductName', '简阅 · 试卷生成器'),
        StringStruct('ProductVersion', '1.0.0')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"@ | Set-Content -Encoding UTF8 $versionFile

# 4. PyInstaller
$mode = if ($OneFile) { "--onefile" } else { "--onedir" }
$pyinstallerArgs = @(
    "--noconfirm", "--clean", "--windowed", $mode,
    "--name", "JianYuePaperDesigner",
    "--icon", "app/resources/app_icon.ico",
    "--version-file", $versionFile,
    "--collect-all", "pymupdf",
    "--add-data", "app/resources;app/resources",
    "--add-data", "examples;examples",
    "--add-data", "docs;docs",
    "run.py"
)
& $py -m PyInstaller @pyinstallerArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }

# 5. 附带说明与许可证
if (-not $OneFile) {
    $out = Join-Path $root "dist\JianYuePaperDesigner"
    Copy-Item README.md $out -Force
    Copy-Item (Join-Path $root "app\resources\fonts\LICENSE-DroidSansFallback.txt") $out -Force
    Copy-Item (Join-Path $root "docs") (Join-Path $out "docs") -Recurse -Force
}
Remove-Item $versionFile -ErrorAction SilentlyContinue
Write-Host "构建完成：dist\JianYuePaperDesigner\" -ForegroundColor Green
Write-Host "请在一台未安装 Python 的 Windows 10/11 x64 上验证：启动、离线、中文路径导出（T16）。"

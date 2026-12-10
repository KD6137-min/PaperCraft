#Requires -Version 5.1
<# Build the shared-editor offline Windows application, not the legacy Widgets UI. #>
param(
    [string]$Python = '',
    [switch]$SkipTests,
    [switch]$SkipSmokeTest
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location -LiteralPath $root
if (-not $Python) {
    $candidate = Join-Path $root '.venv-win\Scripts\python.exe'
    if (Test-Path -LiteralPath $candidate) { $Python = $candidate } else { $Python = 'python' }
}
$env:PYTHONUTF8 = '1'
Write-Host '构建答题卡生成器离线版' -ForegroundColor Cyan
& $Python -c 'import PyInstaller, PySide6.QtWebEngineWidgets, fitz'
if ($LASTEXITCODE -ne 0) { throw '缺少打包依赖，请先使用所选 Python 安装 requirements-dev.txt' }
if (-not $SkipTests) {
    & $Python -m pytest
    if ($LASTEXITCODE -ne 0) { throw '回归测试失败，停止构建' }
}
& $Python -m tools.version_metadata
if ($LASTEXITCODE -ne 0) { throw '版本信息生成失败' }
$argsBuild = @(
    '--noconfirm', '--clean', '--windowed', '--onedir',
    '--name', '答题卡生成器',
    '--version-file', (Join-Path $root 'build/windows-version.txt'),
    '--workpath', 'build\desktop-pyinstaller', '--specpath', 'build',
    '--icon', (Join-Path $root 'app\resources\app_icon.ico'),
    '--collect-all', 'pymupdf',
    '--copy-metadata', 'PySide6', '--copy-metadata', 'PyMuPDF',
    '--add-data', ((Join-Path $root 'app/resources') + ';app/resources'),
    '--add-data', ((Join-Path $root 'web/static') + ';web/static'),
    '--add-data', ((Join-Path $root 'reference_workbench/desktop') + ';reference_workbench/desktop'),
    'run_desktop.py'
)
& $Python -m PyInstaller @argsBuild
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller 构建失败' }
& $Python -m PyInstaller --noconfirm --clean --onefile --windowed --name update-helper --workpath build/updater-pyinstaller --specpath build --distpath build/updater-bin run_updater.py
if ($LASTEXITCODE -ne 0) { throw '更新助手构建失败' }
Copy-Item -LiteralPath (Join-Path $root 'build/updater-bin/update-helper.exe') -Destination (Join-Path $root 'dist/答题卡生成器/update-helper.exe') -Force
& $Python -m tools.package_desktop
if ($LASTEXITCODE -ne 0) { throw '打包附属文件失败' }
if (-not $SkipSmokeTest) {
    $previousQt = $env:QT_QPA_PLATFORM
    $previousPath = $env:PATH
    $previousPythonPath = $env:PYTHONPATH
    $previousPythonHome = $env:PYTHONHOME
    try {
        $env:QT_QPA_PLATFORM = 'offscreen'
        # Verify the exe does not borrow the development Python runtime from PATH.
        $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
        $env:PYTHONPATH = $null
        $env:PYTHONHOME = $null
        $exe = Join-Path $root 'dist\答题卡生成器\答题卡生成器.exe'
        $resultDir = Join-Path $root ('build\desktop-frozen-smoke-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
        $report = Join-Path $resultDir 'results.json'
        if (Test-Path -LiteralPath $report) { Remove-Item -LiteralPath $report }
        $proc = Start-Process -FilePath $exe -ArgumentList @('--smoke-test', ('"{0}"' -f $resultDir)) -PassThru -WindowStyle Hidden
        if (-not $proc.WaitForExit(180000)) {
            Stop-Process -Id $proc.Id -ErrorAction SilentlyContinue
            throw '打包后验收超时，请检查本地应用日志与残留进程'
        }
        $report = Join-Path $resultDir 'results.json'
        if ($proc.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $report)) {
            Write-Host "打包版退出码：$($proc.ExitCode)；验收目录：$resultDir"
            if (Test-Path -LiteralPath $report) { Get-Content -LiteralPath $report -Raw -Encoding UTF8 | Write-Host }
            $appLog = Join-Path $resultDir 'isolated-storage/软件数据/日志/desktop.log'
            if (Test-Path -LiteralPath $appLog) { Get-Content -LiteralPath $appLog -Tail 80 -Encoding UTF8 | Write-Host }
            throw '打包后应用验收失败'
        }
        $result = Get-Content -LiteralPath $report -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not $result.ok) { throw "打包后验收失败：$($result.error)" }
    } finally {
        $env:QT_QPA_PLATFORM = $previousQt
        $env:PATH = $previousPath
        $env:PYTHONPATH = $previousPythonPath
        $env:PYTHONHOME = $previousPythonHome
    }
}
Write-Host '构建完成：dist\答题卡生成器\答题卡生成器.exe' -ForegroundColor Green
Write-Host '请复制整个文件夹；干净 Windows 电脑的人工验收仍需另行完成。'

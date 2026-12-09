#Requires -Version 5.1
param([string]$Python='', [string]$Compiler='', [switch]$Unsigned)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not $Python) { $Python=Join-Path $PSScriptRoot '.venv-win/Scripts/python.exe' }
$env:PYTHONUTF8='1'
if (-not $Compiler) {
    $candidates=@((Join-Path $PSScriptRoot 'build/installer-tools/InnoSetup/ISCC.exe'), "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe")
    $Compiler=$candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (-not $Compiler) { throw '未找到 Inno Setup 6 编译器；请使用 -Compiler 指定已核验的工具' }
$version=& $Python -c 'from app import APP_VERSION;print(APP_VERSION)'
if ($LASTEXITCODE -ne 0) { throw '读取版本失败' }
$source=Join-Path $PSScriptRoot 'dist/答题卡生成器'
$metadata=Get-Content -LiteralPath (Join-Path $source '版本信息.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($metadata.version -ne $version -or -not (Test-Path -LiteralPath (Join-Path $source 'update-helper.exe'))) { throw '请先重新构建对应版本的客户端及更新助手' }
$output=Join-Path $PSScriptRoot ('dist/releases/'+$version)
& $Compiler ('/DAppVersion='+$version) ('/DSourceDir='+$source) ('/DOutputDir='+$output) (Join-Path $PSScriptRoot 'deploy/windows/answer-card.iss')
if ($LASTEXITCODE -ne 0) { throw '安装包编译失败' }
if (-not $Unsigned) {
    & $Python -m tools.release_signing sign (Join-Path $output ('answer-card-'+$version+'-windows-x64.exe')) --version $version --output (Join-Path $output 'stable.json')
    if ($LASTEXITCODE -ne 0) { throw '签名失败，不可发布自动更新' }
}
Write-Output ('安装包已生成：'+$output)

& $Python -m tools.manage_installers (Join-Path $output ('answer-card-'+$version+'-windows-x64.exe'))
if ($LASTEXITCODE -ne 0) { throw 'Installer archive failed' }

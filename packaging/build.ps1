param([string]$Version='2.2.4', [string]$Compiler='')
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
if($Version -notmatch '^\d+\.\d+\.\d+$'){throw '版本格式必须是 x.y.z'}
if(-not $Compiler){$Compiler=(Get-ChildItem -LiteralPath (Join-Path $projectRoot 'tools') -Filter makensis.exe -Recurse | Select-Object -First 1).FullName}
if(-not $Compiler){throw '请提供 NSIS 免安装编译器路径：-Compiler C:\NSIS\makensis.exe'}
$versionSource=Get-Content -LiteralPath 'app_paths.py' -Raw
$versionSource=[regex]::Replace($versionSource,"VERSION = '[^']+'","VERSION = '$Version'")
Set-Content -LiteralPath 'app_paths.py' -Value $versionSource -Encoding utf8
python -m unittest discover -s tests
if($LASTEXITCODE -ne 0){throw '测试失败'}
python -m PyInstaller --noconfirm --windowed --onedir --uac-admin --icon assets/app.ico --add-data 'assets;assets' --collect-data customtkinter --distpath release-install --workpath build-install --name 日常管家 app.py
if($LASTEXITCODE -ne 0){throw '应用打包失败'}
New-Item -ItemType Directory -Force installers | Out-Null
Copy-Item -LiteralPath 'README.md' -Destination 'release-install\日常管家\使用说明.md'
Copy-Item -LiteralPath 'LICENSE' -Destination 'release-install\日常管家\LICENSE'
Copy-Item -LiteralPath 'THIRD_PARTY_NOTICES.md' -Destination 'release-install\日常管家\THIRD_PARTY_NOTICES.md'
python packaging/collect_licenses.py
& $Compiler "/DVERSION=$Version" 'packaging\installer.nsi'
if($LASTEXITCODE -ne 0){throw '安装包编译失败'}
Get-FileHash -LiteralPath "installers\DailyManager-Setup-$Version.exe" -Algorithm SHA256 | Format-List

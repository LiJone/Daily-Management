param([Parameter(Mandatory=$true)][string]$OldDirectory)
$ErrorActionPreference='Stop'
$oldPath=(Resolve-Path -LiteralPath $OldDirectory).Path
$dataPath=Join-Path $env:LOCALAPPDATA 'DailyGameManager'
if(-not(Test-Path -LiteralPath (Join-Path $oldPath 'settings.json'))){throw '所选目录不是包含 settings.json 的旧版程序目录'}
if(Test-Path -LiteralPath (Join-Path $dataPath 'settings.json')){throw '目标已经存在设置，为避免覆盖请先备份并手动合并'}
New-Item -ItemType Directory -Force -Path $dataPath | Out-Null
Copy-Item -LiteralPath (Join-Path $oldPath 'settings.json') -Destination $dataPath
foreach($entry in @('runs','config-backups')){
 $fromPath=Join-Path $oldPath $entry
 if(Test-Path -LiteralPath $fromPath){Copy-Item -LiteralPath $fromPath -Destination $dataPath -Recurse}
}
Write-Output "已复制数据到 $dataPath，旧文件保留。"

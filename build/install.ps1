[CmdletBinding()]
param([string]$DataDirectory)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$destination = Join-Path $env:LOCALAPPDATA 'Programs\DraftBox'
$bridgeScript = Join-Path $destination 'open-folder.ps1'
$protocolKey = 'HKCU:\Software\Classes\draftbox-folder'
$powershellExe = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
$legacyCommand = '"' + $powershellExe + '" -NoProfile -NonInteractive -WindowStyle Hidden -File "' + $bridgeScript + '" -Uri "%1"'
$pythonw = (& python -c "import pathlib,sys;print(pathlib.Path(sys.executable).with_name('pythonw.exe'))").Trim()
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) { throw '未找到本机已安装的 pythonw 运行环境。' }
$protocolCommand = '"' + $pythonw + '" "' + (Join-Path $destination 'folder_bridge.pyw') + '" "%1"'
if (Test-Path -LiteralPath $protocolKey) {
    if (-not (Test-Path -LiteralPath ($protocolKey + '\shell\open\command'))) { throw '该协议名已被占用，停止安装。' }
    $oldCommand = (Get-Item -LiteralPath ($protocolKey + '\shell\open\command')).GetValue('')
    if ($oldCommand -ne $protocolCommand -and $oldCommand -ne $legacyCommand) { throw '该协议已被其他程序占用，停止安装。' }
}
New-Item -ItemType Directory -Path $destination -Force | Out-Null
# Keep both the URL and the browser user-data directory unchanged, preserving IndexedDB.
$htmlTarget = Join-Path $destination '草稿箱.html'
if (Test-Path -LiteralPath $htmlTarget) { (Get-Item -LiteralPath $htmlTarget).IsReadOnly = $false }
Copy-Item -LiteralPath (Join-Path $projectRoot 'src\index.html') -Destination $htmlTarget
Copy-Item -LiteralPath (Join-Path $projectRoot 'src\app.ico') -Destination (Join-Path $destination 'app.ico')
# Windows PowerShell 5.1 needs a BOM to read Chinese strings correctly.
[IO.File]::WriteAllText($bridgeScript,[IO.File]::ReadAllText((Join-Path $projectRoot 'src\open-folder.ps1')),[Text.UTF8Encoding]::new($true))
[IO.File]::WriteAllText((Join-Path $destination 'folder-roots.ps1'),[IO.File]::ReadAllText((Join-Path $projectRoot 'src\folder-roots.ps1')),[Text.UTF8Encoding]::new($true))
Copy-Item -LiteralPath (Join-Path $projectRoot 'src\folder_bridge.pyw') -Destination (Join-Path $destination 'folder_bridge.pyw')
if ($DataDirectory) {
    . (Join-Path $destination 'folder-roots.ps1')
    $dataRoot = Join-Path $DataDirectory '草稿箱文件'
    $manifest = [IO.File]::ReadAllText((Join-Path $dataRoot '草稿箱目录.json')) | ConvertFrom-Json
    Save-DraftBoxRoot -CachePath (Join-Path $env:LOCALAPPDATA 'DraftBoxDesktop\folder-roots.json') -RootId $manifest.rootId -Root $dataRoot
}
New-Item -Path ($protocolKey + '\shell\open\command') -Force | Out-Null
Set-Item -LiteralPath $protocolKey -Value 'URL:草稿箱文件夹'
New-ItemProperty -LiteralPath $protocolKey -Name 'URL Protocol' -Value '' -PropertyType String -Force | Out-Null
New-Item -Path ($protocolKey + '\DefaultIcon') -Force | Out-Null
Set-Item -LiteralPath ($protocolKey + '\DefaultIcon') -Value ('"' + (Join-Path $destination 'app.ico') + '",0')
Set-Item -LiteralPath ($protocolKey + '\shell\open\command') -Value $protocolCommand
Write-Output "已更新：$destination"

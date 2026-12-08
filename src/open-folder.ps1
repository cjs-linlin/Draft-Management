[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Uri,
    [switch]$ValidateOnly
)
$ErrorActionPreference = 'Stop'

function Resolve-DraftBoxFolder {
    param([string]$Request)
    if ($Request.Length -gt 16000) { throw '文件夹请求过长。' }
    $pattern = '\Adraftbox-folder://open/\?path=([^&]+)&root=([^&]+)&id=([A-Za-z0-9-]{8,80})\z'
    $requestMatch = [regex]::Match($Request,$pattern,[Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if (-not $requestMatch.Success) { throw '无效的文件夹请求。' }
    $path = [Uri]::UnescapeDataString($requestMatch.Groups[1].Value)
    $root = [Uri]::UnescapeDataString($requestMatch.Groups[2].Value)
    $rootId = $requestMatch.Groups[3].Value
    foreach ($value in @($path,$root)) {
        if ($value -notmatch '^[A-Za-z]:\\' -or $value.Substring(2) -match '[<>:"|?*\x00-\x1f]' -or $value.Contains('/') -or @($value.Split('\') | Where-Object { $_ -eq '.' -or $_ -eq '..' }).Count -gt 0) {
            throw '仅支持完整的本机文件夹路径。'
        }
        if ([IO.Path]::GetFullPath($value).TrimEnd('\') -ine $value.TrimEnd('\')) { throw '文件夹路径不规范。' }
    }
    $root = $root.TrimEnd('\')
    $path = $path.TrimEnd('\')
    if ([IO.Path]::GetFileName($root) -cne '草稿箱文件') { throw '不是草稿箱管理目录。' }
    if (-not $path.StartsWith($root + '\',[StringComparison]::OrdinalIgnoreCase)) { throw '目标不在草稿箱目录中。' }
    $relativePath = $path.Substring($root.Length + 1)
    if ($relativePath -notmatch '^\d{2,}-[^\\]+\\第[1-9][0-9]*页$') { throw '目标不是草稿箱页面文件夹。' }
    $manifestPath = Join-Path $root '草稿箱目录.json'
    $manifestItem = Get-Item -LiteralPath $manifestPath
    if ($manifestItem.Length -gt 2097152) { throw '目录清单过大。' }
    $manifest = [IO.File]::ReadAllText($manifestPath) | ConvertFrom-Json
    if ($manifest.format -cne 'draftbox-files-v1' -or $manifest.rootId -cne $rootId) { throw '草稿箱目录校验失败。' }
    if (-not (Test-Path -LiteralPath $path -PathType Container)) { throw '页面文件夹不存在。' }
    return $path
}

try {
    $action = 'open'
    if ($Uri -match '^draftbox-folder://(?:open|index)/\?id=') {
        . (Join-Path $PSScriptRoot 'folder-roots.ps1')
        $cachePath = Join-Path $env:LOCALAPPDATA 'DraftBoxDesktop\folder-roots.json'
        $request = Resolve-DraftBoxIndexedRequest -Request $Uri -CachePath $cachePath
        $folderPath = $request.Path
        $action = $request.Action
    } else { $folderPath = Resolve-DraftBoxFolder -Request $Uri }
    if ($ValidateOnly) { Write-Output $folderPath; return }
    if ($action -eq 'index') {
        Add-Type -AssemblyName System.Windows.Forms
        [Windows.Forms.Clipboard]::SetText($folderPath)
        return
    }
    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = Join-Path $env:WINDIR 'explorer.exe'
    $startInfo.Arguments = '"' + $folderPath + '"'
    $startInfo.UseShellExecute = $false
    [Diagnostics.Process]::Start($startInfo) | Out-Null
} catch {
    if ($ValidateOnly) { throw }
    $logFolder = Join-Path $env:LOCALAPPDATA 'DraftBoxDesktop'
    [IO.Directory]::CreateDirectory($logFolder) | Out-Null
    [IO.File]::AppendAllText((Join-Path $logFolder 'open-folder-error.log'),(Get-Date -Format s) + ' ' + $_.Exception.Message + [Environment]::NewLine,[Text.UTF8Encoding]::new($false))
    exit 1
}

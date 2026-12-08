function Test-DraftBoxLocalPath {
    param([string]$Path)
    if ($Path -notmatch '^[A-Za-z]:\\' -or $Path.Substring(2) -match '[<>:"|?*\x00-\x1f]' -or $Path.Contains('/')) { return $false }
    if (@($Path.Split('\') | Where-Object { $_ -eq '.' -or $_ -eq '..' }).Count -gt 0) { return $false }
    return [IO.Path]::GetFullPath($Path).TrimEnd('\') -ieq $Path.TrimEnd('\')
}

function Test-DraftBoxManagedRoot {
    param([string]$Root,[string]$RootId,[string]$Token)
    try {
        if (-not (Test-DraftBoxLocalPath $Root) -or [IO.Path]::GetFileName($Root.TrimEnd('\')) -cne '草稿箱文件') { return $false }
        $file = Join-Path $Root '草稿箱目录.json'
        $item = Get-Item -LiteralPath $file -ErrorAction Stop
        if ($item.Length -gt 2097152) { return $false }
        $manifest = [IO.File]::ReadAllText($file) | ConvertFrom-Json
        if ($manifest.format -cne 'draftbox-files-v1' -or $manifest.rootId -cne $RootId) { return $false }
        if ($Token) {
            $requestFile = Join-Path $Root '草稿箱打开请求.json'
            if ((Get-Item -LiteralPath $requestFile -ErrorAction Stop).Length -gt 16384) { return $false }
            $request = [IO.File]::ReadAllText($requestFile) | ConvertFrom-Json
            if ($request.format -cne 'draftbox-open-request-v1' -or $request.rootId -cne $RootId -or $request.token -cne $Token) { return $false }
        }
        return $true
    } catch { return $false }
}

function Read-DraftBoxRoots {
    param([string]$CachePath)
    $roots = @{}
    if (Test-Path -LiteralPath $CachePath -PathType Leaf) {
        try {
            if ((Get-Item -LiteralPath $CachePath).Length -gt 1048576) { return $roots }
            $cache = [IO.File]::ReadAllText($CachePath) | ConvertFrom-Json
            if ($cache.format -ceq 'draftbox-local-folders-v1') {
                foreach ($entry in $cache.roots.PSObject.Properties) {
                    if ($entry.Name -match '^[A-Za-z0-9-]{8,80}$' -and $entry.Value -is [string]) { $roots[$entry.Name] = $entry.Value }
                }
            }
        } catch { }
    }
    return $roots
}

function Save-DraftBoxRoot {
    param([string]$CachePath,[string]$RootId,[string]$Root)
    if ($RootId -notmatch '^[A-Za-z0-9-]{8,80}$' -or -not (Test-DraftBoxManagedRoot $Root $RootId)) { throw '保存目录标识校验失败。' }
    $roots = Read-DraftBoxRoots $CachePath
    $roots[$RootId] = $Root.TrimEnd('\')
    [IO.Directory]::CreateDirectory((Split-Path -Parent $CachePath)) | Out-Null
    $json = @{format='draftbox-local-folders-v1';roots=$roots} | ConvertTo-Json -Depth 4
    [IO.File]::WriteAllText($CachePath,$json,[Text.UTF8Encoding]::new($false))
}

function Find-DraftBoxRoot {
    param([string]$RootId,[string]$FolderName,[string]$CachePath,[string[]]$SearchRoots,[string]$Token)
    if ($RootId -notmatch '^[A-Za-z0-9-]{8,80}$' -or [string]::IsNullOrWhiteSpace($FolderName) -or $FolderName -match '[<>:"|?*\\/\x00-\x1f]' -or $FolderName -eq '.' -or $FolderName -eq '..') { throw '无效的保存目录标识。' }
    $roots = Read-DraftBoxRoots $CachePath
    if ($roots.ContainsKey($RootId) -and [IO.Path]::GetFileName((Split-Path -Parent $roots[$RootId])) -ceq $FolderName -and (Test-DraftBoxManagedRoot $roots[$RootId] $RootId $Token)) { return $roots[$RootId] }
    # Cache misses are discovered by directory name plus the random on-disk identity.
    # Only names/identity manifests are examined; draft contents are never scanned.
    $startingPoints = @()
    foreach ($known in $roots.Values) { $startingPoints += Split-Path -Parent (Split-Path -Parent $known) }
    if ($null -ne $SearchRoots) { $startingPoints += $SearchRoots }
    else {
        $startingPoints += [Environment]::GetFolderPath('MyDocuments'),[Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('UserProfile')
        $startingPoints += [IO.DriveInfo]::GetDrives() | Where-Object { $_.IsReady -and $_.DriveType -eq 'Fixed' } | ForEach-Object { $_.RootDirectory.FullName }
    }
    $queue = New-Object 'Collections.Generic.Queue[string]'
    $seen = New-Object 'Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    foreach ($start in $startingPoints) { if ($start -and $seen.Add($start)) { $queue.Enqueue($start) } }
    $deadline = [DateTime]::UtcNow.AddSeconds(25)
    $skip = @('Windows','Program Files','Program Files (x86)','$Recycle.Bin','System Volume Information','node_modules','.git','.pnpm-store','Cache','Code Cache','GPUCache')
    while ($queue.Count -gt 0 -and [DateTime]::UtcNow -lt $deadline -and $seen.Count -lt 100000) {
        $current = $queue.Dequeue()
        if ([IO.Path]::GetFileName($current.TrimEnd('\')) -ceq $FolderName) {
            $candidate = Join-Path $current '草稿箱文件'
            if (Test-DraftBoxManagedRoot $candidate $RootId $Token) { Save-DraftBoxRoot $CachePath $RootId $candidate; return $candidate }
        }
        try {
            foreach ($child in [IO.Directory]::EnumerateDirectories($current)) {
                if ([DateTime]::UtcNow -ge $deadline -or $seen.Count -ge 100000) { break }
                $name = [IO.Path]::GetFileName($child)
                if ($skip -contains $name -or ([IO.File]::GetAttributes($child) -band [IO.FileAttributes]::ReparsePoint)) { continue }
                if ($seen.Add($child)) { $queue.Enqueue($child) }
            }
        } catch { }
    }
    throw '暂未找到已绑定的本地目录，请确认保存目录仍然存在。'
}

function Resolve-DraftBoxIndexedRequest {
    param([string]$Request,[string]$CachePath,[string[]]$SearchRoots)
    if ($Request.Length -gt 16000) { throw '文件夹请求过长。' }
    $match = [regex]::Match($Request,'\Adraftbox-folder://(open|index)/\?id=([A-Za-z0-9-]{8,80})&name=([^&]+)&page=([^&]+)&token=([A-Za-z0-9-]{8,80})\z',[Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if (-not $match.Success) { throw '无效的文件夹请求。' }
    $relative = [Uri]::UnescapeDataString($match.Groups[4].Value)
    if ($relative -notmatch '^\d{2,}-[^/\\:\x00-\x1f]+/第[1-9][0-9]*页$' -or $relative -match '[<>"|?*]') { throw '目标不是草稿箱页面文件夹。' }
    $name = [Uri]::UnescapeDataString($match.Groups[3].Value)
    $root = Find-DraftBoxRoot -RootId $match.Groups[2].Value -FolderName $name -CachePath $CachePath -SearchRoots $SearchRoots -Token $match.Groups[5].Value
    $target = Join-Path $root ($relative.Replace('/','\'))
    if (-not (Test-DraftBoxLocalPath $target) -or -not $target.StartsWith($root.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $target -PathType Container)) { throw '页面文件夹不存在。' }
    if ($match.Groups[1].Value -ieq 'index') {
        $target = Join-Path $root '目录说明.json'
        if (-not (Test-Path -LiteralPath $target -PathType Leaf)) { throw '说明文档不存在。' }
    }
    return @{Action=$match.Groups[1].Value.ToLowerInvariant();Path=$target}
}

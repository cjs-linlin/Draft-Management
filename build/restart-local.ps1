[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$profile = Join-Path $env:LOCALAPPDATA 'DraftBoxDesktop\ChromeProfile'
$shortcut = Join-Path $env:APPDATA 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\草稿箱.lnk'
$targets = @(Get-CimInstance Win32_Process -Filter "name='chrome.exe'" | Where-Object { $_.CommandLine -and $_.CommandLine -notmatch '--type=' -and $_.CommandLine.Contains('--user-data-dir="' + $profile + '"') })
if ($targets.Count -gt 1) { throw '发现多个应用主进程，未执行关闭。' }
$oldId = $null
if ($targets.Count -eq 1) {
    $process = Get-Process -Id $targets[0].ProcessId
    $oldId = $process.Id
    if ($process.MainWindowTitle -cne '草稿箱') { throw '应用主窗口状态不明确，未执行关闭。' }
    if (-not $process.CloseMainWindow()) { throw '应用未接受正常关闭请求，未强制结束。' }
    if (-not $process.WaitForExit(8000)) {
        $process.Refresh()
        if ($process.MainWindowHandle -ne [IntPtr]::Zero) { throw '原窗口尚未关闭，未强制结束。' }
    }
}
Start-Process -FilePath $shortcut
$started = $null
for ($i=0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 200
    $running = @(Get-CimInstance Win32_Process -Filter "name='chrome.exe'" | Where-Object { $_.CommandLine -and $_.CommandLine -notmatch '--type=' -and $_.CommandLine.Contains('--user-data-dir="' + $profile + '"') })
    if ($running.Count -eq 1) {
        $candidate = Get-Process -Id $running[0].ProcessId
        if ($candidate.MainWindowHandle -ne [IntPtr]::Zero -and $candidate.MainWindowTitle -ceq '草稿箱') { $started=$candidate; break }
    }
}
if (-not $started) { throw '启动请求已发送，尚未确认应用窗口。' }
[pscustomobject]@{OldProcessId=$oldId;NewProcessId=$started.Id;Title=$started.MainWindowTitle;Method='Graceful app-only restart; no desktop automation'} | ConvertTo-Json

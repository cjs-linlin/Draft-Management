$ErrorActionPreference = 'Stop'
throw '该 WebView2 EXE 试验入口已停用。正式应用请使用 build/install.ps1 更新，不重新生成被本机安全软件拦截的 EXE。'
$projectRoot = Split-Path -Parent $PSScriptRoot
$sdkVersion = '1.0.4370.26'
$sdk = Join-Path $projectRoot "vendor\WebView2-$sdkVersion"
$destination = Join-Path $projectRoot 'output\app'
New-Item -ItemType Directory -Path $destination,(Join-Path $destination 'web') -Force | Out-Null
$html = [IO.File]::ReadAllText((Join-Path $projectRoot 'src\index.html'))
$lifecycle = [IO.File]::ReadAllText((Join-Path $projectRoot 'src\desktop-lifecycle.js'))
$marker = '// 初始化期间先显示框架，避免在数据库载入前编辑草稿。'
if (-not $html.Contains($marker)) { throw '原 HTML 初始化入口发生变化，请先检查兼容性。' }
[IO.File]::WriteAllText((Join-Path $destination 'web\index.html'),$html.Replace($marker,$lifecycle + "`n" + $marker),[Text.UTF8Encoding]::new($false))
Copy-Item -LiteralPath (Join-Path $sdk 'lib\net462\Microsoft.Web.WebView2.Core.dll'),(Join-Path $sdk 'lib\net462\Microsoft.Web.WebView2.WinForms.dll'),(Join-Path $sdk 'runtimes\win-x64\native\WebView2Loader.dll') -Destination $destination

# Reuse the original HTML's PNG icon. The multi-size ICO is lossless PNG-in-ICO.
Add-Type -AssemblyName System.Drawing
$iconMatch = [regex]::Match($html, '<link[^>]+rel="icon"[^>]+href="data:image/png;base64,([^"]+)"')
if (-not $iconMatch.Success) { throw '未找到原 HTML 图标。' }
$png = [Convert]::FromBase64String($iconMatch.Groups[1].Value)
$inputStream = [IO.MemoryStream]::new($png, $false)
$sourceImage = [Drawing.Image]::FromStream($inputStream)
$iconStream = [IO.MemoryStream]::new()
$writer = [IO.BinaryWriter]::new($iconStream)
$sizes = @(16,24,32,48,64,128,256)
$images = @()
foreach ($size in $sizes) {
    $bitmap = [Drawing.Bitmap]::new($size,$size)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    $graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $graphics.DrawImage($sourceImage,0,0,$size,$size)
    $buffer = [IO.MemoryStream]::new()
    $bitmap.Save($buffer,[Drawing.Imaging.ImageFormat]::Png)
    $images += ,$buffer.ToArray()
    $buffer.Dispose(); $graphics.Dispose(); $bitmap.Dispose()
}
$writer.Write([uint16]0); $writer.Write([uint16]1); $writer.Write([uint16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
    $dimension = if ($sizes[$i] -eq 256) { 0 } else { $sizes[$i] }
    $writer.Write([byte]$dimension); $writer.Write([byte]$dimension)
    $writer.Write([byte]0); $writer.Write([byte]0)
    $writer.Write([uint16]1); $writer.Write([uint16]32)
    $writer.Write([uint32]$images[$i].Length); $writer.Write([uint32]$offset)
    $offset += $images[$i].Length
}
foreach ($bytes in $images) { $writer.Write([byte[]]$bytes) }
$writer.Flush()
$iconPath = Join-Path $destination 'app.ico'
[IO.File]::WriteAllBytes($iconPath,$iconStream.ToArray())
$writer.Dispose(); $iconStream.Dispose(); $sourceImage.Dispose(); $inputStream.Dispose()

$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$compilerArgs = @('/nologo','/target:winexe','/platform:x64','/optimize+',('/win32icon:' + $iconPath),('/win32manifest:' + (Join-Path $projectRoot 'src\app.manifest')),('/out:' + (Join-Path $destination '草稿箱.exe')),('/reference:' + (Join-Path $destination 'Microsoft.Web.WebView2.Core.dll')),('/reference:' + (Join-Path $destination 'Microsoft.Web.WebView2.WinForms.dll')),'/reference:System.Windows.Forms.dll','/reference:System.Drawing.dll',(Join-Path $projectRoot 'src\DraftBox.cs'))
& $compiler @compilerArgs
if ($LASTEXITCODE -ne 0) { throw '编译失败。' }
$appConfig = @'
<?xml version="1.0" encoding="utf-8"?>
<configuration><startup><supportedRuntime version="v4.0" sku=".NETFramework,Version=v4.8" /></startup></configuration>
'@
[IO.File]::WriteAllText((Join-Path $destination '草稿箱.exe.config'),$appConfig,[Text.UTF8Encoding]::new($false))
Copy-Item -LiteralPath (Join-Path $sdk 'LICENSE.txt') -Destination (Join-Path $destination 'WebView2-LICENSE.txt')
Write-Output "已构建：$destination"

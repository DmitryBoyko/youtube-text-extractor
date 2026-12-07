# Build a portable onedir ZIP (Python + yt-dlp + Deno + FFmpeg + app).
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
$Dist = Join-Path $Root "dist"
$Name = "YoutubeTextExtractor"
Set-Location $Root
& $Py -m PyInstaller --noconfirm --clean (Join-Path $Root "$Name.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }

$out = Join-Path $Dist $Name
Copy-Item (Join-Path $Root "tools\yt-dlp.exe") $out -Force
Copy-Item (Join-Path $Root "tools\deno.exe") $out -Force
$ffmpegBin = (Get-Command ffmpeg.exe).Source
if ((Get-Item $ffmpegBin).Target) { $ffmpegBin = (Get-Item $ffmpegBin).Target }
$ffDir = Split-Path $ffmpegBin
Copy-Item (Join-Path $ffDir "ffmpeg.exe") $out -Force
Copy-Item (Join-Path $ffDir "ffprobe.exe") $out -Force
Copy-Item (Join-Path $Root "SPECIFICATION.md") $out -Force
Copy-Item (Join-Path $Root "README.md") $out -Force
$zip = Join-Path $Dist "$Name-windows-x64.zip"
$pending = Join-Path $Dist "$Name-windows-x64.pending.zip"
Compress-Archive -Path $out -DestinationPath $pending -Force
Move-Item -LiteralPath $pending -Destination $zip -Force
Write-Host "ZIP: $zip"

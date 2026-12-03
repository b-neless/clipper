# Downloads the pinned FFmpeg build that ships inside Waver, verifies it, and stages ffmpeg.exe + ffprobe.exe + DLLs.
# Source: BtbN/FFmpeg-Builds (GPL, shared, win64). Monthly builds there are kept for two years, so the pin stays valid.
param(
  [Parameter(Mandatory = $true)][string]$Tag,
  [Parameter(Mandatory = $true)][string]$Zip,
  [Parameter(Mandatory = $true)][string]$Out
)
$ErrorActionPreference = 'Stop'
$base = "https://github.com/BtbN/FFmpeg-Builds/releases/download/$Tag"
$tmp = Join-Path $env:RUNNER_TEMP 'ffmpeg-download'
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
$zipPath = Join-Path $tmp $Zip
Write-Host "Downloading $base/$Zip"
Invoke-WebRequest -Uri "$base/$Zip" -OutFile $zipPath -UseBasicParsing
Invoke-WebRequest -Uri "$base/checksums.sha256" -OutFile (Join-Path $tmp 'checksums.sha256') -UseBasicParsing

$actual = (Get-FileHash $zipPath -Algorithm SHA256).Hash.ToLower()
$published = (Get-Content (Join-Path $tmp 'checksums.sha256') | Where-Object { $_ -match [regex]::Escape($Zip) } | Select-Object -First 1)
if (-not $published) { throw "checksums.sha256 has no entry for $Zip" }
$publishedHash = ($published -split '\s+')[0].ToLower()
if ($actual -ne $publishedHash) { throw "FFmpeg checksum mismatch: got $actual, release says $publishedHash" }

# Second line of defence: the hash recorded in the repo (packaging/ffmpeg.lock.json) once the first build saw it.
$lockFile = Join-Path $PSScriptRoot 'ffmpeg.lock.json'
$lock = Get-Content $lockFile -Raw | ConvertFrom-Json
if ($lock.sha256 -and $lock.zip -eq $Zip -and $lock.sha256 -ne $actual) { throw "FFmpeg hash differs from packaging/ffmpeg.lock.json" }
if (-not $lock.sha256) { Write-Host "::notice title=FFmpeg hash::Record this in packaging/ffmpeg.lock.json: $actual" }
Write-Host "FFmpeg verified: $actual"

Expand-Archive -Path $zipPath -DestinationPath $tmp -Force
$root = Get-ChildItem $tmp -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'bin\ffmpeg.exe') } | Select-Object -First 1
if (-not $root) { throw "ffmpeg.exe not found in the archive" }
New-Item -ItemType Directory -Force -Path (Join-Path $Out 'bin') | Out-Null
Get-ChildItem (Join-Path $root.FullName 'bin') | Where-Object { $_.Name -ne 'ffplay.exe' } | Copy-Item -Destination (Join-Path $Out 'bin')
Copy-Item (Join-Path $root.FullName 'LICENSE.txt') (Join-Path $Out 'LICENSE.txt')
@{ source = "$base/$Zip"; sha256 = $actual; tag = $Tag } | ConvertTo-Json | Out-File -Encoding utf8 (Join-Path $Out 'SOURCE.json')
& (Join-Path $Out 'bin\ffmpeg.exe') -hide_banner -version | Select-Object -First 1

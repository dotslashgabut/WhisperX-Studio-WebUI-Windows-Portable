param([switch]$NoPause)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'Continue'

# Gyan's Windows x64 FFmpeg 7.1.1 FULL-BUILD-SHARED GitHub Release.
# TorchCodec 0.7 (paired with PyTorch 2.8) supports FFmpeg major versions 4-7.
$releasePage = 'https://github.com/GyanD/codexffmpeg/releases/tag/7.1.1'
$downloadUrl = 'https://github.com/GyanD/codexffmpeg/releases/download/7.1.1/ffmpeg-7.1.1-full_build-shared.zip'
$expectedSha256 = '9F28727E8B472A04C1D2E520AAA425DCA82721B995139B35710091130EA6E699'
$fileName = 'ffmpeg-7.1.1-full_build-shared.zip'

$projectRoot = Split-Path -Parent $PSScriptRoot
$downloadRoot = Join-Path $projectRoot 'cache\ffmpeg-download'
$archivePath = Join-Path $downloadRoot $fileName
$extractRoot = Join-Path $downloadRoot 'extracted'
$expectedExtracted = Join-Path $extractRoot 'ffmpeg-7.1.1-full_build-shared'
$configureScript = Join-Path $PSScriptRoot 'Configure_FFmpeg_Shared.ps1'
$destination = Join-Path $projectRoot 'tools\ffmpeg\bin'

function Get-FfmpegMajor([string]$Folder) {
    $exe = Join-Path $Folder 'ffmpeg.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { return $null }
    $firstLine = & $exe -version 2>&1 | Select-Object -First 1
    if ($firstLine -match 'ffmpeg version\s+(\d+)\.') { return [int]$Matches[1] }
    return $null
}

function Test-ConfiguredBuild([string]$Folder) {
    $required = @('avcodec', 'avformat', 'avutil', 'swresample', 'swscale')
    if (-not (Test-Path -LiteralPath (Join-Path $Folder 'ffmpeg.exe') -PathType Leaf)) { return $false }
    $major = Get-FfmpegMajor $Folder
    if (($null -eq $major) -or ($major -lt 4) -or ($major -gt 7)) { return $false }
    foreach ($name in $required) {
        if (-not (Get-ChildItem -LiteralPath $Folder -File -Filter "$name-*.dll" -ErrorAction SilentlyContinue | Select-Object -First 1)) { return $false }
    }
    return $true
}

Write-Host ''
Write-Host 'WhisperX Studio - download compatible FFmpeg shared build' -ForegroundColor Cyan
Write-Host '--------------------------------------------------------'

if (Test-ConfiguredBuild $destination) {
    $major = Get-FfmpegMajor $destination
    Write-Host "A compatible FFmpeg shared build (major $major) is already configured." -ForegroundColor Green
    exit 0
}

Write-Host 'Target: FFmpeg 7.1.1 FULL-BUILD-SHARED (Windows x64)' -ForegroundColor Cyan
Write-Host "GitHub release: $releasePage"
Write-Host 'This is pinned deliberately; do not choose FFmpeg 8/9 for TorchCodec 0.7.'

New-Item -ItemType Directory -Force -Path $downloadRoot | Out-Null
if (Test-Path -LiteralPath $extractRoot) { Remove-Item -LiteralPath $extractRoot -Recurse -Force }
if (Test-Path -LiteralPath $archivePath) { Remove-Item -LiteralPath $archivePath -Force }

try {
    Write-Host ''
    Write-Host 'Downloading archive from GitHub Releases (about 68 MB)...' -ForegroundColor Yellow
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $downloadUrl -OutFile $archivePath -UseBasicParsing -Headers @{ 'User-Agent' = 'WhisperX-Studio-Setup' }

    if (-not (Test-Path -LiteralPath $archivePath -PathType Leaf)) { throw 'GitHub download did not create the expected archive.' }
    $archiveSize = (Get-Item -LiteralPath $archivePath).Length
    if ($archiveSize -lt 10MB) { throw "Downloaded file is unexpectedly small ($archiveSize bytes). GitHub may have returned an error page." }

    Write-Host 'Verifying SHA-256...' -ForegroundColor Yellow
    $actualSha256 = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToUpperInvariant()
    if ($actualSha256 -ne $expectedSha256) {
        throw "SHA-256 mismatch. Expected $expectedSha256 but received $actualSha256. The archive will not be installed."
    }
    Write-Host 'SHA-256 verified.' -ForegroundColor Green

    Write-Host 'Extracting shared FFmpeg package...' -ForegroundColor Yellow
    New-Item -ItemType Directory -Force -Path $extractRoot | Out-Null
    Expand-Archive -LiteralPath $archivePath -DestinationPath $extractRoot -Force
    if (-not (Test-Path -LiteralPath $expectedExtracted -PathType Container)) {
        throw "Expected extracted folder not found: $expectedExtracted"
    }

    Write-Host 'Installing FFmpeg DLLs into the portable project...' -ForegroundColor Yellow
    & $configureScript -SourcePath $expectedExtracted
    if (-not (Test-ConfiguredBuild $destination)) { throw 'Final FFmpeg 4-7 shared-build validation failed.' }

    Remove-Item -LiteralPath $extractRoot -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $archivePath -Force -ErrorAction SilentlyContinue
    Write-Host ''
    Write-Host 'FFmpeg 7.1.1 is installed and verified.' -ForegroundColor Green
    Write-Host "Location: $destination"
}
catch {
    Write-Host ''
    Write-Host "FFmpeg setup failed: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'You can download the asset manually from this GitHub Release:' -ForegroundColor Yellow
    Write-Host $releasePage
    Write-Host "Required asset: $fileName"
    Write-Host 'Select the FULL-BUILD-SHARED ZIP, not essentials, static, or git-master.'
    exit 1
}

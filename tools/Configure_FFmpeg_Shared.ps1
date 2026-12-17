param(
    [Parameter(Mandatory = $false)]
    [string]$SourcePath
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$destination = Join-Path $projectRoot 'tools\ffmpeg\bin'
$marker = Join-Path $destination '.ffmpeg-ready'
$requiredDlls = @('avcodec', 'avformat', 'avutil', 'swresample', 'swscale')

function Get-MissingSharedDlls([string]$Folder) {
    $missing = @()
    if (-not (Test-Path -LiteralPath $Folder -PathType Container)) {
        return $requiredDlls
    }
    foreach ($name in $requiredDlls) {
        $found = Get-ChildItem -LiteralPath $Folder -File -Filter "$name-*.dll" -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $found) { $missing += $name }
    }
    return $missing
}

function Get-FfmpegMajor([string]$Folder) {
    $exe = Join-Path $Folder 'ffmpeg.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { return $null }
    $firstLine = & $exe -version 2>&1 | Select-Object -First 1
    if ($firstLine -match 'ffmpeg version\s+(\d+)\.') { return [int]$Matches[1] }
    return $null
}

function Test-SharedBuild([string]$Folder) {
    if (-not (Test-Path -LiteralPath (Join-Path $Folder 'ffmpeg.exe') -PathType Leaf)) {
        return $false
    }
    $major = Get-FfmpegMajor $Folder
    return (((Get-MissingSharedDlls $Folder).Count -eq 0) -and ($null -ne $major) -and ($major -ge 4) -and ($major -le 7))
}

# TorchCodec 0.7 (paired with PyTorch 2.8) supports FFmpeg major versions 4-7.
if (Test-SharedBuild $destination) {
    Set-Content -LiteralPath $marker -Value 'FFmpeg 4-7 shared DLLs configured' -Encoding ASCII
    $major = Get-FfmpegMajor $destination
    Write-Host "Compatible FFmpeg shared libraries are already configured (major $major): $destination" -ForegroundColor Green
    exit 0
}

if ([string]::IsNullOrWhiteSpace($SourcePath)) {
    Write-Host ''
    Write-Host 'Select the FFmpeg folder you already extracted.' -ForegroundColor Cyan
    Write-Host 'Choose either the full_build_shared folder or its bin folder.'
    Add-Type -AssemblyName System.Windows.Forms
    $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
    $dialog.Description = 'Select your extracted FFmpeg FULL-BUILD-SHARED folder (or its bin folder).'
    $dialog.ShowNewFolderButton = $false
    if ($dialog.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) {
        throw 'No folder selected. Run this script again and select the extracted FFmpeg shared folder.'
    }
    $SourcePath = $dialog.SelectedPath
}

$SourcePath = [Environment]::ExpandEnvironmentVariables($SourcePath.Trim().Trim('"'))
if (-not (Test-Path -LiteralPath $SourcePath -PathType Container)) {
    throw "Folder not found: $SourcePath"
}

Write-Host "Searching for ffmpeg.exe and shared DLLs under: $SourcePath"
$ffmpegExe = Get-ChildItem -LiteralPath $SourcePath -Filter 'ffmpeg.exe' -File -Recurse -ErrorAction SilentlyContinue |
    Where-Object {
        ((Get-MissingSharedDlls $_.DirectoryName).Count -eq 0) -and
        (($major = Get-FfmpegMajor $_.DirectoryName) -ge 4) -and ($major -le 7)
    } |
    Select-Object -First 1

if (-not $ffmpegExe) {
    $anyExe = Get-ChildItem -LiteralPath $SourcePath -Filter 'ffmpeg.exe' -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($anyExe) {
        $missing = Get-MissingSharedDlls $anyExe.DirectoryName
        $major = Get-FfmpegMajor $anyExe.DirectoryName
        if (($null -ne $major) -and ($major -lt 4 -or $major -gt 7)) {
            throw "Found FFmpeg major $major, but this WhisperX setup pins TorchCodec 0.7 / PyTorch 2.8 and requires FFmpeg major 4-7. Download the pinned FFmpeg 7.1.1 build with Download_FFmpeg_Shared.bat."
        }
        throw ("Found ffmpeg.exe, but its folder is missing required shared DLLs: " + ($missing -join ', ') + ". Use a Windows FULL-BUILD-SHARED package; its bin folder must contain avcodec-*.dll, avformat-*.dll, avutil-*.dll, swresample-*.dll and swscale-*.dll.")
    }
    throw 'Could not find a compatible FFmpeg 4-7 full-shared build. For this project, use Download_FFmpeg_Shared.bat to fetch FFmpeg 7.1.1 from GitHub Releases.'
}

$sourceBin = $ffmpegExe.DirectoryName
$sourceFull = [System.IO.Path]::GetFullPath($sourceBin).TrimEnd('\')
$destinationFull = [System.IO.Path]::GetFullPath($destination).TrimEnd('\')
if ([string]::Equals($sourceFull, $destinationFull, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw 'The selected folder is already the project destination, but it does not contain all required shared DLLs. Select the original extracted FULL-BUILD-SHARED folder instead.'
}
$sourceMajor = Get-FfmpegMajor $sourceBin
Write-Host "Found compatible FFmpeg $sourceMajor full-shared build: $sourceBin" -ForegroundColor Green
New-Item -ItemType Directory -Force -Path $destination | Out-Null

# The destination belongs to this portable project. Remove old files first to avoid mixing DLL versions.
Get-ChildItem -LiteralPath $destination -File -Force -ErrorAction SilentlyContinue | Remove-Item -Force
Get-ChildItem -LiteralPath $sourceBin -File -Force | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $destination -Force
}

$missingAfterCopy = Get-MissingSharedDlls $destination
if (-not (Test-Path -LiteralPath (Join-Path $destination 'ffmpeg.exe') -PathType Leaf) -or $missingAfterCopy.Count -gt 0) {
    throw ("Copy/validation failed. Missing after copy: " + ($missingAfterCopy -join ', '))
}

Set-Content -LiteralPath $marker -Value "FFmpeg $sourceMajor shared DLLs configured" -Encoding ASCII
$version = & (Join-Path $destination 'ffmpeg.exe') -version 2>&1 | Select-Object -First 1
Write-Host ''
Write-Host 'FFmpeg shared libraries configured successfully.' -ForegroundColor Green
Write-Host "Version: $version"
Write-Host "DLL folder: $destination"

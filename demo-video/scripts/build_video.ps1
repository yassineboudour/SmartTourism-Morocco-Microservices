param(
    [switch]$SkipAudio,
    [switch]$SkipSubtitles,
    [switch]$BurnSubtitles,
    [string]$WhisperModel = "base"
)

$ErrorActionPreference = "Stop"
$DemoDir = Split-Path -Parent $PSScriptRoot
$OutputDir = Join-Path $DemoDir "output"
$AudioFile = Join-Path $DemoDir "audio\narration_full.mp3"
$SrtFile = Join-Path $DemoDir "audio\subtitles.srt"
$SilentMp4 = Join-Path $OutputDir "smarttourism_v2_silent.mp4"
$FinalMp4 = Join-Path $OutputDir "smarttourism_v2_demo.mp4"

# Ensure Node 22 (fnm) is first in PATH for HyperFrames
$Node22Dir = Join-Path $env:APPDATA "fnm\node-versions\v22.24.0\installation"
if (Test-Path $Node22Dir) {
    $env:PATH = "$Node22Dir;$env:PATH"
}

# Locate ffmpeg (PATH or Playwright fallback)
$FfmpegCmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
if ($FfmpegCmd) {
    $FfmpegBin = $FfmpegCmd.Source
} else {
    $PwFfmpeg = Get-ChildItem "$env:LOCALAPPDATA\ms-playwright\ffmpeg-*\ffmpeg-win64.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if (-not $PwFfmpeg) {
        throw "ffmpeg introuvable. Installez-le avec : winget install Gyan.FFmpeg"
    }
    $FfmpegBin = $PwFfmpeg.FullName
    $env:PATH = "$($PwFfmpeg.DirectoryName);$env:PATH"
}

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

# 1. Voice-over via Edge-TTS
if (-not $SkipAudio) {
    Write-Host "==> [1/4] Génération voix-off (Edge-TTS)..." -ForegroundColor Cyan
    python (Join-Path $PSScriptRoot "generate_audio.py")
    if ($LASTEXITCODE -ne 0) { throw "Échec generate_audio.py" }
}

# 2. Subtitles via faster-whisper
if (-not $SkipSubtitles -and (Test-Path $AudioFile)) {
    Write-Host "==> [2/4] Génération des sous-titres (faster-whisper: $WhisperModel)..." -ForegroundColor Cyan
    python (Join-Path $PSScriptRoot "generate_subtitles.py") --model $WhisperModel
    if ($LASTEXITCODE -ne 0) { throw "Échec generate_subtitles.py" }
}

# 3. Render HTML/GSAP composition with HyperFrames
Write-Host "==> [3/4] Rendu vidéo 1080p via HyperFrames..." -ForegroundColor Cyan
Push-Location $DemoDir
try {
    npx --yes hyperframes render . --fps 24 --quality standard --low-memory-mode -o ./output/smarttourism_v2_silent.mp4
    if ($LASTEXITCODE -ne 0) { throw "Échec hyperframes render" }
} finally {
    Pop-Location
}

# 4. Mux audio (+ optional burned subtitles) with FFmpeg
Write-Host "==> [4/4] Assemblage final FFmpeg..." -ForegroundColor Cyan
if (Test-Path $AudioFile) {
    if ($BurnSubtitles -and (Test-Path $SrtFile)) {
        $EscapedSrt = $SrtFile.Replace("\", "/").Replace(":", "\:")
        $VfArg = "subtitles='$EscapedSrt':force_style='FontName=Segoe UI,FontSize=20,PrimaryColour=&H00F2EFF6&,OutlineColour=&H001B2408&,BorderStyle=1,Outline=2,MarginV=40'"
        & $FfmpegBin -y -i $SilentMp4 -i $AudioFile -vf $VfArg -c:v libx264 -preset medium -crf 18 -c:a aac -b:a 192k -shortest $FinalMp4
    } else {
        & $FfmpegBin -y -i $SilentMp4 -i $AudioFile -c:v copy -c:a aac -b:a 192k -shortest $FinalMp4
    }
    if ($LASTEXITCODE -ne 0) { throw "Échec mux FFmpeg" }
} else {
    Copy-Item -Force $SilentMp4 $FinalMp4
}

Write-Host "SUCCÈS : vidéo générée -> $FinalMp4" -ForegroundColor Green

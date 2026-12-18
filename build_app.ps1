$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "Budowanie aplikacji PoE2 Helper (tryb folderowy --onedir)..." -ForegroundColor Cyan

$Stage = "$Root\build\stage"
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }

python -m PyInstaller `
    --onedir `
    --noconsole `
    --noconfirm `
    --icon "$Root\assets\app_icon.ico" `
    --add-data "$Root\assets;assets" `
    --add-data "$Root\filters;filters" `
    --add-data "$Root\runes;runes" `
    --collect-all rapidocr_onnxruntime `
    --collect-all webview `
    --collect-all pythonnet `
    --collect-all clr_loader `
    --collect-all customtkinter `
    --exclude-module torch `
    --exclude-module torchvision `
    --exclude-module torchaudio `
    --exclude-module scipy `
    --exclude-module matplotlib `
    --exclude-module pandas `
    --exclude-module IPython `
    --exclude-module pytest `
    --paths $Root `
    --name "PoE2_Helper" `
    --distpath $Stage `
    --workpath "$Root\build" `
    "$Root\frenzy_overlay.py"

New-Item -ItemType Directory -Force -Path "$Root\dist" | Out-Null
$ZipPath = "$Root\dist\PoE2_Helper.zip"
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Compress-Archive -Path "$Stage\PoE2_Helper\*" -DestinationPath $ZipPath

# Jeśli dist\PoE2_Helper nie jest zablokowane, aktualizujemy też lokalny folder zachowując dane użytkownika
robocopy "$Stage\PoE2_Helper" "$Root\dist\PoE2_Helper" /E /IS /IT /R:1 /W:1 /XF config.json overlay.log /XD runes trade_session scan_logs | Out-Null
if ($LASTEXITCODE -le 7) { $global:LASTEXITCODE = 0 }

Write-Host "Gotowe!" -ForegroundColor Green
Write-Host "Folder aplikacji: $Root\dist\PoE2_Helper\PoE2_Helper.exe"
Write-Host "Czysta paczka do GitHub Release: $ZipPath"
exit 0

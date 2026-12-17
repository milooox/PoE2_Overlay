$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "Budowanie aplikacji PoE2 Helper (tryb folderowy --onedir)..." -ForegroundColor Cyan

python -m PyInstaller `
    --onedir `
    --noconsole `
    --noconfirm `
    --icon "$Root\assets\app_icon.ico" `
    --add-data "$Root\assets;assets" `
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
    --distpath "$Root\dist" `
    --workpath "$Root\build" `
    "$Root\frenzy_overlay.py"

$ZipPath = "$Root\dist\PoE2_Helper.zip"
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Compress-Archive -Path "$Root\dist\PoE2_Helper\*" -DestinationPath $ZipPath

Write-Host "Gotowe!" -ForegroundColor Green
Write-Host "Folder aplikacji: $Root\dist\PoE2_Helper\PoE2_Helper.exe"
Write-Host "Paczka do GitHub Release: $ZipPath"

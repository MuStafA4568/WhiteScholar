@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Сборка WhiteScholar.exe ===

python -m PyInstaller ^
  --onefile ^
  --windowed ^
  --clean ^
  --noconfirm ^
  --name WhiteScholar ^
  --icon "assets\icon.ico" ^
  --add-data "assets;assets" ^
  --add-data "data\seed_whitelist.json;data" ^
  --collect-data certifi ^
  --hidden-import openpyxl.cell._writer ^
  --exclude-module torch ^
  --exclude-module torchvision ^
  --exclude-module torchaudio ^
  --exclude-module tensorflow ^
  --exclude-module numpy ^
  --exclude-module pandas ^
  --exclude-module scipy ^
  --exclude-module matplotlib ^
  --exclude-module cv2 ^
  --exclude-module PIL ^
  --exclude-module transformers ^
  --exclude-module gradio ^
  --exclude-module fastapi ^
  --exclude-module uvicorn ^
  --exclude-module sympy ^
  --exclude-module numba ^
  --exclude-module llvmlite ^
  --exclude-module skimage ^
  --exclude-module kornia ^
  --exclude-module timm ^
  --exclude-module accelerate ^
  --exclude-module huggingface_hub ^
  --exclude-module tokenizers ^
  --exclude-module safetensors ^
  --exclude-module pytorch_lightning ^
  --exclude-module PyQt6.QtWebEngineCore ^
  --exclude-module PyQt6.QtWebEngineWidgets ^
  --exclude-module PyQt6.QtMultimedia ^
  --exclude-module PyQt6.QtBluetooth ^
  --exclude-module PyQt6.QtQuick ^
  --exclude-module PyQt6.QtQml ^
  --exclude-module PyQt6.Qt3DCore ^
  --exclude-module PyQt6.QtDesigner ^
  --exclude-module PyQt6.QtSql ^
  --exclude-module PyQt6.QtTest ^
  --exclude-module PyQt6.QtNetwork ^
  --exclude-module PyQt6.QtSvg ^
  --exclude-module PyQt6.QtPdf ^
  --exclude-module tkinter ^
  --exclude-module unittest ^
  --exclude-module pytest ^
  run.py

if errorlevel 1 (
  echo [ОШИБКА] Сборка не удалась.
  pause
  exit /b 1
)

echo === Упаковка ZIP для распространения ===
powershell -NoProfile -Command ^
  "$pkg = Join-Path '%~dp0dist' 'pkg_tmp';" ^
  "Remove-Item $pkg -Recurse -Force -ErrorAction SilentlyContinue;" ^
  "New-Item -ItemType Directory -Path $pkg | Out-Null;" ^
  "Copy-Item '%~dp0dist\WhiteScholar.exe' $pkg;" ^
  "Copy-Item '%~dp0release_README.txt' (Join-Path $pkg 'ИНСТРУКЦИЯ.txt');" ^
  "$zip = Join-Path '%~dp0dist' 'WhiteScholar-v1.0.0-Windows.zip';" ^
  "Remove-Item $zip -Force -ErrorAction SilentlyContinue;" ^
  "Compress-Archive -Path (Join-Path $pkg '*') -DestinationPath $zip;" ^
  "Remove-Item $pkg -Recurse -Force;" ^
  "Get-Item '%~dp0dist\WhiteScholar.exe', $zip | Select-Object Name, @{N='MB';E={[math]::Round($_.Length/1MB,1)}}"

echo Готово! Файлы находятся в папке dist\
pause

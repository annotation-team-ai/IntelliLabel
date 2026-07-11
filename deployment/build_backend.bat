@echo off
echo === Building Windows Backend Sidecar ===
cd ..\backend

pip install pyarmor pyinstaller
pyarmor gen -O obf_dist app/ core/ tools/
pyinstaller -y -F run.py -n api-server --paths obf_dist

echo === Moving to Tauri ===
mkdir ..\src-tauri\bin

FOR /F "tokens=* USEBACKQ" %%F IN (`rustc -Vv ^| findstr host`) DO (
SET PLATFORM_TRIPLE=%%F
)
:: Quick trim trick to get just the triple
set PLATFORM_TRIPLE=%PLATFORM_TRIPLE:host: =%

copy dist\api-server.exe "..\src-tauri\bin\api-server-%PLATFORM_TRIPLE%.exe"

echo === Success ===
echo You can now run "npm run tauri build" in the /src/ directory to package the frontend and sidecar into a single app!

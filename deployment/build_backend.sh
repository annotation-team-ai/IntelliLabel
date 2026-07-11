#!/bin/bash
# MacOS / Linux Build Script
set -e

echo "=== Building Backend Sidecar ==="
cd ../backend

# obfuscate
pip install pyarmor pyinstaller
pyarmor gen -O obf_dist app/ core/ tools/ 
# create executable
pyinstaller -y -F run.py -n api-server --paths obf_dist

echo "=== Moving to Tauri ==="
# Get absolute path or just copy it
TARGET_DIR="../src-tauri/bin"
mkdir -p "$TARGET_DIR"

# Note: We name it exactly as expected by tauri (assuming x86_64 linux here as a quick default for the builder, package_app.txt will explain how this handles triple)
PLATFORM_TRIPLE=$(rustc -Vv | grep host | awk '{print $2}')
cp dist/api-server "$TARGET_DIR/api-server-$PLATFORM_TRIPLE"

echo "=== Success ==="
echo "You can now run 'npm run tauri build' in the /src/ directory to package the frontend and sidecar into a single app!"

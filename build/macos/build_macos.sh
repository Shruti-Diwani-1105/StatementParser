#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_ROOT"

echo "============================================"
echo " Building StatementParser (macOS)"
echo "============================================"

PYTHON_BIN="${PROJECT_ROOT}/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Virtual environment not found at .venv; creating..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi

# Support optional ARCH=universal2|x86_64|arm64 environment variable
if [[ -n "${TARGET_ARCH:-}" ]]; then
  export PYINSTALLER_TARGET_ARCH="$TARGET_ARCH"
fi

export PYINSTALLER_CONFIG_DIR="${PROJECT_ROOT}/temp/pyinstaller_cache"
mkdir -p "$PYINSTALLER_CONFIG_DIR"

.venv/bin/pyinstaller --noconfirm --clean build/macos/statement_parser.spec

APP_PATH="dist/StatementParser.app"
DMG_PATH="dist/StatementParser-1.0.0-macOS.dmg"

if [[ -d "$APP_PATH" ]]; then
  echo "App bundle created: $APP_PATH"
  if command -v hdiutil >/dev/null 2>&1; then
    rm -f "$DMG_PATH"
    STAGE_DIR="$(mktemp -d)"
    cp -R "$APP_PATH" "$STAGE_DIR/"
    ln -s /Applications "$STAGE_DIR/Applications"
    hdiutil create -volname "StatementParser" \
      -srcfolder "$STAGE_DIR" -ov -format UDZO "$DMG_PATH"
    rm -rf "$STAGE_DIR"
    echo "DMG installer created: $DMG_PATH"
  fi
else
  echo "ERROR: .app bundle was not created." >&2
  exit 1
fi

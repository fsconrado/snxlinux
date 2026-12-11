#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [ -x "${PROJECT_DIR}/.venv/bin/python" ] && [ "${PYTHON_BIN}" = "python3" ]; then
    PYTHON_BIN="${PROJECT_DIR}/.venv/bin/python"
fi

echo "==> [SNXLinux] Gerando bundle standalone com PyInstaller..."
cd "${PROJECT_DIR}"
rm -rf build dist/snxlinux

"${PYTHON_BIN}" -m PyInstaller \
    --noconfirm \
    --clean \
    --windowed \
    --onedir \
    --name snxlinux \
    --add-data "assets:assets" \
    --add-data "snxlinux/ui/assets:snxlinux/ui/assets" \
    --collect-submodules keyring.backends \
    --exclude-module PySide6.QtWebEngineCore \
    --exclude-module PySide6.QtWebEngineWidgets \
    --exclude-module PySide6.QtWebEngineQuick \
    --exclude-module PySide6.QtPdf \
    --exclude-module PySide6.QtPdfWidgets \
    --exclude-module PySide6.QtQml \
    --exclude-module PySide6.QtQuick \
    --exclude-module PySide6.Qt3DCore \
    --exclude-module PySide6.QtMultimedia \
    snxlinux/__main__.py

echo "==> Bundle gerado em: ${PROJECT_DIR}/dist/snxlinux"

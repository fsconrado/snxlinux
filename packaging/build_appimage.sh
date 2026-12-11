#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${PROJECT_DIR}"

if [ ! -x "dist/snxlinux/snxlinux" ]; then
    "${PROJECT_DIR}/packaging/build_bundle.sh"
fi

VERSION="$(python3 -c 'import re; print(re.search(r"__version__\s*=\s*\"([^\"]+)\"", open("snxlinux/__init__.py").read()).group(1))')"
ARCH="$(uname -m)"
APPDIR="${PROJECT_DIR}/build/SNXLinux.AppDir"
OUT_APPIMAGE="${PROJECT_DIR}/dist/SNXLinux-${VERSION}-${ARCH}.AppImage"

rm -rf "${APPDIR}"
mkdir -p \
    "${APPDIR}/usr/bin" \
    "${APPDIR}/usr/share/applications" \
    "${APPDIR}/usr/share/icons/hicolor/512x512/apps"

cp -a dist/snxlinux/. "${APPDIR}/usr/bin/"
cp assets/snxlinux.png "${APPDIR}/snxlinux.png"
ln -sf snxlinux.png "${APPDIR}/.DirIcon"
cp assets/snxlinux.png "${APPDIR}/usr/share/icons/hicolor/512x512/apps/snxlinux.png"

cat > "${APPDIR}/snxlinux.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Version=1.0
Name=SNXLinux
GenericName=VPN Client
Comment=Native Check Point VPN client GUI compatible with snx-rs
Exec=snxlinux
Icon=snxlinux
Terminal=false
Categories=Network;Security;
StartupNotify=true
StartupWMClass=snxlinux
EOF
cp "${APPDIR}/snxlinux.desktop" "${APPDIR}/usr/share/applications/snxlinux.desktop"

cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "${HERE}/usr/bin/snxlinux" "$@"
EOF
chmod +x "${APPDIR}/AppRun"

APPIMAGETOOL_BIN="${APPIMAGETOOL:-appimagetool}"
if ! command -v "${APPIMAGETOOL_BIN}" >/dev/null 2>&1; then
    echo "Erro: appimagetool não encontrado. Defina APPIMAGETOOL ou instale-o." >&2
    exit 1
fi

ARCH="${ARCH}" APPIMAGE_EXTRACT_AND_RUN=1 "${APPIMAGETOOL_BIN}" "${APPDIR}" "${OUT_APPIMAGE}"
chmod +x "${OUT_APPIMAGE}"
echo "==> AppImage gerado: ${OUT_APPIMAGE}"

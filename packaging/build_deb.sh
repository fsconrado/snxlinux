#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${PROJECT_DIR}"

if [ ! -x "dist/snxlinux/snxlinux" ]; then
    "${PROJECT_DIR}/packaging/build_bundle.sh"
fi

VERSION="$(python3 -c 'import re; print(re.search(r"__version__\s*=\s*\"([^\"]+)\"", open("snxlinux/__init__.py").read()).group(1))')"
DEB_ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
STAGE_DIR="${PROJECT_DIR}/build/deb-stage"
OUT_DEB="${PROJECT_DIR}/dist/snxlinux_${VERSION}_${DEB_ARCH}.deb"

rm -rf "${STAGE_DIR}"
mkdir -p \
    "${STAGE_DIR}/DEBIAN" \
    "${STAGE_DIR}/opt/snxlinux" \
    "${STAGE_DIR}/usr/bin" \
    "${STAGE_DIR}/usr/share/applications" \
    "${STAGE_DIR}/usr/share/icons/hicolor/scalable/apps" \
    "${STAGE_DIR}/usr/share/icons/hicolor/512x512/apps"

cp -a dist/snxlinux/. "${STAGE_DIR}/opt/snxlinux/"
ln -s /opt/snxlinux/snxlinux "${STAGE_DIR}/usr/bin/snxlinux"

cp assets/snxlinux.svg "${STAGE_DIR}/usr/share/icons/hicolor/scalable/apps/snxlinux.svg"
cp assets/snxlinux.png "${STAGE_DIR}/usr/share/icons/hicolor/512x512/apps/snxlinux.png"

cat > "${STAGE_DIR}/usr/share/applications/snxlinux.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Version=1.0
Name=SNXLinux
GenericName=VPN Client
Comment=Native Check Point VPN client GUI compatible with snx-rs
Exec=/usr/bin/snxlinux
Icon=snxlinux
Terminal=false
Categories=Network;Security;
StartupNotify=true
StartupWMClass=snxlinux
EOF

cat > "${STAGE_DIR}/DEBIAN/control" <<EOF
Package: snxlinux
Version: ${VERSION}
Section: net
Priority: optional
Architecture: ${DEB_ARCH}
Depends: libxcb-cursor0 | libxcb-icccm4, libegl1, libgl1, libxkbcommon0, libdbus-1-3
Recommends: gnome-keyring | kwalletmanager | kwallet6, pkexec | policykit-1
Maintainer: Fabiano Santos Conrado <https://github.com/fsconrado/snxlinux>
Homepage: https://github.com/fsconrado/snxlinux
Description: Native Check Point VPN GUI for Linux (snx-rs)
 Graphical VPN manager for Check Point SSL/IPsec VPNs using snx-rs and snxctl,
 featuring 4 minimal/classic layouts, 10 dynamic languages, keyring storage,
 MFA/OTP support, and opt-in security monitoring.
EOF

cat > "${STAGE_DIR}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
if ! command -v snxctl >/dev/null 2>&1; then
    echo ""
    echo "[SNXLinux] Nota: 'snxctl' / 'snx-rs' ainda nao foi detectado neste sistema."
    echo "[SNXLinux] Ao abrir o SNXLinux, clique em 'Instalar snx-rs...' no banner superior"
    echo "[SNXLinux] ou baixe manualmente em: https://github.com/ancwrd1/snx-rs/releases"
    echo ""
fi
exit 0
EOF
chmod 0755 "${STAGE_DIR}/DEBIAN/postinst"

dpkg-deb --build --root-owner-group "${STAGE_DIR}" "${OUT_DEB}"
echo "==> Pacote .deb gerado: ${OUT_DEB}"

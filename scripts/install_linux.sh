#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"
BIN_DIR="${HOME}/.local/bin"
APPS_DIR="${HOME}/.local/share/applications"
ICON_SVG_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"
ICON_PNG_DIR="${HOME}/.local/share/icons/hicolor/512x512/apps"

echo "==> [SNXLinux] Instalando a partir de: ${PROJECT_DIR}"

if ! command -v python3 >/dev/null 2>&1; then
    echo "Erro: python3 não encontrado. Instale Python 3.11+ antes de continuar." >&2
    exit 1
fi

if ! python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"; then
    echo "Erro: Python 3.11+ é obrigatório (encontrado: $(python3 --version))." >&2
    exit 1
fi

if [ ! -d "${VENV_DIR}" ] || [ ! -x "${VENV_DIR}/bin/pip" ]; then
    echo "==> Criando ambiente virtual em ${VENV_DIR}..."
    rm -rf "${VENV_DIR}"
    if ! python3 -m venv "${VENV_DIR}"; then
        rm -rf "${VENV_DIR}"
        echo "" >&2
        echo "Erro ao criar o ambiente virtual Python (módulo venv/ensurepip ausente)." >&2
        echo "No Ubuntu/Debian, instale com: sudo apt update && sudo apt install -y python3-venv" >&2
        exit 1
    fi
fi

echo "==> Instalando dependências Python..."
"${VENV_DIR}/bin/python" -m pip install --upgrade pip setuptools wheel
"${VENV_DIR}/bin/python" -m pip install -r "${PROJECT_DIR}/requirements.txt"
"${VENV_DIR}/bin/python" -m pip install --no-build-isolation --no-deps -e "${PROJECT_DIR}"

echo "==> Instalando ícones do aplicativo..."
mkdir -p "${ICON_SVG_DIR}" "${ICON_PNG_DIR}" "${BIN_DIR}" "${APPS_DIR}"
cp "${PROJECT_DIR}/assets/snxlinux.svg" "${ICON_SVG_DIR}/snxlinux.svg"
cp "${PROJECT_DIR}/assets/snxlinux.png" "${ICON_PNG_DIR}/snxlinux.png"

echo "==> Criando lançador em ${BIN_DIR}/snxlinux..."
cat > "${BIN_DIR}/snxlinux" <<EOF
#!/usr/bin/env bash
exec "${VENV_DIR}/bin/python" -m snxlinux "\$@"
EOF
chmod +x "${BIN_DIR}/snxlinux"

echo "==> Criando atalho de menu em ${APPS_DIR}/snxlinux.desktop..."
cat > "${APPS_DIR}/snxlinux.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=SNXLinux
GenericName=VPN Client
Comment=Gerenciador gráfico de VPN compatível com snx-rs
Exec=${BIN_DIR}/snxlinux
Icon=snxlinux
Terminal=false
Categories=Network;Security;
StartupNotify=true
StartupWMClass=snxlinux
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "${HOME}/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

echo ""
echo "Instalação concluída!"
echo " - Execute pelo menu de aplicativos procurando por 'SNXLinux' ou pelo terminal: ${BIN_DIR}/snxlinux"
echo " - Certifique-se de que o serviço snx-rs esteja ativo: sudo systemctl enable --now snx-rs"

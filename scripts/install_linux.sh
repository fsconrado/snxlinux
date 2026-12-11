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

if ! command -v snxctl >/dev/null 2>&1 && ! command -v snx-rs >/dev/null 2>&1; then
    echo ""
    echo "Aviso: o motor VPN 'snx-rs' / 'snxctl' ainda não está instalado neste computador."
    echo "Sem ele, o SNXLinux abre normalmente (e também oferece um botão 'Instalar snx-rs...' no banner),"
    echo "mas você precisará do snx-rs para conectar à VPN."
    if [ -t 0 ] && command -v dpkg >/dev/null 2>&1; then
        read -r -p "Deseja baixar e instalar agora o pacote .deb oficial do snx-rs (ancwrd1/snx-rs)? [s/N] " REPLY_SNX
        case "${REPLY_SNX}" in
            [sS]|[sS][iI][mM]|[yY]|[yY][eE][sS])
                TMP_SNX_DIR="$(mktemp -d)"
                if "${VENV_DIR}/bin/python" - "${TMP_SNX_DIR}" <<'PYEOF'
import json
import platform
import shutil
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ALLOWED_HOSTS = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")

def validate_https(url: str) -> bool:
    parsed = urllib.parse.urlparse((url or "").strip())
    return parsed.scheme.lower() == "https" and (parsed.hostname or "").lower() in ALLOWED_HOSTS

dest_dir = Path(sys.argv[1])
api_url = "https://api.github.com/repos/ancwrd1/snx-rs/releases/latest"
req = urllib.request.Request(api_url, headers={"Accept": "application/vnd.github+json", "User-Agent": "SNXLinux-Installer"})
with urllib.request.urlopen(req, timeout=15) as resp:
    data = json.loads(resp.read().decode("utf-8"))

machine = platform.machine().lower()
tokens = ("arm64", "aarch64") if machine in ("aarch64", "arm64") else ("amd64", "x86_64")
dl_url = None
for allow_webkit in (False, True):
    for asset in data.get("assets", []):
        name = str(asset.get("name") or "").lower()
        url = str(asset.get("browser_download_url") or "")
        if not name.endswith(".deb") or not any(t in name for t in tokens):
            continue
        if not allow_webkit and "webkit" in name:
            continue
        if validate_https(url):
            dl_url = url
            break
    if dl_url:
        break

if not dl_url:
    raise SystemExit("Nenhum pacote .deb compatível encontrado na última release do snx-rs.")

out_file = dest_dir / Path(urllib.parse.urlparse(dl_url).path).name
print(f"==> Baixando {dl_url}...")
with urllib.request.urlopen(urllib.request.Request(dl_url, headers={"User-Agent": "SNXLinux-Installer"}), timeout=30) as resp, out_file.open("wb") as fp:
    if not validate_https(resp.geturl()):
        raise SystemExit(f"Redirect bloqueado por segurança: {resp.geturl()}")
    shutil.copyfileobj(resp, fp)
print(out_file)
PYEOF
                then
                    DEB_FILE="$(find "${TMP_SNX_DIR}" -maxdepth 1 -name '*.deb' | head -n 1)"
                    if [ -n "${DEB_FILE}" ]; then
                        sudo dpkg -i "${DEB_FILE}" || (command -v apt-get >/dev/null 2>&1 && sudo apt-get install -f -y)
                        sudo systemctl enable --now snx-rs
                    fi
                else
                    echo "Não foi possível baixar automaticamente. Baixe manualmente em: https://github.com/ancwrd1/snx-rs/releases"
                fi
                rm -rf "${TMP_SNX_DIR}"
                ;;
            *)
                echo "Ok! Você pode instalar depois em https://github.com/ancwrd1/snx-rs/releases ou pelo botão dentro do SNXLinux."
                ;;
        esac
    else
        echo " - Instale o snx-rs oficial em: https://github.com/ancwrd1/snx-rs/releases"
        echo " - Depois ative o serviço: sudo systemctl enable --now snx-rs"
    fi
else
    echo " - Certifique-se de que o serviço snx-rs esteja ativo: sudo systemctl enable --now snx-rs"
fi

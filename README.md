# SNXLinux

Gerenciador gráfico nativo para Linux da VPN corporativa compatível com **Check Point** utilizando o motor **`snx-rs` (`snxctl` + serviço `systemd`)**, construído em **Python 3.11+ / PySide6 (Qt6)**.

Projetado para oferecer uma experiência simples para usuários iniciantes e controle completo para usuários avançados — sem precisar usar o terminal no dia a dia.

---

## Recursos Principais

- **4 Estilos de Interface + Tema Claro/Escuro (troca ao vivo pelo botão `Visual ▾`):**
  - **Cartões de Perfil (Alt. A):** lista limpa com switch individual e telemetria inline.
  - **Botão Central — Zen (Alt. B):** botão circular central com anel de status, cronômetro e seletor de perfil.
  - **Barra Ultra-Compacta + Abas (Alt. C):** janela enxuta com gaveta expansível em abas (`Perfil` e `Logs`).
  - **Completa (Avançado):** barra lateral de perfis, editor e painel de logs simultâneos.
- **UX Progressiva em 3 Níveis:**
  1. **Essencial:** Nome, Servidor, Porta, Detectar Servidor, Usuário, Senha e Keyring.
  2. **Conexão e Certificados:** Autenticação, `login-type`, Protocolo (`SSL` / `IPsec`), IKEv1/IKEv2, certificado `.p12`/`.pfx` e CA customizada.
  3. **Avançado:** Health-Check TCP, rotas adicionais (com normalização automática de IPv4 sem máscara para `/32`), MTU (`1350` / `Auto`), transporte IPsec (`udp` / `tcpt` / `kernel`), `set-routing-domains`, `default-route`, `disable-ipv6`, reconexão automática/persistente e argumentos extras.
- **Ícone dinâmico na bandeja do sistema (`QSystemTrayIcon`):**
  - **Vermelho:** Desconectado / Erro (`✕`)
  - **Laranja:** Conectando, Reconectando, Desconectando, Aguardando MFA/OTP ou Degradado
  - **Verde com check (`✓`):** Conectado e saudável
- **Instância única:** evita abrir múltiplas janelas ou ícones duplicados na bandeja; tentar abrir novamente foca a janela ativa.
- **Integração segura com `snx-rs` / `snxctl` 6.7.0+:**
  - Senhas salvas exclusivamente no **GNOME Keyring / KWallet** via `keyring` (nunca em JSON ou `.conf`).
  - Arquivos `.conf` gerados em `~/.config/snx-rs/` com permissão `0600`.
  - Suporte interativo a senha e código **2FA / Token / OTP** via Pseudo-Terminal (`pty.openpty()`).
  - Auto-recuperação automática de sessão presa no daemon (`another connection is already in progress`).
- **Monitoramento em 3 camadas + D-Bus:** daemon `snxctl`, interface de rede no kernel (`snx-tun`, `snx-xfrm`, `tun*`) e Health-Check TCP com medição de latência, além de reconexão automática após suspensão ou troca de rede.
- **Notificação opcional por E-mail (SMTP):** envia um aviso opcional quando o túnel recebe um IP (senha SMTP armazenada no Keyring).
- **Logs sanitizados em tempo real:** remove sequências ANSI e mascara senhas/OTP (`••••••••`).

---

## 1. Pré-requisitos do Sistema

### Motor `snx-rs`
O **SNXLinux** é a interface gráfica que controla o daemon `snx-rs` e o CLI `snxctl` (versão 6.7.0+ recomendada).

1. Instale o pacote oficial do `snx-rs` para sua distribuição (`.deb`, `.rpm` ou via Cargo a partir do repositório oficial do projeto `snx-rs`).
2. Habilite e inicie o serviço `systemd`:

```bash
sudo systemctl enable --now snx-rs
sudo systemctl status snx-rs
```

> **Regra de segurança:** nunca execute a interface gráfica `snxlinux` como `root`. Apenas o serviço `systemd` do `snx-rs` opera com privilégios de rede.

### Pacotes do Sistema (Python + Qt6 + Keyring)

- **Ubuntu / Debian:**
  ```bash
  sudo apt update
  sudo apt install -y git python3 python3-venv libxcb-cursor0 libegl1 gnome-keyring
  ```
- **Fedora:**
  ```bash
  sudo dnf install -y git python3 mesa-libEGL libxcb-cursor gnome-keyring
  ```
- **Arch Linux:**
  ```bash
  sudo pacman -S --needed git python libxcb xcb-util-cursor gnome-keyring
  ```

---

## 2. Instalação Rápida do SNXLinux

```bash
git clone https://github.com/fsconrado/snxlinux.git
cd snxlinux
chmod +x scripts/install_linux.sh
./scripts/install_linux.sh
```

O script cria o ambiente virtual `.venv`, instala as dependências de `requirements.txt`, copia os ícones para `~/.local/share/icons/hicolor/`, gera `~/.local/bin/snxlinux` e registra o atalho `~/.local/share/applications/snxlinux.desktop`.

Se `~/.local/bin` ainda não estiver no seu `PATH`, abra pelo menu de aplicativos procurando por **SNXLinux** ou execute `~/.local/bin/snxlinux`.

---

## 3. Modo Simulação (`SNXLINUX_MOCK=1`)

Para testar toda a interface gráfica, troca de layouts, tema claro/escuro, MFA/OTP e logs sem precisar do `snx-rs` instalado:

```bash
SNXLINUX_MOCK=1 .venv/bin/python -m snxlinux
```

Também é possível ativar o **Modo Simulação (`MockVPNBackend`)** em **Configurações → Geral**.

---

## 4. Executando os Testes Automatizados

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
```

---

## 5. Solução de Problemas Comuns

- **Banner "Serviço systemd snx-rs parado":** execute `sudo systemctl enable --now snx-rs` e clique em **Reverificar**.
- **Sessão presa após queda brusca:** se a auto-recuperação automática não destravar o daemon, reinicie o serviço com `sudo systemctl restart snx-rs`.
- **Erro `certificate was not trusted`:** ative **"Ignorar validação do certificado SSL do servidor"** na seção **Conexão e Certificados** do perfil ou selecione a CA institucional (`.pem`/`.crt`/`.der`).
- **Conflito de IP com o Wi-Fi local:** em **Avançado**, adicione os IPs ou sub-redes internas em **Rotas adicionais** (ex.: `10.0.0.10/32`) e defina MTU `1350`.
- **Senha não persistida entre sessões:** certifique-se de que o serviço Secret Service (`gnome-keyring-daemon` ou `kwalletd`) está ativo e desbloqueado.

---

## Autor, Créditos e Apoio

- **Autor:** **Fabiano Santos Conrado** ([github.com/fsconrado](https://github.com/fsconrado))
- **Apoio opcional:** se o **SNXLinux** ajudou no seu dia a dia e quiser contribuir com o desenvolvimento contínuo (Linux e macOS), você pode enviar uma doação opcional via **Pix (chave aleatória)**:
  - `7cbe5ca4-587c-495e-9121-99c8afa32e4a`

## Aviso Legal e Licença

- **Licença:** distribuído sob a [Licença MIT](LICENSE) (`Copyright (c) 2026 Fabiano Santos Conrado`).
- **Isenção de responsabilidade:** o **SNXLinux** é um projeto independente e open-source, sem afiliação, patrocínio ou endosso da **Check Point Software Technologies** ou dos mantenedores do **`snx-rs`**. O uso é de inteira responsabilidade do usuário.

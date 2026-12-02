# SNXLinux

Gerenciador gráfico nativo para Linux da VPN **Check Point** construído em **Python 3.11+ / PySide6 (Qt6)**, projetado para controlar o motor **`snx-rs` (`snxctl` + serviço `systemd`)** sem necessidade de terminal manual.

Inspirado no SNXMac, oferece visibilidade imediata do status da conexão na barra superior (**System Tray**), suporte interativo completo a senha/MFA via Pseudo-Terminal (`pty.openpty()`), armazenamento seguro de credenciais no Secret Service do Linux (`keyring`) e monitoramento em 3 camadas.

---

## Recursos Principais

- **Ícone dinâmico na barra superior (`QSystemTrayIcon`):**
  - **Vermelho:** Desconectado
  - **Laranja:** Conectando, Reconectando, Desconectando, Aguardando MFA/Token ou Degradado
  - **Verde com check (`✓`):** Conectado e saudável
  - **Vermelho com X (`✕`):** Erro na conexão
- **Múltiplos perfis seguros:** salvos em `~/.config/snxlinux/profiles.json` sem senhas; credenciais gravadas exclusivamente no **GNOME Keyring / KWallet** via `keyring`.
- **Integração fiel ao `snx-rs` / `snxctl` 6.7.0+:**
  - Gera arquivos `.conf` em `~/.config/snx-rs/snxlinux-<uuid>.conf` com permissão estrita `0600` e chaves oficiais (`server-name`, `user-name`, `login-type`, `ike-version`, `tunnel-type`, `ignore-server-cert`, `ca-cert`, `cert-type=pkcs12`, `ike-persist`, `ike-lifetime=604800`).
  - Execução interativa com `pty.openpty()` para envio automático de senha do Keyring e modal nativo para código **2FA / Token / OTP**.
  - Botão **Detectar Servidor** (`snx-rs -m info -s <host[:porta]>`) que identifica métodos aceitos e preenche automaticamente `login_type` (`vpn_*`).
- **Monitoramento em 3 camadas + D-Bus:**
  1. **Daemon (`snxctl -c <conf> status`)**
  2. **Kernel Linux (`/sys/class/net` / `psutil` / `ioctl`)** para interfaces `tun*`, `tunsnx*`, `utun*`, `xfrm*`
  3. **Health-Check TCP opcional** com medição de latência (`ms`) e detecção de túnel degradado
  - Reconexão automática configurável (até 3 tentativas) e reagendamento imediato após suspensão (`login1`) ou troca de rede (`NetworkManager`).
- **Logs sanitizados em tempo real:** mascaramento automático de senhas/OTP (`••••••••`) e remoção de códigos de cor ANSI.

---

## 1. Instalação do Motor `snx-rs` no Linux

O **SNXLinux** é a interface gráfica que controla o daemon `snx-rs` e o CLI `snxctl`. Instale o `snx-rs` (versão 6.7.0+ recomendada):

1. Baixe o pacote da sua distribuição (`.deb`, `.rpm` ou binários) ou compile via Cargo a partir do repositório oficial do projeto `snx-rs`.
2. Instale os binários `snx-rs` e `snxctl` em `/usr/local/bin/` ou `/usr/bin/`.
3. Habilite e inicie o serviço `systemd` responsável pelos privilégios do túnel e rotas:

```bash
sudo systemctl enable --now snx-rs
```

4. Verifique o status do serviço:

```bash
sudo systemctl status snx-rs
```

> **Regra de segurança:** nunca execute a interface gráfica `snxlinux` como `root`. Apenas o serviço `systemd` do `snx-rs` opera com privilégios de rede.

---

## 2. Instalação do SNXLinux (Atalho no Menu de Aplicativos)

Na raiz do repositório:

```bash
chmod +x scripts/install_linux.sh
./scripts/install_linux.sh
```

O script cria o ambiente virtual `.venv`, instala as dependências de `requirements.txt`, copia os ícones (`assets/snxlinux.svg` e `assets/snxlinux.png`) para `~/.local/share/icons/hicolor/`, gera `~/.local/bin/snxlinux` e registra o atalho `~/.local/share/applications/snxlinux.desktop`.

---

## 3. Executando em Modo Simulação (`SNXLINUX_MOCK=1`)

Para testar toda a interface gráfica, troca de perfis, fluxo de MFA/OTP, ícones do System Tray e logs sem precisar do `snx-rs` instalado:

```bash
SNXLINUX_MOCK=1 .venv/bin/python -m snxlinux
```

Você também pode ativar ou desativar o **Modo Simulação (`MockVPNBackend`)** diretamente na janela de **Configurações** do aplicativo.

---

## 4. Executando os Testes Automatizados

Ative ou use diretamente o Python do `.venv`:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
```

Os testes cobrem:
- `tests/test_log_sanitizer.py` — remoção de ANSI e mascaramento de múltiplos segredos
- `tests/test_profile_repository.py` — CRUD JSON e retrocompatibilidade de campos
- `tests/test_snx_config_generator.py` — chaves oficiais do `snx-rs`, permissão `0600` e ausência de senhas
- `tests/test_vpn_store.py` — máquina de estados completa, MFA/OTP, erros de autenticação/certificado, monitor em 3 camadas, reconexão automática e limpeza do Keyring ao excluir perfil
- `tests/test_ui_smoke.py` — renderização dos ícones de bandeja e sincronização do editor de perfis

---

## Solução de Problemas Comuns

- **Banner "Serviço systemd snx-rs parado":** execute `sudo systemctl enable --now snx-rs` e clique em **Reverificar**.
- **Erro `certificate was not trusted`:** ative **"Ignorar validação do certificado SSL do servidor"** no perfil ou selecione o certificado CA da organização (`.pem`/`.crt`/`.der`).
- **Senha não persistida entre sessões:** certifique-se de que o serviço Secret Service da sua sessão (`gnome-keyring-daemon` ou `kwalletd`) está ativo e desbloqueado.

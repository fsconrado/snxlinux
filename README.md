<p align="center">
  <img src="assets/snxlinux.png" alt="Logo SNXLinux" width="96" />
</p>

<h1 align="center">SNXLinux</h1>

<p align="center">
  <strong>Cliente gráfico nativo para Linux da VPN corporativa compatível com Check Point (<code>snx-rs</code> / <code>snxctl</code>)</strong>
</p>

<p align="center">
  <a href="https://github.com/fsconrado/snxlinux/actions/workflows/tests.yml">
    <img src="https://github.com/fsconrado/snxlinux/actions/workflows/tests.yml/badge.svg" alt="Tests" />
  </a>
  <a href="https://github.com/fsconrado/snxlinux/releases/tag/v1.5.0">
    <img src="https://img.shields.io/badge/vers%C3%A3o-v1.5.0-0284C7" alt="Versão v1.5.0" />
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/licen%C3%A7a-MIT-16A34A" alt="Licença MIT" />
  </a>
  <img src="https://img.shields.io/badge/Idiomas-10%20ao%20vivo-7C3AED" alt="10 Idiomas" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/UI-PySide6%20%2F%20Qt6-41CD52" alt="PySide6 / Qt6" />
  <img src="https://img.shields.io/badge/SO-Linux-FCC624?logo=linux&logoColor=black" alt="Linux" />
</p>

<p align="center">
  <a href="#galeria-de-interfaces">Interfaces</a> •
  <a href="#10-idiomas-com-tradu%C3%A7%C3%A3o-din%C3%A2mica-ao-vivo">10 Idiomas</a> •
  <a href="#monitoramento-de-seguran%C3%A7a-e-atualiza%C3%A7%C3%B5es-opt-in">Segurança</a> •
  <a href="#recursos-principais">Recursos</a> •
  <a href="#1-pr%C3%A9-requisitos-do-sistema">Pré-requisitos</a> •
  <a href="#2-instala%C3%A7%C3%A3o-r%C3%A1pida">Instalação</a> •
  <a href="SECURITY.md">Política de Segurança</a> •
  <a href="#autor-cr%C3%A9ditos-e-apoio">Apoiar</a>
</p>

---

O **SNXLinux** é uma interface gráfica nativa em **Python 3.11+ / PySide6 (Qt6)** feita para controlar o motor **`snx-rs` (`snxctl` + serviço `systemd`)** sem precisar lidar com comandos manuais no terminal, arquivos `.conf` na mão ou senhas em texto puro.

Projetado para atender desde usuários iniciantes (preencher servidor, usuário, senha e clicar em conectar) até administradores que precisam de rotas customizadas, controle de MTU, transporte IPsec, reconexão em 1 clique, monitoramento de segurança opt-in e logs sanitizados em tempo real.

---

## Galeria de Interfaces

Alterne **ao vivo** pelo botão **`Visual ▾`** na própria janela ou pelo ícone da bandeja entre **4 layouts** e **2 temas** (**Preto Minimalista** padrão e **Claro / Nativo**):

| Layout | Descrição |
| --- | --- |
| **Botão Central — Simples / Zen (Padrão)** | Anel central interativo com status em tempo real, cronômetro, telemetria e botão **Reconectar (`↻`)**. |
| **Cartões de Perfil — Prático** | Lista minimalista com switch individual, telemetria inline no card ativo, botão **Reconectar (`↻`)** e menu de contexto. |
| **Barra Ultra-Compacta + Abas** | Mínimo espaço na tela com gaveta retrátil (`Perfil` \| `Logs`) e ação **Reconectar (`↻`)** integrada. |
| **Completa — Sidebar, Editor e Logs** | Visualização clássica completa com organização progressiva em 3 camadas, banner de status e console de logs em tempo real. |

<table>
  <tr>
    <td align="center" width="50%">
      <strong>Botão Central — Simples / Zen (Padrão)</strong><br />
      <sub>Tema Preto Minimalista com foco absoluto no anel central e cadeado de status</sub><br /><br />
      <img src="docs/screenshots/layout_hero_dark.png" alt="SNXLinux Botão Central (Tema Preto Minimalista)" width="310" />
    </td>
    <td align="center" width="50%">
      <strong>Cartões de Perfil — Prático</strong><br />
      <sub>Tema Claro / Nativo com switch individual e telemetria inline</sub><br /><br />
      <img src="docs/screenshots/layout_cards_light.png" alt="SNXLinux Modo Cartões (Tema Claro)" width="320" />
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <strong>Barra Ultra-Compacta + Abas</strong><br />
      <sub>Mínimo espaço na tela com gaveta retrátil (<code>Perfil</code> | <code>Logs</code>)</sub><br /><br />
      <img src="docs/screenshots/layout_compact_dark.png" alt="SNXLinux Barra Compacta" width="380" />
    </td>
    <td align="center" width="50%">
      <strong>Completa — Sidebar, Editor e Logs</strong><br />
      <sub>Visualização completa com organização progressiva em 3 níveis</sub><br /><br />
      <img src="docs/screenshots/layout_classic_dark.png" alt="SNXLinux Modo Completo" width="420" />
    </td>
  </tr>
</table>

---

## 10 Idiomas com Tradução Dinâmica Ao Vivo

Na primeira abertura, o **SNXLinux** detecta automaticamente o idioma do sistema operacional (`LC_ALL` / `LANG` / `locale`) com fallback seguro para **English (`en`)**. Ao trocar o idioma em **Configurações → Geral**, **toda a interface visível é retraduzida imediatamente sem reiniciar** (janelas, 4 layouts, status da conexão, menus, System Tray, editor de perfis, logs e configurações):

| Código | Idioma | Código | Idioma |
| --- | --- | --- | --- |
| `pt-BR` | Português (Brasil) | `de` | Deutsch |
| `en` | English *(fallback padrão)* | `nl` | Nederlands |
| `es` | Español | `ru` | Русский |
| `fr` | Français | `zh` | 中文 (简体) |
| `it` | Italiano | `ja` | 日本語 |

---

## Monitoramento de Segurança e Atualizações (Opt-in)

Recurso **100% opcional e desabilitado por padrão** (`security_monitor_enabled = false`), concentrado exclusivamente na aba **Configurações → Segurança**, sem banners vermelhos ou pop-ups invasivos na tela principal:

- **Atalho discreto de escudo:** quando ativado pelo usuário, um pequeno ícone de escudo aparece no topo dos 4 layouts (com indicador sutil se houver alerta ativo), abrindo diretamente a aba **Segurança**.
- **Execução isolada da VPN:** consultas rodam em segundo plano (`12h`, `24h` padrão, `7 dias` ou manual em **Verificar Agora**); falhas de rede nunca atrasam nem derrubam o túnel VPN.
- **Whitelist estrita HTTPS (`TrustedReferenceSources`):** aceita exclusivamente **HTTPS** para domínios oficiais:
  - `github.com` / `api.github.com` (repositório oficial do `snx-rs` e do `SNXLinux`)
  - `osv.dev` / `api.osv.dev` (banco oficial de vulnerabilidades do Google)
- **Zero falsos positivos:** verifica `patched_versions` e `first_patched_version`, descartando automaticamente alertas já corrigidos na versão instalada, e remove marcações Markdown cruas dos resumos.
- **Gerenciamento de alertas:** cada alerta pode ser **Ignorado** (persistido por ID) e restaurado a qualquer momento em **Restaurar ignorados (N)**.
- **Políticas diferenciadas de ação:**
  - **Próprio app (`SNXLinux`):** política `report_to_developer` — exibe resumo e botão **Reportar ao desenvolvedor (GitHub)** abrindo Issue pré-preenchida (sem dados pessoais ou credenciais).
  - **Biblioteca externa (`snx-rs`):** política `managed_external_update` — exibe fonte oficial, confirmação explícita de responsabilidade (destacando a preferência manual), **backup automático** antes de **Atualizar**, opção **Reverter para `X.Y.Z`** e botão destrutivo **Excluir antiga (`X.Y.Z`)**. Escopo rígido na whitelist `{"snx-rs"}`: nunca toca em arquivos/pacotes fora do `snx-rs` e da pasta de backup do app.

---

## Recursos Principais

- **UX Progressiva em 3 Níveis (sem restringir ninguém):**
  1. **Essencial:** Nome do Perfil, Servidor, Porta, Detectar Servidor, Usuário, Senha e Keyring.
  2. **Conexão e Certificados (1 clique):** Autenticação (`Auto`, Senha, Senha + Token/OTP, Certificado `.p12`/`.pfx`, SAML/SSO), `login-type`, Protocolo (`SSL` / `IPsec`), IKEv1/IKEv2, ignorar certificado autoassinado e CA customizada.
  3. **Avançado (1 clique):** Health-Check TCP, `ike-persist`, **Rotas adicionais** (normaliza IPv4 sem máscara automaticamente para `/32` evitando conflito com Wi-Fi local), **MTU** (`1350` / `Auto`), transporte IPsec (`udp` / `tcpt` / `kernel`), `set-routing-domains`, `default-route`, `disable-ipv6`, reconexão automática/persistente e argumentos extras.
- **Reconectar em 1 clique (`↻`):** ação manual de desconectar e reconectar de forma limpa disponível na bandeja do sistema e nos 4 layouts quando conectado ou degradado.
- **Ícone dinâmico na bandeja do sistema (`QSystemTrayIcon`) e barra de tarefas:**
  - **Vermelho (cadeado aberto):** Desconectado
  - **Vermelho escuro (cadeado aberto com `✕`):** Erro na conexão
  - **Laranja (cadeado entreaberto `•••`):** Conectando, Reconectando, Desconectando, Aguardando MFA/OTP ou Degradado
  - **Verde (cadeado fechado):** Conectado e saudável
- **Instância única (`QLocalServer`):** clicar novamente no atalho traz a janela já aberta para frente, sem duplicar processo nem ícone na bandeja.
- **Suporte interativo completo ao `snx-rs` / `snxctl` 6.7.0+:**
  - Envio seguro de senha do Keyring e modal nativo para código **2FA / Token / OTP** via Pseudo-Terminal (`pty.openpty()`).
  - Auto-recuperação automática de sessão presa no daemon (`another connection is already in progress`).
- **Monitoramento em 3 camadas + D-Bus:** daemon `snxctl`, interface de rede no kernel (`snx-tun`, `snx-xfrm`, `tun*`) e Health-Check TCP com latência (`ms`), reagindo a suspensão (`login1`) e troca de rede (`NetworkManager`).
- **Notificação opcional por E-mail (SMTP):** avisa opcionalmente quando o túnel recebe IP (senha SMTP guardada apenas no Keyring).
- **Arquitetura de Segurança:**
  - GUI recusa iniciar como **`root`** — privilégios de rede ficam isolados no daemon `snx-rs`.
  - Senhas armazenadas exclusivamente no **GNOME Keyring / KWallet** via `keyring` (nunca em JSON ou `.conf`).
  - Arquivos `.conf` gravados com permissão restrita `0600`.
  - Logs sanitizados em tempo real removendo sequências ANSI e mascarando senhas/OTP (`••••••••`).

---

## 1. Instalação Fácil (Recomendado para Usuários Finais)

Não é necessário instalar `git` nem configurar ambiente Python. Baixe o instalador pronto na página oficial de [**Releases do GitHub**](https://github.com/fsconrado/snxlinux/releases) (gerado automaticamente pelo GitHub Actions com checksums `SHA256SUMS.txt`):

### Opção A — Ubuntu / Debian / Linux Mint / Pop!\_OS / Zorin (`.deb`)
1. Baixe o arquivo `snxlinux_<versao>_amd64.deb` em **Releases**.
2. Dê **duplo clique** no arquivo (ou execute `sudo apt install ./snxlinux_*.deb`).
3. Abra o **SNXLinux** pelo menu de aplicativos.

### Opção B — Qualquer Distribuição Linux (`AppImage`)
1. Baixe `SNXLinux-<versao>-x86_64.AppImage` em **Releases**.
2. Clique com o botão direito → **Propriedades → Permissões → Permitir execução como programa** (ou `chmod +x SNXLinux-*.AppImage`) e dê duplo clique para abrir.

### Opção C — Fedora / openSUSE / RHEL (`.rpm`)
1. Baixe `snxlinux-<versao>-1.x86_64.rpm` em **Releases**.
2. Dê duplo clique ou instale com `sudo dnf install ./snxlinux-*.rpm`.

> **Dependência do motor `snx-rs` (1 clique):** se o `snx-rs` / `snxctl` ainda não estiver instalado quando você abrir o app, um banner no topo exibirá o botão **"Instalar snx-rs..."** para baixar/instalar a release oficial (`ancwrd1/snx-rs`) com sua autorização, ou o botão **"Iniciar serviço"** se o serviço `systemd` estiver parado.

> **Regra de segurança:** nunca execute a interface gráfica `snxlinux` como `root`. Os privilégios de rede ficam isolados no daemon `snx-rs`.

---

## 2. Instalação via Código-Fonte (Desenvolvedores / Usuários Avançados)

### Pacotes do Sistema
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

### Clonar e Instalar
```bash
git clone https://github.com/fsconrado/snxlinux.git
cd snxlinux
chmod +x scripts/install_linux.sh
./scripts/install_linux.sh
```

O script cria o ambiente virtual `.venv`, instala as dependências, registra ícones e atalho no menu (`~/.local/share/applications/snxlinux.desktop`) e, se `snx-rs` não estiver instalado, pergunta interativamente se você deseja instalá-lo na hora.

Para gerar localmente os pacotes `.deb` / `AppImage` com PyInstaller:
```bash
./packaging/build_bundle.sh
./packaging/build_deb.sh
```

---

## 3. Modo Simulação (`SNXLINUX_MOCK=1`)

Para testar toda a interface gráfica, troca de layouts, tema claro/escuro, tradução ao vivo nos 10 idiomas, fluxo de MFA/OTP e logs sem precisar do `snx-rs` instalado:

```bash
SNXLINUX_MOCK=1 .venv/bin/python -m snxlinux
```

Também pode ser ativado em **Configurações → Geral**.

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
- **Senha não persistida entre sessões:** certifique-se de que o serviço Secret Service da sua sessão (`gnome-keyring-daemon` ou `kwalletd`) está ativo e desbloqueado.

---

## Contribuindo & Segurança

- Leia o guia de contribuição em [CONTRIBUTING.md](CONTRIBUTING.md) antes de abrir um Pull Request.
- Consulte [SECURITY.md](SECURITY.md) para detalhes da arquitetura de segurança e como reportar vulnerabilidades de forma privada.

---

## Autor, Créditos e Apoio

- **Autor:** **Fabiano Santos Conrado** ([github.com/fsconrado](https://github.com/fsconrado))
- **Apoio opcional:** se o **SNXLinux** ajudou no seu dia a dia e quiser contribuir com o desenvolvimento contínuo (Linux e macOS), contribuições opcionais podem ser enviadas via **Pix (chave aleatória)**:
  - `7cbe5ca4-587c-495e-9121-99c8afa32e4a`

---

## Aviso Legal e Licença

- **Licença:** distribuído sob a [Licença MIT](LICENSE) (`Copyright (c) 2026 Fabiano Santos Conrado`).
- **Isenção de responsabilidade:** o **SNXLinux** é um projeto independente e open-source, sem afiliação, patrocínio ou endosso da **Check Point Software Technologies** ou dos mantenedores do **`snx-rs`**. O uso é de inteira responsabilidade do usuário.

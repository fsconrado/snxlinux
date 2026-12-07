# Política de Segurança — SNXLinux

## Arquitetura de Privilégios e Segredos

O **SNXLinux** foi desenhado seguindo o princípio do menor privilégio:

- **Interface gráfica sem `root`:** o processo Qt (`snxlinux`) recusa iniciar caso `os.geteuid() == 0`. Todo privilégio de rede e criação de interfaces permanece isolado no daemon `systemd` do **`snx-rs`**.
- **Credenciais apenas no Keyring:** senhas de VPN e SMTP não são salvas em `profiles.json`, `settings.json` nem nos arquivos `.conf` do `snx-rs` — ficam armazenadas exclusivamente no Secret Service do sistema (`GNOME Keyring` / `KWallet`) via `keyring`.
- **Permissão restrita de configuração:** os arquivos `.conf` temporários/gerados em `~/.config/snx-rs/` recebem permissão `0600`.
- **Sanitização de logs:** [`LogSanitizer`](snxlinux/core/log_sanitizer.py) remove sequências de escape ANSI e mascara automaticamente senhas e códigos MFA/OTP antes de exibir ou registrar logs.

## Versões Suportadas

| Versão | Suporte de Segurança |
| :--- | :---: |
| `1.4.x` | Sim |
| `< 1.4.0` | Não |

## Como Relatar uma Vulnerabilidade

Por favor, **não** abra uma *Issue* pública contendo detalhes exploráveis, senhas, arquivos `.p12`/`.pem` ou dados sensíveis de infraestrutura.

Em vez disso:
1. Utilize a aba **Security → Report a vulnerability** (*GitHub Security Advisories*) no repositório oficial `https://github.com/fsconrado/snxlinux`.
2. Descreva o cenário, versão do `SNXLinux`, distribuição Linux e passos mínimos para reprodução.

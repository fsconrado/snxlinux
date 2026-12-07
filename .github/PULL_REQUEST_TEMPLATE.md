## O que este Pull Request faz?
Descreva brevemente as alterações realizadas.

## Checklist antes de enviar
- [ ] Todos os testes passam localmente (`QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v`).
- [ ] Nenhuma senha, token, IP pessoal ou dado privado foi incluído no código ou nos testes.
- [ ] A interface permanece funcional e legível nos temas **Escuro Minimalista** e **Claro / Nativo**.
- [ ] A arquitetura de segurança foi mantida (GUI não roda como `root`; credenciais apenas no Keyring; `.conf` com permissão `0600`).

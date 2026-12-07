# Contribuindo com o SNXLinux

Contribuições da comunidade Linux são muito bem-vindas! Toda alteração enviada ao projeto oficial passa obrigatoriamente por revisão do mantenedor via **Pull Request**.

## Fluxo recomendado

1. Faça um **Fork** deste repositório para a sua conta no GitHub.
2. Crie uma branch descritiva a partir de `develop` (ex: `fix/typo-logs` ou `feat/nova-opcao`).
3. Configure o ambiente local:
   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   .venv/bin/python -m pip install --no-build-isolation --no-deps -e .
   ```
4. Faça suas alterações mantendo:
   - Textos, exemplos e testes 100% genéricos (sem dados corporativos ou pessoais).
   - Compatibilidade com os temas **Escuro** e **Claro** ([theme.py](snxlinux/ui/theme.py)).
   - Separação entre núcleo (`snxlinux/core/`) e interface (`snxlinux/ui/`).
5. Execute toda a suíte de testes antes do commit:
   ```bash
   QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
   ```
6. Envie um **Pull Request** apontando para a branch `develop` descrevendo claramente a motivação e os testes executados.

Obrigado por ajudar a manter o **SNXLinux** simples, seguro e acessível no Linux!

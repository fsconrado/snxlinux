"""Sanitização thread-safe de logs (remoção de ANSI e mascaramento de segredos)."""

from __future__ import annotations

import re
import threading
from typing import Optional

_ANSI_ESCAPE_RE = re.compile(
    r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
)


class LogSanitizer:
    """Remove sequências ANSI e mascara senhas/tokens em qualquer texto de log."""

    MASK = "••••••••"

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._secrets: set[str] = set()

    def register_secret(self, secret: Optional[str]) -> None:
        """Registra um segredo (senha, passphrase ou OTP) para mascaramento."""
        if not secret or not secret.strip() or len(secret) < 2:
            return
        with self._lock:
            self._secrets.add(secret)

    def unregister_secret(self, secret: Optional[str]) -> None:
        """Remove um segredo específico do conjunto de mascaramento."""
        if not secret:
            return
        with self._lock:
            self._secrets.discard(secret)

    def clear(self) -> None:
        """Limpa todos os segredos registrados."""
        with self._lock:
            self._secrets.clear()

    def sanitize(self, text: str) -> str:
        """Remove códigos de cor ANSI e substitui segredos ativos pela máscara."""
        if not text:
            return ""

        cleaned = _ANSI_ESCAPE_RE.sub("", text)
        with self._lock:
            # Substitui do maior para o menor para evitar vazamento parcial de prefixos.
            ordered_secrets = sorted(self._secrets, key=len, reverse=True)

        for secret in ordered_secrets:
            if secret in cleaned:
                cleaned = cleaned.replace(secret, self.MASK)

        return cleaned

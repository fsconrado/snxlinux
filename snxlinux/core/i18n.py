"""Motor de internacionalização (10 idiomas), detecção de idioma do sistema e tradução em tempo real."""

from __future__ import annotations

import locale
import os
from typing import TYPE_CHECKING, Any, Callable, Mapping, Optional

from snxlinux.core.translations import LANGUAGE_NAMES, SUPPORTED_LANGUAGES, TRANSLATIONS

if TYPE_CHECKING:
    from snxlinux.core.models import ConnectionState

__all__ = [
    "LANGUAGE_NAMES",
    "SUPPORTED_LANGUAGES",
    "TRANSLATIONS",
    "detect_system_language",
    "get_language",
    "normalize_language",
    "set_language",
    "t",
    "translate_status",
]

_DEFAULT_FALLBACK_LANGUAGE = "en"
_active_language: str = _DEFAULT_FALLBACK_LANGUAGE


def normalize_language(code: Optional[str]) -> Optional[str]:
    """Normaliza códigos como `pt_BR.UTF-8`, `en_US`, `zh_CN` para uma das 10 chaves."""
    if not code:
        return None
    raw = str(code).strip()
    if not raw:
        return None
    # Remove encoding/modifier suffixes (e.g. .UTF-8, @euro) and take first entry in LANGUAGE lists
    raw = raw.split(":", 1)[0].split(".", 1)[0].split("@", 1)[0].strip()
    if not raw:
        return None

    lowered = raw.replace("_", "-").lower()
    if lowered in ("c", "posix"):
        return None

    if lowered in ("pt-br", "pt"):
        return "pt-BR"
    if lowered.startswith("pt-"):
        return "pt-BR"

    primary = lowered.split("-", 1)[0]
    if primary in ("en", "es", "fr", "it", "de", "nl", "ru", "zh", "ja"):
        return primary
    return None


def detect_system_language(
    env: Optional[Mapping[str, str]] = None,
    locale_getter: Optional[Callable[[], Optional[str]]] = None,
) -> str:
    """Detecta o idioma do sistema operacional na 1ª execução; fallback seguro para Inglês."""
    source_env = os.environ if env is None else env
    candidates: list[Optional[str]] = [
        source_env.get("LC_ALL"),
        source_env.get("LC_MESSAGES"),
        source_env.get("LANG"),
    ]
    language_list = source_env.get("LANGUAGE")
    if language_list:
        candidates.extend(language_list.split(":"))

    if locale_getter is not None:
        candidates.append(locale_getter())
    else:
        try:
            loc_code, _encoding = locale.getlocale()
            candidates.append(loc_code)
        except (ValueError, TypeError):
            pass

    for candidate in candidates:
        normalized = normalize_language(candidate)
        if normalized is not None:
            return normalized
    return _DEFAULT_FALLBACK_LANGUAGE


def get_language() -> str:
    """Retorna o código de idioma ativo no momento."""
    return _active_language


def set_language(code: Optional[str]) -> str:
    """Define o idioma ativo dentre os 10 suportados e retorna o código aplicado."""
    global _active_language
    normalized = normalize_language(code)
    _active_language = normalized if normalized is not None else _DEFAULT_FALLBACK_LANGUAGE
    return _active_language


def t(key: str, **kwargs: Any) -> str:
    """Traduz `key` para o idioma ativo (fallback: `en` -> `pt-BR` -> própria chave)."""
    lang_map = TRANSLATIONS.get(_active_language) or {}
    template = lang_map.get(key)
    if template is None:
        template = TRANSLATIONS["en"].get(key)
    if template is None:
        template = TRANSLATIONS["pt-BR"].get(key, key)
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return template
    return template


def translate_status(state: "ConnectionState", *, detailed: bool = False) -> str:
    """Retorna o rótulo traduzido ao vivo para `ConnectionState` no idioma atual."""
    from snxlinux.core.models import ConnectionStatus

    status = state.status
    if status == ConnectionStatus.DISCONNECTED:
        return t("status.disconnected")
    if status == ConnectionStatus.CONNECTING:
        return t("status.connecting_gateway") if detailed else t("status.connecting")
    if status == ConnectionStatus.AWAITING_MFA:
        return t("status.awaiting_mfa")
    if status == ConnectionStatus.CONNECTED:
        return t("status.connected")
    if status == ConnectionStatus.DEGRADED:
        return t("status.connected_degraded") if detailed else t("status.degraded")
    if status == ConnectionStatus.RECONNECTING:
        if state.max_reconnect_attempts > 0:
            return t(
                "status.reconnecting_of",
                attempt=state.reconnect_attempt,
                max_attempts=state.max_reconnect_attempts,
            )
        return t("status.reconnecting_attempt", attempt=state.reconnect_attempt)
    if status == ConnectionStatus.DISCONNECTING:
        return t("status.disconnecting")
    if status == ConnectionStatus.ERROR:
        return t("status.error")
    return state.status_message or t("status.disconnected")

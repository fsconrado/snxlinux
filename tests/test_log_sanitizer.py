"""Testes unitários do LogSanitizer (mascaramento de segredos e remoção de ANSI)."""

from __future__ import annotations

from snxlinux.core.log_sanitizer import LogSanitizer


def test_masks_multiple_secrets() -> None:
    sanitizer = LogSanitizer()
    sanitizer.register_secret("SenhaSuperSecreta123!")
    sanitizer.register_secret("998877")

    raw = "Autenticando com senha=SenhaSuperSecreta123! e token=998877 no gateway"
    cleaned = sanitizer.sanitize(raw)

    assert "SenhaSuperSecreta123!" not in cleaned
    assert "998877" not in cleaned
    assert cleaned.count(LogSanitizer.MASK) == 2
    assert (
        cleaned
        == f"Autenticando com senha={LogSanitizer.MASK} e token={LogSanitizer.MASK} no gateway"
    )


def test_masks_overlapping_secrets_longest_first() -> None:
    sanitizer = LogSanitizer()
    sanitizer.register_secret("abc")
    sanitizer.register_secret("abcdef123")

    cleaned = sanitizer.sanitize("secret=abcdef123")
    assert cleaned == f"secret={LogSanitizer.MASK}"
    assert "def123" not in cleaned


def test_strips_ansi_sequences_and_masks_secret() -> None:
    sanitizer = LogSanitizer()
    sanitizer.register_secret("MyOTP9911")

    raw = "\x1b[32m[INFO]\x1b[0m Enviando \x1b[1;33mMyOTP9911\x1b[0m\x1b[2K"
    cleaned = sanitizer.sanitize(raw)

    assert "\x1b" not in cleaned
    assert "MyOTP9911" not in cleaned
    assert cleaned == f"[INFO] Enviando {LogSanitizer.MASK}"


def test_unregister_clear_and_ignore_invalid_secrets() -> None:
    sanitizer = LogSanitizer()
    sanitizer.register_secret(None)
    sanitizer.register_secret("")
    sanitizer.register_secret("   ")
    sanitizer.register_secret("a")
    sanitizer.register_secret("tok123")

    assert sanitizer.sanitize("a tok123") == f"a {LogSanitizer.MASK}"

    sanitizer.unregister_secret("tok123")
    assert sanitizer.sanitize("tok123") == "tok123"

    sanitizer.register_secret("pass1")
    sanitizer.register_secret("pass2")
    sanitizer.clear()
    assert sanitizer.sanitize("pass1 pass2") == "pass1 pass2"

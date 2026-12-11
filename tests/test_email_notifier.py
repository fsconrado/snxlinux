"""Testes da notificação por e-mail SMTP ao atribuir IP VPN."""

from __future__ import annotations

import asyncio
import os
import smtplib
from pathlib import Path
from typing import Optional

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from snxlinux.core.backend import MockVPNBackend
from snxlinux.core.config_generator import SnxConfigGenerator
from snxlinux.core.credential_store import InMemoryCredentialStore
from snxlinux.core.email_notifier import EmailNotifier
from snxlinux.core.log_sanitizer import LogSanitizer
from snxlinux.core.models import ActiveSessionInfo, AppSettings, ConnectionStatus
from snxlinux.core.profile_repository import ProfileRepository, SettingsRepository
from snxlinux.core.vpn_store import VPNStore
from snxlinux.ui.settings_dialog import SettingsDialog


class _DummySMTP:
    sent_messages: list[tuple[str, int, bool, Optional[str], object]] = []

    def __init__(self, host: str, port: int, timeout: float = 15.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.tls_started = False
        self.logged_in_pwd: Optional[str] = None

    def __enter__(self) -> _DummySMTP:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def ehlo(self) -> None:
        return None

    def starttls(self) -> None:
        self.tls_started = True

    def login(self, _user: str, password: str) -> None:
        self.logged_in_pwd = password

    def send_message(self, msg: object) -> None:
        _DummySMTP.sent_messages.append(
            (self.host, self.port, self.tls_started, self.logged_in_pwd, msg)
        )


async def test_email_notifier_starttls_and_ssl(monkeypatch) -> None:
    _DummySMTP.sent_messages.clear()
    monkeypatch.setattr(smtplib, "SMTP", _DummySMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", _DummySMTP)

    notifier = EmailNotifier()
    session = ActiveSessionInfo(
        profile_id=__import__("uuid").uuid4(),
        profile_name="Empresa",
        gateway_address="vpn.empresa.com.br",
        assigned_ip="10.200.0.42",
        interface_name="snx-xfrm",
    )

    cfg_tls = AppSettings(
        email_notify_on_ip=True,
        email_recipient="destino@empresa.com",
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_use_tls=True,
        smtp_username="bot@gmail.com",
    )
    await notifier.send_ip_assigned_email(cfg_tls, "app-pass-123", session)

    assert len(_DummySMTP.sent_messages) == 1
    host, port, tls_started, pwd, msg = _DummySMTP.sent_messages[0]
    assert host == "smtp.gmail.com"
    assert port == 587
    assert tls_started is True
    assert pwd == "app-pass-123"
    assert msg["To"] == "destino@empresa.com"
    assert msg["From"] == "bot@gmail.com"
    assert "10.200.0.42" in msg["Subject"]
    assert "10.200.0.42" in msg.get_content()

    # Porta 465 usa SMTP_SSL sem starttls
    cfg_ssl = AppSettings(
        email_notify_on_ip=True,
        email_recipient="destino@empresa.com",
        smtp_host="smtp.gmail.com",
        smtp_port=465,
        smtp_use_tls=True,
        smtp_username="bot@gmail.com",
    )
    await notifier.send_test_email(cfg_ssl, "app-pass-123")
    assert len(_DummySMTP.sent_messages) == 2
    assert _DummySMTP.sent_messages[1][1] == 465
    assert _DummySMTP.sent_messages[1][2] is False


async def test_vpn_store_sends_ip_email_once_and_keeps_password_out_of_json(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _DummySMTP.sent_messages.clear()
    monkeypatch.setattr(smtplib, "SMTP", _DummySMTP)

    sanitizer = LogSanitizer()
    creds = InMemoryCredentialStore()
    settings_path = tmp_path / "settings.json"
    store = VPNStore(
        profile_repo=ProfileRepository(tmp_path / "profiles.json"),
        settings_repo=SettingsRepository(settings_path),
        credential_store=creds,
        log_sanitizer=sanitizer,
        backend=MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01),
        config_generator=SnxConfigGenerator(tmp_path / "snx-rs"),
        autostart_dir=tmp_path / "autostart",
    )

    cfg = AppSettings(
        mock_mode=True,
        email_notify_on_ip=True,
        email_recipient="alerta@empresa.com",
        smtp_host="smtp.empresa.com",
        smtp_port=587,
        smtp_use_tls=True,
        smtp_username="remetente@empresa.com",
    )
    await store.save_settings(cfg, smtp_password="SenhaSMTPUltraSecreta")

    # Senha SMTP não pode estar em settings.json e deve estar no Keyring
    raw_settings = settings_path.read_text(encoding="utf-8")
    assert "SenhaSMTPUltraSecreta" not in raw_settings
    assert creds.get_smtp_password() == "SenhaSMTPUltraSecreta"

    profile = store.create_profile("Empresa", "vpn.empresa.com.br")
    await store.connect(profile.id)
    assert store.state.status == ConnectionStatus.CONNECTED
    assert store.state.session is not None

    # Aguarda task assíncrona de e-mail concluir
    await asyncio.sleep(0.05)
    assert len(_DummySMTP.sent_messages) == 1
    assert "10.240.12.42" in _DummySMTP.sent_messages[0][4].get_content()

    # Ticks repetidos do monitor na mesma sessão não reenviam e-mail duplicado
    await store.monitor.check_once(profile, store.state.session)
    await asyncio.sleep(0.03)
    assert len(_DummySMTP.sent_messages) == 1

    await store.disconnect()


async def test_smtp_failure_does_not_break_vpn_connection(
    tmp_path: Path,
    monkeypatch,
) -> None:
    def failing_smtp(*_args, **_kwargs):
        raise smtplib.SMTPAuthenticationError(535, b"Invalid credentials")

    monkeypatch.setattr(smtplib, "SMTP", failing_smtp)

    sanitizer = LogSanitizer()
    store = VPNStore(
        profile_repo=ProfileRepository(tmp_path / "profiles.json"),
        settings_repo=SettingsRepository(tmp_path / "settings.json"),
        credential_store=InMemoryCredentialStore(),
        log_sanitizer=sanitizer,
        backend=MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01),
        config_generator=SnxConfigGenerator(tmp_path / "snx-rs"),
        autostart_dir=tmp_path / "autostart",
    )
    await store.save_settings(
        AppSettings(
            mock_mode=True,
            email_notify_on_ip=True,
            email_recipient="alerta@empresa.com",
            smtp_host="smtp.empresa.com",
            smtp_port=587,
            smtp_username="remetente@empresa.com",
        ),
        smtp_password="bad",
    )

    profile = store.create_profile("Corp", "vpn.corp.local")
    await store.connect(profile.id)
    await asyncio.sleep(0.05)

    assert store.state.status == ConnectionStatus.CONNECTED
    assert any("Falha ao enviar e-mail com IP" in entry.message for entry in store.logs)
    await store.disconnect()


def test_settings_dialog_email_fields() -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None

    cfg = AppSettings(
        email_notify_on_ip=True,
        email_recipient="dest@exemplo.com",
        smtp_host="smtp.exemplo.com",
        smtp_port=587,
        smtp_use_tls=True,
        smtp_username="bot@exemplo.com",
    )
    dlg = SettingsDialog(
        settings=cfg,
        on_test_snxctl=lambda _p, _cb: None,
        saved_smtp_password="secret-app-password",
    )
    res = dlg.result_settings()
    assert res.email_notify_on_ip is True
    assert res.email_recipient == "dest@exemplo.com"
    assert res.smtp_host == "smtp.exemplo.com"
    assert res.smtp_port == 587
    assert res.smtp_username == "bot@exemplo.com"
    assert dlg.smtp_password() == "secret-app-password"
    dlg.close()

    about_dlg = SettingsDialog(
        settings=cfg,
        on_test_snxctl=lambda _p, _cb: None,
        initial_tab=SettingsDialog.TAB_ABOUT,
    )
    assert about_dlg.tab_widget.currentIndex() == SettingsDialog.TAB_ABOUT
    about_text = " ".join(lbl.text() for lbl in about_dlg.findChildren(type(about_dlg.donation_label)))
    assert "Fabiano Santos Conrado" in about_text
    assert "github.com/fsconrado/snxlinux" in about_text
    assert about_dlg.pix_key_edit.text() == "7cbe5ca4-587c-495e-9121-99c8afa32e4a"
    about_dlg.close()

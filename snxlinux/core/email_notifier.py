"""Envio assíncrono de notificações por e-mail via SMTP quando um IP VPN é atribuído."""

from __future__ import annotations

import asyncio
import smtplib
import socket
from datetime import datetime
from email.message import EmailMessage
from typing import Optional

from snxlinux.core.models import ActiveSessionInfo, AppSettings


class EmailNotifier:
    """Envia e-mails SMTP usando credenciais do usuário armazenadas no Keyring."""

    def __init__(self, timeout_seconds: float = 15.0) -> None:
        self._timeout = timeout_seconds

    @staticmethod
    def validate_settings(settings: AppSettings) -> None:
        if not settings.smtp_host.strip():
            raise ValueError("Informe o servidor SMTP (ex.: smtp.gmail.com).")
        if not settings.email_recipient.strip():
            raise ValueError("Informe o e-mail de destino.")
        if not settings.smtp_username.strip():
            raise ValueError("Informe o e-mail/usuário remetente SMTP.")

    def _send_sync(
        self,
        settings: AppSettings,
        smtp_password: Optional[str],
        subject: str,
        body: str,
    ) -> None:
        self.validate_settings(settings)

        sender = settings.smtp_username.strip()
        recipient = settings.email_recipient.strip()
        host = settings.smtp_host.strip()
        port = int(settings.smtp_port)

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = recipient
        msg.set_content(body)

        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=self._timeout) as server:
                if smtp_password:
                    server.login(sender, smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=self._timeout) as server:
                server.ehlo()
                if settings.smtp_use_tls:
                    server.starttls()
                    server.ehlo()
                if smtp_password:
                    server.login(sender, smtp_password)
                server.send_message(msg)

    async def send_ip_assigned_email(
        self,
        settings: AppSettings,
        smtp_password: Optional[str],
        session: ActiveSessionInfo,
    ) -> None:
        """Envia e-mail notificando o IP atribuído à sessão VPN ativa."""
        ip = session.assigned_ip or "Não informado"
        local_time = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        hostname = socket.gethostname()
        subject = f"[SNXLinux] VPN Conectada — {session.profile_name} (IP: {ip})"
        body = (
            "Conexão VPN estabelecida no SNXLinux.\n\n"
            f"Perfil: {session.profile_name}\n"
            f"Gateway: {session.gateway_address}\n"
            f"IP Atribuído: {ip}\n"
            f"Interface: {session.interface_name or '—'}\n"
            f"Máquina: {hostname}\n"
            f"Data/Hora: {local_time}\n"
        )
        await asyncio.to_thread(self._send_sync, settings, smtp_password, subject, body)

    async def send_test_email(
        self,
        settings: AppSettings,
        smtp_password: Optional[str],
    ) -> None:
        """Envia um e-mail de teste para validar as credenciais SMTP."""
        local_time = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        hostname = socket.gethostname()
        subject = "[SNXLinux] Teste de notificação por e-mail"
        body = (
            "Este é um e-mail de teste enviado pelo SNXLinux.\n\n"
            f"Máquina: {hostname}\n"
            f"Data/Hora: {local_time}\n"
            "Se você recebeu esta mensagem, o envio automático de IP está configurado corretamente.\n"
        )
        await asyncio.to_thread(self._send_sync, settings, smtp_password, subject, body)

"""Armazenamento seguro de credenciais usando Secret Service nativo via `keyring`."""

from __future__ import annotations

from typing import Optional, Protocol
from uuid import UUID

import keyring
from keyring.errors import KeyringError, PasswordDeleteError


class CredentialStoreProtocol(Protocol):
    """Contrato para armazenamento seguro de senhas de perfis e SMTP."""

    def get_password(self, profile_id: UUID) -> Optional[str]:
        ...

    def set_password(self, profile_id: UUID, password: str) -> None:
        ...

    def delete_password(self, profile_id: UUID) -> None:
        ...

    def get_smtp_password(self) -> Optional[str]:
        ...

    def set_smtp_password(self, password: str) -> None:
        ...

    def delete_smtp_password(self) -> None:
        ...


class KeyringCredentialStore:
    """Integração com GNOME Keyring / KWallet via biblioteca `keyring`."""

    def __init__(self, service_name: str = "snxlinux") -> None:
        self.service_name = service_name
        self.last_error: Optional[str] = None

    @staticmethod
    def _account_key(profile_id: UUID) -> str:
        return f"profile:{profile_id}"

    def get_password(self, profile_id: UUID) -> Optional[str]:
        try:
            password = keyring.get_password(self.service_name, self._account_key(profile_id))
            self.last_error = None
            return password
        except KeyringError as exc:
            self.last_error = str(exc)
            return None

    def set_password(self, profile_id: UUID, password: str) -> None:
        try:
            keyring.set_password(self.service_name, self._account_key(profile_id), password)
            self.last_error = None
        except KeyringError as exc:
            self.last_error = str(exc)
            raise RuntimeError(
                f"Falha ao salvar credencial no Secret Service (Keyring): {exc}"
            ) from exc

    def delete_password(self, profile_id: UUID) -> None:
        try:
            keyring.delete_password(self.service_name, self._account_key(profile_id))
            self.last_error = None
        except PasswordDeleteError:
            self.last_error = None
        except KeyringError as exc:
            self.last_error = str(exc)

    def get_smtp_password(self) -> Optional[str]:
        try:
            password = keyring.get_password(self.service_name, "smtp:default")
            self.last_error = None
            return password
        except KeyringError as exc:
            self.last_error = str(exc)
            return None

    def set_smtp_password(self, password: str) -> None:
        try:
            keyring.set_password(self.service_name, "smtp:default", password)
            self.last_error = None
        except KeyringError as exc:
            self.last_error = str(exc)
            raise RuntimeError(
                f"Falha ao salvar senha SMTP no Secret Service (Keyring): {exc}"
            ) from exc

    def delete_smtp_password(self) -> None:
        try:
            keyring.delete_password(self.service_name, "smtp:default")
            self.last_error = None
        except PasswordDeleteError:
            self.last_error = None
        except KeyringError as exc:
            self.last_error = str(exc)


class InMemoryCredentialStore:
    """Armazenamento em memória isolado para testes automatizados."""

    def __init__(self) -> None:
        self._secrets: dict[UUID, str] = {}
        self._smtp_password: Optional[str] = None

    def get_password(self, profile_id: UUID) -> Optional[str]:
        return self._secrets.get(profile_id)

    def set_password(self, profile_id: UUID, password: str) -> None:
        self._secrets[profile_id] = password

    def delete_password(self, profile_id: UUID) -> None:
        self._secrets.pop(profile_id, None)

    def get_smtp_password(self) -> Optional[str]:
        return self._smtp_password

    def set_smtp_password(self, password: str) -> None:
        self._smtp_password = password

    def delete_smtp_password(self) -> None:
        self._smtp_password = None

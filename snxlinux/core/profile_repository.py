"""Persistência JSON para perfis VPN e configurações globais (sem senhas)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

from snxlinux.core.models import AppSettings, VPNProfile


def _atomic_write_json(path: Path, payload: Any) -> None:
    """Grava JSON de forma atômica com permissão 0600."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


class ProfileRepository:
    """Repositório CRUD de perfis VPN em `~/.config/snxlinux/profiles.json`."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or (Path.home() / ".config" / "snxlinux" / "profiles.json")

    def load_all(self) -> list[VPNProfile]:
        """Carrega todos os perfis com desserialização retrocompatível."""
        if not self.path.exists():
            return []

        with self.path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)

        if isinstance(raw, dict):
            raw_profiles = raw.get("profiles", [])
        elif isinstance(raw, list):
            raw_profiles = raw
        else:
            raw_profiles = []

        profiles: list[VPNProfile] = []
        for item in raw_profiles:
            if isinstance(item, dict):
                profiles.append(VPNProfile.from_dict(item))
        return profiles

    def save_all(self, profiles: list[VPNProfile]) -> None:
        """Persiste todos os perfis garantindo ausência total de senhas."""
        payload = {
            "version": 1,
            "profiles": [profile.to_dict() for profile in profiles],
        }
        _atomic_write_json(self.path, payload)

    def get(self, profile_id: UUID) -> Optional[VPNProfile]:
        """Busca um perfil por UUID."""
        for profile in self.load_all():
            if profile.id == profile_id:
                return profile
        return None

    def upsert(self, profile: VPNProfile) -> VPNProfile:
        """Insere ou atualiza um perfil e persiste no JSON."""
        profiles = self.load_all()
        for idx, existing in enumerate(profiles):
            if existing.id == profile.id:
                profiles[idx] = profile
                self.save_all(profiles)
                return profile
        profiles.append(profile)
        self.save_all(profiles)
        return profile

    def delete(self, profile_id: UUID) -> bool:
        """Remove um perfil pelo UUID. Retorna True se havia registro."""
        profiles = self.load_all()
        remaining = [profile for profile in profiles if profile.id != profile_id]
        if len(remaining) == len(profiles):
            return False
        self.save_all(remaining)
        return True


class SettingsRepository:
    """Repositório JSON de configurações globais em `~/.config/snxlinux/settings.json`."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or (Path.home() / ".config" / "snxlinux" / "settings.json")

    def load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings()
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return AppSettings()
        if isinstance(raw, dict):
            return AppSettings.from_dict(raw)
        return AppSettings()

    def save(self, settings: AppSettings) -> None:
        _atomic_write_json(self.path, settings.to_dict())

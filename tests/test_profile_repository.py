"""Testes unitários do ProfileRepository e retrocompatibilidade JSON."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from uuid import uuid4

from snxlinux.core.models import (
    AppSettings,
    AuthMethod,
    IKEVersion,
    IPsecTransportType,
    TransportMode,
    UILayoutMode,
    UITheme,
    VPNProfile,
)
from snxlinux.core.profile_repository import ProfileRepository, SettingsRepository


def test_profile_repository_crud_and_no_password_saved(tmp_path: Path) -> None:
    repo_path = tmp_path / "profiles.json"
    repo = ProfileRepository(repo_path)

    p1 = VPNProfile(
        name="Matriz",
        server_address="vpn.matriz.com",
        port=8443,
        username="conrado",
        login_type="vpn_corp",
        auth_method=AuthMethod.PASSWORD_WITH_OTP,
        transport=TransportMode.IPSEC,
        ike_version=IKEVersion.V2,
        ignore_server_cert=True,
        health_check_host="10.10.0.1",
        health_check_port=8080,
        extra_arguments=["--debug"],
    )
    p2 = VPNProfile(name="Filial", server_address="vpn.filial.com")

    repo.upsert(p1)
    repo.upsert(p2)

    loaded = repo.load_all()
    assert len(loaded) == 2
    assert loaded[0].id == p1.id
    assert loaded[0].port == 8443
    assert loaded[0].ike_version == IKEVersion.V2
    assert loaded[0].ignore_server_cert is True
    assert loaded[0].extra_arguments == ["--debug"]

    # Atualiza p1
    p1.name = "Matriz Atualizada"
    repo.upsert(p1)
    fetched = repo.get(p1.id)
    assert fetched is not None
    assert fetched.name == "Matriz Atualizada"

    # Garante ausência de chaves de senha no JSON e permissão 0600
    raw_text = repo_path.read_text(encoding="utf-8")
    parsed_json = json.loads(raw_text)
    for item in parsed_json["profiles"]:
        assert "password" not in item
        assert "passphrase" not in item
        assert "otp" not in item
        assert "secret" not in item
    mode = stat.S_IMODE(repo_path.stat().st_mode)
    assert mode == 0o600

    # Delete
    assert repo.delete(p1.id) is True
    assert repo.delete(p1.id) is False
    remaining = repo.load_all()
    assert len(remaining) == 1
    assert remaining[0].id == p2.id


def test_backward_compatible_deserialization(tmp_path: Path) -> None:
    repo_path = tmp_path / "profiles.json"
    legacy_id = str(uuid4())
    # Formato antigo minimalista (lista na raiz, campos faltantes, chave extra `password`, enum inválido)
    legacy_payload = [
        {
            "id": legacy_id,
            "name": "Legado",
            "server_address": "legacy.vpn.local",
            "password": "nunca-deveria-existir",
            "auth_method": "metodo_desconhecido",
            "unknown_field": 123,
        }
    ]
    repo_path.write_text(json.dumps(legacy_payload), encoding="utf-8")

    repo = ProfileRepository(repo_path)
    profiles = repo.load_all()

    assert len(profiles) == 1
    prof = profiles[0]
    assert str(prof.id) == legacy_id
    assert prof.name == "Legado"
    assert prof.server_address == "legacy.vpn.local"
    assert prof.port == 443
    assert prof.auth_method == AuthMethod.AUTO
    assert prof.transport == TransportMode.AUTO
    assert prof.ike_version == IKEVersion.AUTO
    assert prof.save_credentials_in_keyring is True
    assert prof.ike_persist is False
    assert prof.auto_reconnect is True
    assert prof.mtu == 1350
    assert prof.additional_routes == []
    assert prof.ipsec_transport_type == IPsecTransportType.AUTO
    assert prof.set_routing_domains is True
    assert prof.default_route is False
    assert prof.disable_ipv6 is False

    # Roundtrip com mtu=None ("Auto") e rotas adicionais
    p_auto_mtu = VPNProfile(
        name="AutoMTU",
        server_address="vpn.exemplo.local",
        mtu=None,
        additional_routes=["10.0.0.10"],
        ipsec_transport_type=IPsecTransportType.TCPT,
        default_route=True,
        disable_ipv6=True,
    )
    repo.upsert(p_auto_mtu)
    reloaded_auto = repo.get(p_auto_mtu.id)
    assert reloaded_auto is not None
    assert reloaded_auto.mtu is None
    assert reloaded_auto.additional_routes == ["10.0.0.10"]
    assert reloaded_auto.ipsec_transport_type == IPsecTransportType.TCPT
    assert reloaded_auto.default_route is True
    assert reloaded_auto.disable_ipv6 is True


def test_settings_repository_roundtrip(tmp_path: Path) -> None:
    from snxlinux.core.i18n import SUPPORTED_LANGUAGES, detect_system_language

    settings_path = tmp_path / "settings.json"
    repo = SettingsRepository(settings_path)

    default_cfg = repo.load()
    assert default_cfg.monitor_interval_seconds == 5
    assert default_cfg.mock_mode is False
    assert default_cfg.ui_layout == UILayoutMode.HERO_RING
    assert default_cfg.ui_theme == UITheme.DARK
    assert default_cfg.security_monitor_enabled is False
    assert default_cfg.security_check_interval_hours == 24
    assert default_cfg.ignored_security_alerts == []
    assert default_cfg.language in SUPPORTED_LANGUAGES

    # Retrocompatibilidade com JSON legado (sem campos novos, valores inválidos e alias antigo)
    settings_path.write_text(
        json.dumps(
            {
                "monitor_interval_seconds": 3,
                "ui_layout": "invalido_antigo",
                "ui_theme": "desconhecido",
                "language": "xx",
                "security_check_interval_hours": 999,
            }
        ),
        encoding="utf-8",
    )
    legacy_loaded = repo.load()
    assert legacy_loaded.monitor_interval_seconds == 3
    assert legacy_loaded.ui_layout == UILayoutMode.HERO_RING
    assert legacy_loaded.ui_theme == UITheme.DARK
    assert legacy_loaded.language == detect_system_language()
    assert legacy_loaded.security_monitor_enabled is False
    assert legacy_loaded.security_check_interval_hours == 24
    assert legacy_loaded.ignored_security_alerts == []

    settings_path.write_text(
        json.dumps({"ui_layout": "openvpn_cards"}),
        encoding="utf-8",
    )
    assert repo.load().ui_layout == UILayoutMode.CARDS

    for mode in UILayoutMode:
        for theme in UITheme:
            cfg = AppSettings(
                custom_snxctl_path="/opt/snx/snxctl",
                mock_mode=True,
                monitor_interval_seconds=10,
                disconnect_on_quit=False,
                desktop_notifications=False,
                autostart=True,
                ui_layout=mode,
                ui_theme=theme,
                language="fr",
                security_monitor_enabled=True,
                security_check_interval_hours=168,
                ignored_security_alerts=["GHSA-1", "GHSA-2"],
            )
            repo.save(cfg)
            loaded = repo.load()
            assert loaded == cfg
            assert isinstance(loaded.ui_layout, UILayoutMode)
            assert isinstance(loaded.ui_theme, UITheme)

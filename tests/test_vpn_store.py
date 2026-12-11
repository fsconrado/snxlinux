"""Testes da máquina de estados completa do VPNStore com MockVPNBackend."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from snxlinux.core.backend import MockVPNBackend
from snxlinux.core.config_generator import SnxConfigGenerator
from snxlinux.core.credential_store import InMemoryCredentialStore
from snxlinux.core.log_sanitizer import LogSanitizer
from snxlinux.core.models import (
    AuthMethod,
    ConnectionState,
    ConnectionStatus,
    LogLevel,
)
from snxlinux.core.network_inspector import NetworkInterfaceInspector
from snxlinux.core.profile_repository import ProfileRepository, SettingsRepository
from snxlinux.core.vpn_store import VPNStore


def _build_test_store(
    tmp_path: Path,
    tcp_checker=None,
) -> tuple[VPNStore, MockVPNBackend, InMemoryCredentialStore]:
    sanitizer = LogSanitizer()
    backend = MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01)
    cred_store = InMemoryCredentialStore()

    async def default_tcp_ok(_host: str, _port: int, _timeout: float) -> Optional[float]:
        return 12.4

    store = VPNStore(
        profile_repo=ProfileRepository(tmp_path / "profiles.json"),
        settings_repo=SettingsRepository(tmp_path / "settings.json"),
        credential_store=cred_store,
        log_sanitizer=sanitizer,
        backend=backend,
        network_inspector=NetworkInterfaceInspector(),
        tcp_checker=tcp_checker or default_tcp_ok,
        config_generator=SnxConfigGenerator(tmp_path / "snx-rs"),
        autostart_dir=tmp_path / "autostart",
    )
    return store, backend, cred_store


async def test_connect_and_disconnect_state_transitions(tmp_path: Path) -> None:
    store, _backend, _creds = _build_test_store(tmp_path)
    statuses: list[ConnectionStatus] = []
    store.add_listener(
        lambda evt, payload: statuses.append(payload.status)
        if evt == "state_changed" and isinstance(payload, ConnectionState)
        else None
    )

    profile = store.create_profile("Corp", "vpn.corp.local")
    profile.username = "alice"
    store.update_profile(profile, password="MySecretPassword")

    await store.connect(profile.id)
    assert store.state.status == ConnectionStatus.CONNECTED
    assert store.state.session is not None
    assert store.state.session.assigned_ip == "10.240.12.42"
    assert store.state.session.interface_name == "tunsnx0"

    await store.disconnect()
    assert store.state.status == ConnectionStatus.DISCONNECTED
    deduped = [s for idx, s in enumerate(statuses) if idx == 0 or s != statuses[idx - 1]]
    assert deduped == [
        ConnectionStatus.CONNECTING,
        ConnectionStatus.CONNECTED,
        ConnectionStatus.DISCONNECTING,
        ConnectionStatus.DISCONNECTED,
    ]


async def test_mfa_flow_and_secret_sanitization(tmp_path: Path) -> None:
    store, _backend, _creds = _build_test_store(tmp_path)
    profile = store.create_profile("MFA Corp", "vpn.mfa.local")
    profile.username = "bob"
    profile.auth_method = AuthMethod.PASSWORD_WITH_OTP
    store.update_profile(profile, password="SuperSecret123")

    connect_task = asyncio.create_task(store.connect(profile.id))

    for _ in range(50):
        if store.state.status == ConnectionStatus.AWAITING_MFA:
            break
        await asyncio.sleep(0.01)

    assert store.state.status == ConnectionStatus.AWAITING_MFA
    store.submit_mfa("789456")
    await connect_task

    assert store.state.status == ConnectionStatus.CONNECTED
    all_logs = "\n".join(entry.message for entry in store.logs)
    assert "789456" not in all_logs
    assert "SuperSecret123" not in all_logs
    assert LogSanitizer.MASK in all_logs

    await store.disconnect()


async def test_mfa_cancel_transitions_to_error_or_disconnected(tmp_path: Path) -> None:
    store, _backend, _creds = _build_test_store(tmp_path)
    profile = store.create_profile("MFA Cancel", "vpn.mfa.local")
    profile.auth_method = AuthMethod.PASSWORD_WITH_OTP
    store.update_profile(profile, password="pass")

    connect_task = asyncio.create_task(store.connect(profile.id))
    for _ in range(50):
        if store.state.status == ConnectionStatus.AWAITING_MFA:
            break
        await asyncio.sleep(0.01)

    assert store.state.status == ConnectionStatus.AWAITING_MFA
    store.cancel_mfa()
    await connect_task

    assert store.state.status == ConnectionStatus.ERROR
    assert store.state.error is not None
    assert store.state.error.code == "cancelled"


async def test_auth_error_cert_error_and_delete_removes_keyring(tmp_path: Path) -> None:
    store, _backend, cred_store = _build_test_store(tmp_path)
    profile = store.create_profile("Corp", "vpn.corp.local")
    store.update_profile(profile, password="wrong")

    await store.connect(profile.id)
    assert store.state.status == ConnectionStatus.ERROR
    assert store.state.error is not None
    assert store.state.error.code == "auth_failed"

    # Erro de certificado quando badcert está no endereço e ignore_server_cert=False
    profile.server_address = "badcert.vpn.local"
    store.update_profile(profile, password="goodpassword")
    await store.connect(profile.id)
    assert store.state.status == ConnectionStatus.ERROR
    assert store.state.error is not None
    assert store.state.error.code == "certificate_error"

    # Verifica que deletar perfil remove também o segredo do Keyring
    assert cred_store.get_password(profile.id) == "goodpassword"
    await store.delete_profile(profile.id)
    assert cred_store.get_password(profile.id) is None
    assert store.get_profile(profile.id) is None


async def test_inspect_gateway_autofills_login_type(tmp_path: Path) -> None:
    store, _backend, _creds = _build_test_store(tmp_path)
    profile = store.create_profile("Auto", "vpn.corp.local")
    assert profile.login_type is None

    result = await store.inspect_gateway(profile.id)
    assert result.success is True
    assert result.suggested_login_type == "vpn_corp_users"

    updated = store.get_profile(profile.id)
    assert updated is not None
    assert updated.login_type == "vpn_corp_users"


async def test_three_layer_monitor_degraded_and_auto_reconnect(tmp_path: Path) -> None:
    hc_online = False

    async def toggle_tcp_checker(_host: str, _port: int, _timeout: float) -> Optional[float]:
        return 15.0 if hc_online else None

    store, backend, _creds = _build_test_store(tmp_path, tcp_checker=toggle_tcp_checker)
    profile = store.create_profile("HC Corp", "vpn.corp.local")
    profile.health_check_host = "10.0.0.5"
    profile.auto_reconnect = True
    store.update_profile(profile, password="ok")

    await store.connect(profile.id)
    assert store.state.status == ConnectionStatus.CONNECTED
    assert store.state.session is not None

    # Camadas 1 e 2 OK, Camada 3 falha -> DEGRADED
    await store.monitor.check_once(profile, store.state.session)
    assert store.state.status == ConnectionStatus.DEGRADED
    assert "inacessível" in (store.state.degraded_reason or "")

    # Camada 3 recupera -> volta para CONNECTED com latência medida
    hc_online = True
    await store.monitor.check_once(profile, store.state.session)
    assert store.state.status == ConnectionStatus.CONNECTED
    assert store.state.session.latency_ms == 15.0

    # Queda da Camada 1 -> entra em reconexão automática e restabelece
    backend.force_drop_on_status = True
    await store.monitor.check_once(profile, store.state.session)

    for _ in range(100):
        if store.state.status == ConnectionStatus.CONNECTED:
            break
        await asyncio.sleep(0.02)

    assert store.state.status == ConnectionStatus.CONNECTED
    await store.disconnect()


async def test_persistent_auto_reconnect_continues_after_three_failures(
    tmp_path: Path,
) -> None:
    store, backend, _creds = _build_test_store(tmp_path)
    store._reconnect_retry_delay = 0.01
    store._persistent_reconnect_interval_override = 0.03

    profile = store.create_profile("Persistente", "vpn.corp.local")
    profile.auto_reconnect = True
    profile.auto_reconnect_persistent = True
    profile.auto_reconnect_interval_minutes = 30
    store.update_profile(profile, password="ok")

    await store.connect(profile.id)
    assert store.state.status == ConnectionStatus.CONNECTED
    assert store.state.session is not None

    # Simula queda total da internet (3 tentativas falham e entra no modo persistente)
    backend.simulate_auth_error = True
    backend.force_drop_on_status = True
    await store.monitor.check_once(profile, store.state.session)

    # Aguarda entrar em modo persistente após as 3 tentativas iniciais
    for _ in range(100):
        if (
            store.state.status == ConnectionStatus.RECONNECTING
            and "30 min" in store.state.status_message
        ):
            break
        await asyncio.sleep(0.01)

    assert store.state.status == ConnectionStatus.RECONNECTING
    assert "30 min" in store.state.status_message

    # Internet volta -> próxima tentativa persistente reconecta com sucesso
    backend.simulate_auth_error = False
    for _ in range(100):
        if store.state.status == ConnectionStatus.CONNECTED:
            break
        await asyncio.sleep(0.01)

    assert store.state.status == ConnectionStatus.CONNECTED
    await store.disconnect()


async def test_manual_reconnect_disconnects_and_connects_again(tmp_path: Path) -> None:
    store, _backend, _creds = _build_test_store(tmp_path)
    store._manual_reconnect_delay = 0.02

    profile = store.create_profile("Corp", "vpn.corp.local")
    profile.username = "alice"
    store.update_profile(profile, password="MySecretPassword")

    await store.connect(profile.id)
    assert store.state.status == ConnectionStatus.CONNECTED
    first_session = store.state.session
    assert first_session is not None

    # Acompanha transições a partir da conexão inicial estabelecida
    statuses: list[ConnectionStatus] = []
    store.add_listener(
        lambda evt, payload: statuses.append(payload.status)
        if evt == "state_changed" and isinstance(payload, ConnectionState)
        else None
    )

    await store.reconnect()

    deduped = [s for idx, s in enumerate(statuses) if idx == 0 or s != statuses[idx - 1]]
    assert deduped == [
        ConnectionStatus.DISCONNECTING,
        ConnectionStatus.DISCONNECTED,
        ConnectionStatus.CONNECTING,
        ConnectionStatus.CONNECTED,
    ]
    assert store.state.status == ConnectionStatus.CONNECTED
    second_session = store.state.session
    assert second_session is not None
    assert second_session is not first_session
    assert second_session.profile_id == profile.id
    assert second_session.connected_at > first_session.connected_at
    assert store.state.reconnect_attempt == 0
    assert any(
        entry.level == LogLevel.INFO
        and entry.message == "Reconectando manualmente a Corp..."
        for entry in store.logs
    )

    # Também funciona quando o túnel está DEGRADED
    store._set_state(ConnectionState.degraded(second_session, "Latência alta"))
    assert store.state.status == ConnectionStatus.DEGRADED
    await store.reconnect()
    assert store.state.status == ConnectionStatus.CONNECTED
    third_session = store.state.session
    assert third_session is not None
    assert third_session is not second_session
    assert third_session.connected_at > second_session.connected_at

    # Ignora clique quando o estado está ocupado
    manual_logs_before = sum(
        1 for entry in store.logs if "Reconectando manualmente" in entry.message
    )
    for busy_state in (
        ConnectionState.connecting("Conectando..."),
        ConnectionState.awaiting_mfa("Token:"),
        ConnectionState.reconnecting(1, 3),
        ConnectionState.disconnecting(),
    ):
        store._set_state(busy_state)
        await store.reconnect()
        assert store.state == busy_state
    manual_logs_after = sum(
        1 for entry in store.logs if "Reconectando manualmente" in entry.message
    )
    assert manual_logs_after == manual_logs_before

    store._set_state(ConnectionState.connected(third_session))
    await store.disconnect()

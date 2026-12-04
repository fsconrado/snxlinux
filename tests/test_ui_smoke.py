"""Testes de fumaça da UI PySide6 (ícones coloridos da bandeja e sincronização de perfis)."""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from snxlinux.core.backend import MockVPNBackend
from snxlinux.core.config_generator import SnxConfigGenerator
from snxlinux.core.credential_store import InMemoryCredentialStore
from snxlinux.core.log_sanitizer import LogSanitizer
from snxlinux.core.models import (
    ActiveSessionInfo,
    AuthMethod,
    ConnectionState,
    ConnectionStatus,
    IKEVersion,
    IPsecTransportType,
    TransportMode,
    VPNAppError,
)
from snxlinux.core.profile_repository import ProfileRepository, SettingsRepository
from snxlinux.core.vpn_store import VPNStore
from snxlinux.ui.async_bridge import AsyncLoopRunner, QtStoreBridge
from snxlinux.ui.main_window import MainWindow
from snxlinux.ui.tray_icons import (
    TrayIconVisual,
    icon_for_state,
    render_shield_pixmap,
    visual_for_state,
)


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_tray_icons_colors_and_symbols() -> None:
    _ensure_qapp()

    # Mapeamento de estados -> visual
    assert visual_for_state(ConnectionState.disconnected()) == TrayIconVisual.DISCONNECTED_RED
    assert visual_for_state(ConnectionState.connecting()) == TrayIconVisual.TRANSITION_ORANGE
    assert visual_for_state(ConnectionState.reconnecting(1)) == TrayIconVisual.TRANSITION_ORANGE
    assert visual_for_state(ConnectionState.disconnecting()) == TrayIconVisual.TRANSITION_ORANGE
    assert visual_for_state(ConnectionState.awaiting_mfa("OTP")) == TrayIconVisual.TRANSITION_ORANGE

    fake_session = ActiveSessionInfo(
        profile_id=VPNAppError("x", "x", "x") and __import__("uuid").uuid4(),
        profile_name="Corp",
        gateway_address="vpn.corp",
    )
    assert visual_for_state(ConnectionState.degraded(fake_session, "fail")) == TrayIconVisual.TRANSITION_ORANGE
    assert visual_for_state(ConnectionState.connected(fake_session)) == TrayIconVisual.CONNECTED_GREEN_CHECK
    assert visual_for_state(
        ConnectionState.failed(VPNAppError("err", "Err", "msg"))
    ) == TrayIconVisual.ERROR_RED_X

    # Verifica pixels gerados nos 4 visuais
    for visual, expected_dominant in (
        (TrayIconVisual.DISCONNECTED_RED, "red"),
        (TrayIconVisual.TRANSITION_ORANGE, "orange"),
        (TrayIconVisual.CONNECTED_GREEN_CHECK, "green"),
        (TrayIconVisual.ERROR_RED_X, "red"),
    ):
        px = render_shield_pixmap(visual, 32)
        assert not px.isNull()
        img = px.toImage()
        # Amostra ponto superior interno do escudo (fora do check/X central)
        c: QColor = img.pixelColor(16, 8)
        assert c.alpha() > 200
        if expected_dominant == "red":
            assert c.red() > c.green() and c.red() > c.blue()
        elif expected_dominant == "orange":
            assert c.red() > c.blue() and c.green() > c.blue() and c.red() > 180
        elif expected_dominant == "green":
            assert c.green() > c.red() and c.green() > c.blue()

    icon = icon_for_state(ConnectionState.connected(fake_session))
    assert not icon.isNull()


def test_profile_switching_sync_and_autosave(tmp_path: Path) -> None:
    _ensure_qapp()

    sanitizer = LogSanitizer()
    backend = MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01)
    creds = InMemoryCredentialStore()
    store = VPNStore(
        profile_repo=ProfileRepository(tmp_path / "profiles.json"),
        settings_repo=SettingsRepository(tmp_path / "settings.json"),
        credential_store=creds,
        log_sanitizer=sanitizer,
        backend=backend,
        config_generator=SnxConfigGenerator(tmp_path / "snx-rs"),
    )

    p1 = store.create_profile("Perfil A", "vpn-a.empresa.com")
    p1.port = 443
    p1.username = "alice"
    p1.login_type = "vpn_a"
    p1.transport = TransportMode.SSL
    p1.ignore_server_cert = False
    store.update_profile(p1, password="pwdA")

    p2 = store.create_profile("Perfil B", "vpn-b.empresa.com")
    p2.port = 8443
    p2.username = "bob"
    p2.login_type = "vpn_b"
    p2.auth_method = AuthMethod.PASSWORD_WITH_OTP
    p2.transport = TransportMode.IPSEC
    p2.ike_version = IKEVersion.V2
    p2.ignore_server_cert = True
    store.update_profile(p2, password="pwdB")

    runner = AsyncLoopRunner()
    bridge = QtStoreBridge(store)
    win = MainWindow(store=store, bridge=bridge, loop_runner=runner)

    try:
        # Inicia em modo compacto por padrão quando há perfis
        assert win.is_compact_mode is True
        assert win._sidebar.isHidden() is True
        assert win._splitter.isHidden() is True
        assert win._compact_bar.isHidden() is False

        # Expande para edição e logs
        win.set_compact_mode(False)
        assert win.is_compact_mode is False
        assert win._sidebar.isHidden() is False
        assert win._splitter.isHidden() is False
        assert win._compact_bar.isHidden() is True

        # Perfil B está selecionado (último criado)
        assert win._editor.name_edit.text() == "Perfil B"
        assert win._editor.server_edit.text() == "vpn-b.empresa.com"
        assert win._editor.port_spin.value() == 8443
        assert win._editor.username_edit.text() == "bob"
        assert win._editor.password_edit.text() == "pwdB"
        assert win._editor.ignore_cert_check.isChecked() is True

        # Troca na sidebar para Perfil A -> todos os campos devem sincronizar imediatamente
        win._profile_list.setCurrentRow(0)
        assert win._editor.name_edit.text() == "Perfil A"
        assert win._editor.server_edit.text() == "vpn-a.empresa.com"
        assert win._editor.port_spin.value() == 443
        assert win._editor.username_edit.text() == "alice"
        assert win._editor.password_edit.text() == "pwdA"
        assert win._editor.ignore_cert_check.isChecked() is False

        # Edição em Perfil A (incluindo combos Enum e reconexão persistente) dispara auto-save no JSON sem erro
        win._editor.server_edit.setText("vpn-a2.empresa.com")
        win._editor.ignore_cert_check.setChecked(True)
        win._editor.transport_combo.setCurrentIndex(2)  # IPSEC
        win._editor.ike_combo.setCurrentIndex(1)  # V2
        win._editor.auto_reconnect_persistent_check.setChecked(True)
        win._editor.auto_reconnect_interval_spin.setValue(15)
        win._editor.routes_edit.setText("10.0.0.10, 192.168.10.0/24")
        win._editor.mtu_auto_btn.click()
        assert win._editor.mtu_edit.text() == ""
        win._editor.mtu_1350_btn.click()
        assert win._editor.mtu_edit.text() == "1350"
        win._editor.ipsec_transport_combo.setCurrentIndex(1)  # UDP
        win._editor.set_routing_domains_check.setChecked(False)
        win._editor.default_route_check.setChecked(True)
        win._editor.disable_ipv6_check.setChecked(True)

        reloaded = ProfileRepository(tmp_path / "profiles.json").load_all()
        reloaded_a = next(p for p in reloaded if p.id == p1.id)
        reloaded_b = next(p for p in reloaded if p.id == p2.id)
        assert reloaded_a.server_address == "vpn-a2.empresa.com"
        assert reloaded_a.ignore_server_cert is True
        assert reloaded_a.transport == TransportMode.IPSEC
        assert reloaded_a.ike_version == IKEVersion.V2
        assert reloaded_a.auto_reconnect_persistent is True
        assert reloaded_a.auto_reconnect_interval_minutes == 15
        assert reloaded_a.additional_routes == ["10.0.0.10", "192.168.10.0/24"]
        assert reloaded_a.mtu == 1350
        assert reloaded_a.ipsec_transport_type == IPsecTransportType.UDP
        assert reloaded_a.set_routing_domains is False
        assert reloaded_a.default_route is True
        assert reloaded_a.disable_ipv6 is True
        assert reloaded_b.server_address == "vpn-b.empresa.com"
        assert reloaded_b.auto_reconnect_persistent is False

        # Recolhe de volta ao modo compacto e troca perfil pelo combo compacto
        win.set_compact_mode(True)
        assert win.is_compact_mode is True
        assert win._compact_profile_combo.count() == 2
        win._compact_profile_combo.setCurrentIndex(0)
        assert store.selected_profile_id == p1.id

        # Clicar no botão Conectar do StatusCard deve disparar conexão até CONNECTED
        win._status_card._action_btn.click()
        app = _ensure_qapp()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            app.processEvents()
            if (
                store.state.status == ConnectionStatus.CONNECTED
                and win._status_card._action_btn.text() == "Desconectar"
            ):
                break
            time.sleep(0.01)

        assert store.state.status == ConnectionStatus.CONNECTED
        assert win._status_card._action_btn.text() == "Desconectar"

        # Clicar em Desconectar deve encerrar até DISCONNECTED
        win._status_card._action_btn.click()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            app.processEvents()
            if (
                store.state.status == ConnectionStatus.DISCONNECTED
                and win._status_card._action_btn.text() == "Conectar"
            ):
                break
            time.sleep(0.01)

        assert store.state.status == ConnectionStatus.DISCONNECTED
        assert win._status_card._action_btn.text() == "Conectar"
    finally:
        win.allow_quit()
        bridge.detach()
        win.close()
        runner.shutdown()

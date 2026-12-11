"""Testes de fumaça da UI PySide6 (ícones coloridos da bandeja e sincronização de perfis)."""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from snxlinux.core.backend import MockVPNBackend
from snxlinux.core.config_generator import SnxConfigGenerator
from snxlinux.core.credential_store import InMemoryCredentialStore
from snxlinux.core.log_sanitizer import LogSanitizer
from snxlinux.core.models import (
    ActiveSessionInfo,
    AppSettings,
    AuthMethod,
    ConnectionState,
    ConnectionStatus,
    IKEVersion,
    IPsecTransportType,
    TransportMode,
    UILayoutMode,
    UITheme,
    VPNAppError,
)
from snxlinux.core.profile_repository import ProfileRepository, SettingsRepository
from snxlinux.core.vpn_store import VPNStore
from snxlinux.ui.async_bridge import AsyncLoopRunner, QtStoreBridge
from snxlinux.ui.main_window import MainWindow
from snxlinux.ui.minimal_views import ClampedContentWidget
from snxlinux.ui.settings_dialog import SettingsDialog
from snxlinux.ui.single_instance import SingleInstanceGuard
from snxlinux.ui.theme import DARK_STYLESHEET, LIGHT_STYLESHEET, _ASSETS_DIR
from snxlinux.ui.tray_controller import TrayController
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
        # Amostra ponto no flanco esquerdo do corpo colorido do cadeado (fora da fechadura/X)
        c: QColor = img.pixelColor(9, 19)
        assert c.alpha() > 200
        if expected_dominant == "red":
            assert c.red() > c.green() and c.red() > c.blue()
        elif expected_dominant == "orange":
            assert c.red() > c.blue() and c.green() > c.blue() and c.red() > 180
        elif expected_dominant == "green":
            assert c.green() > c.red() and c.green() > c.blue()

    # Garante imagens distintas nos 4 visuais e diferença real entre arco fechado (conectado) e aberto (desconectado)
    rendered_64 = {v: render_shield_pixmap(v, 64).toImage() for v in TrayIconVisual}
    raw_images = {bytes(img.constBits()) for img in rendered_64.values()}
    assert len(raw_images) == 4

    closed_leg = rendered_64[TrayIconVisual.CONNECTED_GREEN_CHECK].pixelColor(46, 23)
    open_leg = rendered_64[TrayIconVisual.DISCONNECTED_RED].pixelColor(46, 23)
    assert closed_leg.red() > 210 and closed_leg.green() > 210 and closed_leg.blue() > 210
    assert open_leg.alpha() == 0

    icon = icon_for_state(ConnectionState.connected(fake_session))
    assert not icon.isNull()


def test_profile_switching_sync_and_autosave(tmp_path: Path) -> None:
    _ensure_qapp()

    sanitizer = LogSanitizer()
    backend = MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01)
    creds = InMemoryCredentialStore()
    settings_repo = SettingsRepository(tmp_path / "settings.json")
    settings_repo.save(AppSettings(language="pt-BR"))
    store = VPNStore(
        profile_repo=ProfileRepository(tmp_path / "profiles.json"),
        settings_repo=settings_repo,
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


def _wait_until(app: QApplication, predicate, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    assert predicate()


def test_minimal_ui_layouts_and_theme_switching(tmp_path: Path) -> None:
    app = _ensure_qapp()

    sanitizer = LogSanitizer()
    backend = MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01)
    settings_repo = SettingsRepository(tmp_path / "settings.json")
    settings_repo.save(AppSettings(language="pt-BR"))
    store = VPNStore(
        profile_repo=ProfileRepository(tmp_path / "profiles.json"),
        settings_repo=settings_repo,
        credential_store=InMemoryCredentialStore(),
        log_sanitizer=sanitizer,
        backend=backend,
        config_generator=SnxConfigGenerator(tmp_path / "snx-rs"),
        autostart_dir=tmp_path / "autostart",
    )

    p1 = store.create_profile("Corporativa", "vpn-corp.exemplo.local")
    p1.username = "alice"
    store.update_profile(p1, password="secretA")

    p2 = store.create_profile("Filial SSL", "ssl.exemplo.local")
    p2.username = "bob"
    p2.transport = TransportMode.SSL
    store.update_profile(p2, password="secretB")

    runner = AsyncLoopRunner()
    bridge = QtStoreBridge(store)
    win = MainWindow(store=store, bridge=bridge, loop_runner=runner)

    try:
        # Padrão: Botão Central (HERO_RING) + Tema Preto Minimalista
        assert win.current_ui_layout == UILayoutMode.HERO_RING
        assert win._root_stack.currentWidget() is win._hero_view
        assert app.styleSheet() == DARK_STYLESHEET
        assert "#000000" in DARK_STYLESHEET

        # Conecta e desconecta na interface principal padrão (Botão Central)
        win._hero_view.profile_combo.setCurrentIndex(1)
        app.processEvents()
        assert store.selected_profile_id == p2.id
        assert win._hero_view.gateway_label.text() == "ssl.exemplo.local"

        win._hero_view.power_btn.click()
        _wait_until(
            app,
            lambda: (
                store.state.status == ConnectionStatus.CONNECTED
                and win._hero_view.power_btn.visual_state == "connected"
            ),
        )
        assert win._hero_view.ip_label.text() == "10.240.12.42"

        win._hero_view.power_btn.click()
        _wait_until(
            app,
            lambda: (
                store.state.status == ConnectionStatus.DISCONNECTED
                and win._hero_view.power_btn.visual_state == "disconnected"
            ),
        )

        # Troca dinâmica para Cartões de Perfil (CARDS) + conectar/subview/tema claro
        store.set_ui_layout(UILayoutMode.CARDS)
        _wait_until(app, lambda: win._root_stack.currentWidget() is win._cards_view)
        card1 = win._cards_view.card_for_profile(p1.id)
        assert card1 is not None
        assert card1.toggle_switch.visual_state == "off"
        card1.toggle_switch.click()

        _wait_until(
            app,
            lambda: (
                store.state.status == ConnectionStatus.CONNECTED
                and card1.toggle_switch.visual_state == "on"
            ),
        )
        assert card1.stats_widget.isHidden() is False
        assert card1.ip_label.text() == "10.240.12.42"

        # Abre editor via subview em Cartões e volta com safety cleanup
        card1.edit_btn.click()
        app.processEvents()
        assert win._root_stack.currentWidget() is win._subview_page
        assert win._editor.name_edit.text() == "Corporativa"
        win._subview_back_btn.click()
        app.processEvents()
        assert win._root_stack.currentWidget() is win._cards_view

        # Troca dinâmica de tema Preto Minimalista -> Claro
        store.set_ui_theme(UITheme.LIGHT)
        _wait_until(app, lambda: app.styleSheet() == LIGHT_STYLESHEET)

        # Desconecta via switch do card
        card1.toggle_switch.click()
        _wait_until(
            app,
            lambda: (
                store.state.status == ConnectionStatus.DISCONNECTED
                and card1.toggle_switch.visual_state == "off"
            ),
        )

        # Troca dinâmica para Barra Ultra-Compacta + Abas (COMPACT_BAR)
        store.set_ui_layout(UILayoutMode.COMPACT_BAR)
        _wait_until(app, lambda: win._root_stack.currentWidget() is win._compact_tabs_view)
        assert win._compact_tabs_view.is_drawer_expanded is False

        win._compact_tabs_view.set_drawer_expanded(True, 0)
        app.processEvents()
        assert win._compact_tabs_view.is_drawer_expanded is True
        assert win._compact_tabs_view.drawer_tabs.currentIndex() == 0
        assert win._compact_tabs_view.editor_slot_layout.indexOf(win._editor_scroll) != -1

        win._compact_tabs_view.set_drawer_expanded(True, 1)
        app.processEvents()
        assert win._compact_tabs_view.drawer_tabs.currentIndex() == 1
        assert win._compact_tabs_view.logs_slot_layout.indexOf(win._log_panel) != -1

        win._compact_tabs_view.toggle_switch.click()
        _wait_until(
            app,
            lambda: (
                store.state.status == ConnectionStatus.CONNECTED
                and win._compact_tabs_view.toggle_switch.visual_state == "on"
            ),
        )
        win._compact_tabs_view.toggle_switch.click()
        _wait_until(
            app,
            lambda: (
                store.state.status == ConnectionStatus.DISCONNECTED
                and win._compact_tabs_view.toggle_switch.visual_state == "off"
            ),
        )

        # Volta para o Clássico Completo e restaura tema Escuro
        store.set_ui_layout(UILayoutMode.CLASSIC)
        store.set_ui_theme(UITheme.DARK)
        _wait_until(
            app,
            lambda: (
                win._root_stack.currentWidget() is win._classic_page
                and app.styleSheet() == DARK_STYLESHEET
            ),
        )

        # Valida SettingsDialog retornando Enums reais para layout e tema (PySide6 6.12)
        dlg = SettingsDialog(
            settings=store.settings,
            on_test_snxctl=lambda _p, _cb: None,
        )
        dlg._layout_combo.setCurrentIndex(
            dlg._layout_combo.findData(UILayoutMode.HERO_RING.value)
        )
        dlg._theme_combo.setCurrentIndex(
            dlg._theme_combo.findData(UITheme.LIGHT.value)
        )
        parsed = dlg.result_settings()
        assert isinstance(parsed.ui_layout, UILayoutMode)
        assert isinstance(parsed.ui_theme, UITheme)
        assert parsed.ui_layout == UILayoutMode.HERO_RING
        assert parsed.ui_theme == UITheme.LIGHT
        dlg.close()

        # Valida submenu Interface no TrayController
        picked_layouts: list[UILayoutMode] = []
        picked_themes: list[UITheme] = []
        tray = TrayController(
            on_toggle_window=lambda: None,
            on_open_window=lambda: None,
            on_open_logs=lambda: None,
            on_open_settings=lambda: None,
            on_connect_profile=lambda _pid: None,
            on_disconnect=lambda: None,
            on_quit=lambda: None,
            on_select_layout=picked_layouts.append,
            on_select_theme=picked_themes.append,
        )
        tray.update_ui_preferences(UILayoutMode.COMPACT_BAR, UITheme.LIGHT)
        assert tray._layout_actions[UILayoutMode.COMPACT_BAR].isChecked() is True
        assert tray._theme_actions[UITheme.LIGHT].isChecked() is True
        tray._layout_actions[UILayoutMode.HERO_RING].trigger()
        tray._theme_actions[UITheme.DARK].trigger()
        assert picked_layouts == [UILayoutMode.HERO_RING]
        assert picked_themes == [UITheme.DARK]

        # Valida botão Visual ▾ em todas as interfaces + menu direto na janela
        for btn in (
            win._cards_view.visual_btn,
            win._hero_view.visual_btn,
            win._compact_tabs_view.visual_btn,
            win._compact_visual_btn,
            win._expanded_visual_btn,
        ):
            assert btn.text() == "Visual ▾"
        app_menu = win._build_appearance_menu()
        menu_actions = {act.text(): act for act in app_menu.actions() if act.isCheckable()}
        assert "Claro / Nativo" in menu_actions
        menu_actions["Claro / Nativo"].trigger()
        _wait_until(app, lambda: app.styleSheet() == LIGHT_STYLESHEET)
        app_menu2 = win._build_appearance_menu()
        menu_actions2 = {act.text(): act for act in app_menu2.actions() if act.isCheckable()}
        menu_actions2["Preto Minimalista"].trigger()
        _wait_until(app, lambda: app.styleSheet() == DARK_STYLESHEET)

        # Valida UX em 3 níveis no editor (Camada 1 visível, 2 e 3 recolhidas por padrão)
        assert win._editor.name_edit.isHidden() is False
        assert win._editor.server_edit.isHidden() is False
        assert win._editor.port_spin.isHidden() is False
        assert win._editor._connection_box.isHidden() is True
        assert win._editor._advanced_box.isHidden() is True
        win._editor._connection_toggle.click()
        assert win._editor._connection_box.isHidden() is False
        win._editor._advanced_toggle.click()
        assert win._editor._advanced_box.isHidden() is False

        # Valida SVGs de SpinBox/CheckBox no Light e Dark themes
        for qss in (LIGHT_STYLESHEET, DARK_STYLESHEET):
            assert "QSpinBox::up-arrow" in qss
            assert "QSpinBox::down-arrow" in qss
        for svg_name in (
            "chevron_up_dark.svg",
            "chevron_down_dark.svg",
            "chevron_up_light.svg",
            "chevron_down_light.svg",
            "check_white.svg",
        ):
            assert (_ASSETS_DIR / svg_name).is_file()

        # Valida centralização responsiva ao maximizar (ClampedContentWidget)
        dummy_inner = QLabel("Teste")
        clamped = ClampedContentWidget(dummy_inner, max_width=600)
        clamped.resize(400, 120)
        clamped.show()
        app.processEvents()
        assert clamped.side_margin == 0
        clamped.resize(1600, 900)
        app.processEvents()
        assert clamped.side_margin == 500
        clamped.close()
    finally:
        win.allow_quit()
        bridge.detach()
        win.close()
        runner.shutdown()


def test_single_instance_guard_blocks_second_and_activates_first() -> None:
    app = _ensure_qapp()
    uid = __import__("uuid").uuid4().hex[:8]
    server_name = f"snxlinux-test-{uid}"
    activated: list[bool] = []

    guard1 = SingleInstanceGuard(
        server_name=server_name,
        on_activate=lambda: activated.append(True),
    )
    guard2 = SingleInstanceGuard(server_name=server_name)
    try:
        assert guard1.acquire() is True
        assert guard2.acquire() is False
        _wait_until(app, lambda: activated == [True], timeout=2.0)
    finally:
        guard2.release()
        guard1.release()


def test_manual_reconnect_ui_controls(tmp_path: Path) -> None:
    app = _ensure_qapp()

    sanitizer = LogSanitizer()
    backend = MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01)
    settings_repo = SettingsRepository(tmp_path / "settings.json")
    settings_repo.save(AppSettings(language="pt-BR"))
    store = VPNStore(
        profile_repo=ProfileRepository(tmp_path / "profiles.json"),
        settings_repo=settings_repo,
        credential_store=InMemoryCredentialStore(),
        log_sanitizer=sanitizer,
        backend=backend,
        config_generator=SnxConfigGenerator(tmp_path / "snx-rs"),
        autostart_dir=tmp_path / "autostart",
    )
    store._manual_reconnect_delay = 0.02

    p1 = store.create_profile("Matriz", "vpn.matriz.local")
    p1.username = "alice"
    store.update_profile(p1, password="secret")

    runner = AsyncLoopRunner()
    bridge = QtStoreBridge(store)
    win = MainWindow(store=store, bridge=bridge, loop_runner=runner)
    tray = TrayController(
        on_toggle_window=win.toggle_visibility,
        on_open_window=win.show_and_focus,
        on_open_logs=win.focus_logs,
        on_open_settings=win.open_settings_dialog,
        on_connect_profile=win.connect_profile_by_id,
        on_disconnect=win.disconnect_vpn,
        on_reconnect=win.reconnect_vpn,
        on_quit=lambda: None,
    )
    bridge.state_changed.connect(tray.update_state)
    tray.update_profiles(store.profiles, store.selected_profile_id)
    tray.update_state(store.state)
    app.processEvents()

    try:
        card1 = win._cards_view.card_for_profile(p1.id)
        assert card1 is not None

        # Desconectado: ação Reconectar oculta nos 5 pontos
        assert tray._reconnect_action.isVisible() is False
        assert card1.reconnect_btn.isHidden() is True
        assert "Reconectar" not in [a.text() for a in card1._build_context_menu().actions()]
        assert win._hero_view.reconnect_btn.isHidden() is True
        assert win._compact_tabs_view.reconnect_btn.isHidden() is True
        assert win._status_card._reconnect_btn.isHidden() is True

        # Conecta e verifica os 5 pontos visíveis e habilitados
        win.connect_profile_by_id(p1.id)
        _wait_until(
            app,
            lambda: store.state.status == ConnectionStatus.CONNECTED
            and store.state.session is not None
            and tray._reconnect_action.isVisible()
            and not win._hero_view.reconnect_btn.isHidden(),
        )
        session1 = store.state.session
        assert session1 is not None

        assert tray._reconnect_action.isVisible() is True
        assert tray._reconnect_action.isEnabled() is True
        assert card1.reconnect_btn.isHidden() is False
        assert card1.reconnect_btn.isEnabled() is True
        assert "Reconectar" in [a.text() for a in card1._build_context_menu().actions()]
        assert win._hero_view.reconnect_btn.isHidden() is False
        assert win._hero_view.reconnect_btn.isEnabled() is True
        assert win._compact_tabs_view.reconnect_btn.isHidden() is False
        assert win._compact_tabs_view.reconnect_btn.isEnabled() is True
        assert win._status_card._reconnect_btn.isHidden() is False
        assert win._status_card._reconnect_btn.isEnabled() is True

        # Degradado: os 5 pontos continuam visíveis e habilitados
        store._set_state(ConnectionState.degraded(session1, "Latência alta"))
        _wait_until(
            app,
            lambda: store.state.status == ConnectionStatus.DEGRADED
            and tray._reconnect_action.isVisible()
            and not win._status_card._reconnect_btn.isHidden(),
        )
        assert tray._reconnect_action.isVisible() is True
        assert card1.reconnect_btn.isHidden() is False
        assert "Reconectar" in [a.text() for a in card1._build_context_menu().actions()]
        assert win._hero_view.reconnect_btn.isHidden() is False
        assert win._compact_tabs_view.reconnect_btn.isHidden() is False
        assert win._status_card._reconnect_btn.isHidden() is False

        # Aciona reconexão via todos os pontos da UI e confirma novas sessões
        triggers = (
            ("HeroRing", win._hero_view.reconnect_btn.click),
            ("CardsButton", card1.reconnect_btn.click),
            ("CompactBar", win._compact_tabs_view.reconnect_btn.click),
            ("ClassicStatusCard", win._status_card._reconnect_btn.click),
            ("Tray", tray._reconnect_action.trigger),
        )
        prev_session = session1
        for _name, trigger in triggers:
            trigger()
            _wait_until(
                app,
                lambda ps=prev_session: store.state.status == ConnectionStatus.CONNECTED
                and store.state.session is not None
                and store.state.session is not ps
                and tray._reconnect_action.isVisible(),
            )
            cur_session = store.state.session
            assert cur_session is not None
            assert cur_session.connected_at > prev_session.connected_at
            prev_session = cur_session

        # Desconecta e garante que voltam a ficar ocultos
        win.disconnect_vpn()
        _wait_until(
            app,
            lambda: store.state.status == ConnectionStatus.DISCONNECTED
            and not tray._reconnect_action.isVisible()
            and win._hero_view.reconnect_btn.isHidden(),
        )
        assert tray._reconnect_action.isVisible() is False
        assert card1.reconnect_btn.isHidden() is True
        assert win._hero_view.reconnect_btn.isHidden() is True
        assert win._compact_tabs_view.reconnect_btn.isHidden() is True
        assert win._status_card._reconnect_btn.isHidden() is True
    finally:
        win.allow_quit()
        bridge.detach()
        win.close()
        runner.shutdown()


def test_security_tab_opt_in_and_live_language_switch(tmp_path: Path) -> None:
    """Valida opt-in discreto de Segurança nos 4 layouts e tradução ao vivo de toda a UI."""
    from PySide6.QtWidgets import QPushButton

    from snxlinux import __version__
    from snxlinux.core.i18n import TRANSLATIONS, get_language, set_language
    from snxlinux.core.models import SystemDiagnostics
    from snxlinux.core.security_monitor import SecurityMonitorService, SecurityUpdateManager
    from snxlinux.ui.settings_dialog import SettingsDialog

    app = _ensure_qapp()
    prev_lang = get_language()

    spy_calls: list[tuple[str, str]] = []
    responses = {
        "repos/ancwrd1/snx-rs/releases/latest": {
            "tag_name": "v9.9.0",
            "name": "snx-rs 9.9.0",
            "html_url": "https://github.com/ancwrd1/snx-rs/releases/tag/v9.9.0",
            "body": "### Improvements\n- Stability fixes",
        },
        "repos/ancwrd1/snx-rs/security-advisories": [],
        "repos/fsconrado/snxlinux/releases/latest": {
            "tag_name": f"v{__version__}",
            "name": f"SNXLinux v{__version__}",
            "html_url": f"https://github.com/fsconrado/snxlinux/releases/tag/v{__version__}",
            "body": "Up to date",
        },
        "repos/fsconrado/snxlinux/security-advisories": [],
        "api.osv.dev/v1/query": {"vulns": []},
    }

    def spy_http(method: str, url: str, _payload=None):
        spy_calls.append((method, url))
        for pattern, data in responses.items():
            if pattern in url:
                return data
        return {}

    sanitizer = LogSanitizer()
    backend = MockVPNBackend(log_sanitizer=sanitizer, connect_delay=0.01)
    settings_repo = SettingsRepository(tmp_path / "settings.json")
    settings_repo.save(AppSettings(language="pt-BR", security_monitor_enabled=False))

    monitor = SecurityMonitorService(
        http_client=spy_http,
        update_manager=SecurityUpdateManager(backup_root=tmp_path / "backups"),
    )
    store = VPNStore(
        profile_repo=ProfileRepository(tmp_path / "profiles.json"),
        settings_repo=settings_repo,
        credential_store=InMemoryCredentialStore(),
        log_sanitizer=sanitizer,
        backend=backend,
        config_generator=SnxConfigGenerator(tmp_path / "snx-rs"),
        autostart_dir=tmp_path / "autostart",
        security_monitor=monitor,
        security_update_manager=monitor.update_manager,
    )
    store.diagnostics = SystemDiagnostics(
        snxctl_found=True,
        snxctl_version="snxctl 6.7.0",
        snx_rs_found=True,
        daemon_running=True,
    )
    p1 = store.create_profile("Matriz", "vpn.matriz.local")
    p1.username = "alice"
    store.update_profile(p1, password="secret")

    runner = AsyncLoopRunner()
    bridge = QtStoreBridge(store)
    win = MainWindow(store=store, bridge=bridge, loop_runner=runner)
    tray = TrayController(
        on_toggle_window=win.toggle_visibility,
        on_open_window=win.show_and_focus,
        on_open_logs=win.focus_logs,
        on_open_settings=win.open_settings_dialog,
        on_connect_profile=win.connect_profile_by_id,
        on_disconnect=win.disconnect_vpn,
        on_reconnect=win.reconnect_vpn,
        on_quit=lambda: None,
    )
    win.ui_language_changed.connect(lambda _lang: tray.retranslate_ui())
    bridge.state_changed.connect(tray.update_state)
    tray.update_profiles(store.profiles, store.selected_profile_id)
    tray.update_state(store.state)
    app.processEvents()

    shield_buttons = [
        win._hero_view.security_btn,
        win._cards_view.security_btn,
        win._compact_tabs_view.security_btn,
        win._compact_security_btn,
        win._expanded_security_btn,
    ]
    dlg = None

    try:
        # 1. Opt-in desabilitado por padrão: escudos ocultos e 0 chamadas de rede
        assert spy_calls == []
        for btn in shield_buttons:
            assert btn.isHidden() is True

        # 2. Habilita monitoramento e dispara verificação isolada
        win._toggle_security_monitor_live(True, 24)
        win._trigger_security_check()
        _wait_until(
            app,
            lambda: store.security_report.checked_at is not None
            and win._hero_view.security_btn.alert_count >= 1
            and not win._hero_view.security_btn.isHidden(),
        )

        # Todos os 4 layouts + modo expandido exibem apenas o escudo discreto com contagem,
        # sem banner invasivo vermelho na tela principal.
        for btn in shield_buttons:
            assert btn.isHidden() is False
            assert btn.alert_count >= 1
        assert win._diagnostics_banner.isHidden() is True

        # 3. Aba Segurança no SettingsDialog: alertas, ignorar e restaurar ignorados
        dlg = SettingsDialog(
            settings=store.settings,
            on_test_snxctl=lambda _p, _cb: None,
            initial_tab=SettingsDialog.TAB_SECURITY,
            parent=win,
            on_language_changed=win._preview_language_change,
            security_report=store.security_report,
            on_check_security=win._trigger_security_check,
            on_toggle_security_monitor=win._toggle_security_monitor_live,
            on_ignore_security_alert=store.ignore_security_alert,
            on_restore_ignored_alerts=store.restore_ignored_security_alerts,
        )
        assert dlg.tab_widget.currentIndex() == SettingsDialog.TAB_SECURITY
        assert dlg._security_alerts_layout.count() >= 1
        assert dlg._security_restore_btn.isEnabled() is False

        ignore_buttons = [
            btn
            for btn in dlg.findChildren(QPushButton)
            if btn.text() == TRANSLATIONS["pt-BR"]["settings.security.ignore"]
        ]
        assert len(ignore_buttons) >= 1
        ignore_buttons[0].click()
        _wait_until(app, lambda: win._hero_view.security_btn.alert_count == 0)
        assert dlg._security_restore_btn.isEnabled() is True
        assert "(1)" in dlg._security_restore_btn.text()

        dlg._security_restore_btn.click()
        _wait_until(app, lambda: win._hero_view.security_btn.alert_count >= 1)
        assert dlg._security_restore_btn.isEnabled() is False

        # 4. Troca de idioma ao vivo (sem reiniciar) via seletor no SettingsDialog e VPNStore
        en_idx = dlg._language_combo.findData("en")
        assert en_idx >= 0
        dlg._language_combo.setCurrentIndex(en_idx)
        app.processEvents()

        assert win._compact_visual_btn.text() == TRANSLATIONS["en"]["ui.visual_btn"]
        assert win._hero_view.status_label.text() == TRANSLATIONS["en"]["status.disconnected"]
        assert win._status_card._action_btn.text() == TRANSLATIONS["en"]["action.connect"]
        assert win._editor._header_title.text() == TRANSLATIONS["en"]["editor.title"]
        assert win._log_panel._title_lbl.text() == TRANSLATIONS["en"]["logs.title"]
        assert tray._settings_action.text() == TRANSLATIONS["en"]["nav.settings"]
        assert dlg.tab_widget.tabText(SettingsDialog.TAB_SECURITY) == TRANSLATIONS["en"]["settings.tab.security"]

        # Alterna também para Japonês e depois volta para pt-BR pelo store
        store.set_language("ja")
        app.processEvents()
        assert win._status_card._action_btn.text() == TRANSLATIONS["ja"]["action.connect"]
        assert win._hero_view.status_label.text() == TRANSLATIONS["ja"]["status.disconnected"]
        assert tray._open_action.text() == TRANSLATIONS["ja"]["tray.open_window"]

        store.set_language("pt-BR")
        app.processEvents()
        assert win._status_card._action_btn.text() == TRANSLATIONS["pt-BR"]["action.connect"]

        # Desativar monitoramento oculta novamente os escudos
        win._toggle_security_monitor_live(False, 24)
        app.processEvents()
        for btn in shield_buttons:
            assert btn.isHidden() is True
    finally:
        if dlg is not None:
            dlg.close()
        win.allow_quit()
        bridge.detach()
        win.close()
        runner.shutdown()
        set_language(prev_lang)


def test_diagnostics_banner_guided_snx_rs_buttons() -> None:
    """Valida botões de instalar snx-rs e iniciar serviço no DiagnosticsBanner."""
    from snxlinux.core.i18n import TRANSLATIONS, get_language, set_language
    from snxlinux.core.models import SystemDiagnostics
    from snxlinux.ui.diagnostics_banner import DiagnosticsBanner

    app = _ensure_qapp()
    prev_lang = get_language()
    set_language("pt-BR")

    install_clicked: list[bool] = []
    start_clicked: list[bool] = []
    banner = DiagnosticsBanner(
        on_recheck=lambda: None,
        on_install_snx=lambda: install_clicked.append(True),
        on_start_service=lambda: start_clicked.append(True),
    )
    try:
        # Caso 1: snxctl ausente -> exibe "Instalar snx-rs..."
        banner.update_diagnostics(
            SystemDiagnostics(snxctl_found=False, daemon_running=False),
            mock_mode=False,
        )
        assert banner.isHidden() is False
        assert banner._install_btn.isHidden() is False
        assert banner._start_service_btn.isHidden() is True
        assert banner._copy_btn.isHidden() is True
        banner._install_btn.click()
        assert install_clicked == [True]

        # Caso 2: snxctl encontrado, daemon parado -> exibe "Iniciar serviço" + "Copiar comando"
        banner.update_diagnostics(
            SystemDiagnostics(snxctl_found=True, snxctl_version="6.7.0", daemon_running=False),
            mock_mode=False,
        )
        assert banner.isHidden() is False
        assert banner._install_btn.isHidden() is True
        assert banner._start_service_btn.isHidden() is False
        assert banner._copy_btn.isHidden() is False
        banner._start_service_btn.click()
        assert start_clicked == [True]

        # Tradução ao vivo
        set_language("en")
        banner.retranslate_ui()
        assert banner._install_btn.text() == TRANSLATIONS["en"]["diag.install_snx_btn"]
        assert banner._start_service_btn.text() == TRANSLATIONS["en"]["diag.start_service_btn"]
        app.processEvents()

        # Caso 3: saudável -> oculta banner
        banner.update_diagnostics(
            SystemDiagnostics(snxctl_found=True, snxctl_version="6.7.0", daemon_running=True),
            mock_mode=False,
        )
        assert banner.isHidden() is True
    finally:
        banner.close()
        set_language(prev_lang)

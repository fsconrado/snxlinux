"""Ponto de entrada principal da aplicação gráfica SNXLinux."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from snxlinux import APP_ID, APP_NAME
from snxlinux.core.i18n import set_language
from snxlinux.core.models import (
    AppSettings,
    ConnectionState,
    LogLevel,
    UITheme,
    VPNProfile,
)
from snxlinux.core.system_events import SystemEventWatcher
from snxlinux.core.vpn_store import VPNStore
from snxlinux.ui.async_bridge import AsyncLoopRunner, QtStoreBridge
from snxlinux.ui.main_window import MainWindow
from snxlinux.ui.single_instance import SingleInstanceGuard
from snxlinux.ui.theme import stylesheet_for_theme
from snxlinux.ui.tray_controller import TrayController
from snxlinux.ui.tray_icons import icon_for_state


def _resolve_app_icon() -> QIcon:
    repo_root = Path(__file__).resolve().parent.parent
    svg_path = repo_root / "assets" / "snxlinux.svg"
    png_path = repo_root / "assets" / "snxlinux.png"
    icon = QIcon()
    if png_path.is_file():
        icon.addFile(str(png_path))
    if svg_path.is_file():
        icon.addFile(str(svg_path))
    return icon


def main() -> int:
    """Inicializa a interface gráfica do SNXLinux (recusando execução como root)."""
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(stylesheet_for_theme(UITheme.DARK))

    app_icon = _resolve_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    if os.geteuid() == 0:
        msg = (
            "Por segurança, o SNXLinux não pode ser executado como root.\n\n"
            "Execute o aplicativo como seu usuário normal. Os privilégios de rede "
            "ficam isolados no daemon systemd:\n"
            "sudo systemctl enable --now snx-rs"
        )
        print(msg, file=sys.stderr)
        QMessageBox.critical(None, "Execução como root bloqueada", msg)
        return 1

    instance_guard = SingleInstanceGuard()
    if not instance_guard.acquire():
        return 0

    loop_runner = AsyncLoopRunner()
    store = VPNStore()
    set_language(store.settings.language)
    app.setStyleSheet(stylesheet_for_theme(store.settings.ui_theme))

    if store.effective_mock_mode and not store.profiles:
        store.create_profile(
            name="Corporativo (Simulação)",
            server_address="vpn.exemplo.local",
        )

    bridge = QtStoreBridge(store)
    window = MainWindow(store=store, bridge=bridge, loop_runner=loop_runner)
    instance_guard.set_activate_callback(window.show_and_focus)
    window.setWindowIcon(icon_for_state(store.state))

    def handle_quit() -> None:
        store.stop_security_scheduler()
        if store.settings.disconnect_on_quit and (
            store.state.is_active_tunnel or store.state.is_busy
        ):
            fut = loop_runner.submit(store.disconnect())
            try:
                fut.result(timeout=8.0)
            except Exception:
                pass
        window.allow_quit()
        tray.hide()
        system_events.stop()
        bridge.detach()
        window.close()
        loop_runner.shutdown()
        instance_guard.release()
        app.quit()

    tray = TrayController(
        on_toggle_window=window.toggle_visibility,
        on_open_window=window.show_and_focus,
        on_open_logs=window.focus_logs,
        on_open_settings=window.open_settings_dialog,
        on_connect_profile=window.connect_profile_by_id,
        on_disconnect=window.disconnect_vpn,
        on_reconnect=window.reconnect_vpn,
        on_quit=handle_quit,
        on_select_layout=store.set_ui_layout,
        on_select_theme=store.set_ui_theme,
    )
    tray.set_notifications_enabled(store.settings.desktop_notifications)
    tray.update_ui_preferences(store.settings.ui_layout, store.settings.ui_theme)
    tray.update_profiles(store.profiles, store.selected_profile_id)
    tray.update_state(store.state)

    def sync_tray_profiles(_profiles: list[VPNProfile]) -> None:
        tray.update_profiles(store.profiles, store.selected_profile_id)

    def sync_tray_state(state: ConnectionState) -> None:
        tray.update_state(state)
        window.setWindowIcon(icon_for_state(state))

    def sync_tray_settings(settings: AppSettings) -> None:
        set_language(settings.language)
        tray.set_notifications_enabled(settings.desktop_notifications)
        tray.update_ui_preferences(settings.ui_layout, settings.ui_theme)
        tray.retranslate_ui()

    bridge.profiles_changed.connect(sync_tray_profiles)
    bridge.state_changed.connect(sync_tray_state)
    bridge.settings_changed.connect(sync_tray_settings)
    window.ui_language_changed.connect(lambda _lang: tray.retranslate_ui())
    bridge.notification_requested.connect(tray.show_notification)

    system_events = SystemEventWatcher(
        on_sleep=lambda: store.append_log(
            LogLevel.INFO,
            "Sistema",
            "Suspensão do sistema detectada via D-Bus.",
        ),
        on_wake=lambda: loop_runner.loop.call_soon_threadsafe(store.handle_system_wake),
        on_network_changed=lambda st: loop_runner.loop.call_soon_threadsafe(
            store.handle_network_changed, st
        ),
    )
    if system_events.start():
        store.append_log(LogLevel.DEBUG, "Sistema", system_events.status_message)
    else:
        store.append_log(LogLevel.DEBUG, "Sistema", system_events.status_message)

    tray.show()
    window.show()

    loop_runner.submit(store.run_diagnostics())
    if store.settings.security_monitor_enabled:
        loop_runner.loop.call_soon_threadsafe(store.start_security_scheduler)

    exit_code = app.exec()
    system_events.stop()
    bridge.detach()
    loop_runner.shutdown()
    instance_guard.release()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

"""Controlador do System Tray (`QSystemTrayIcon`) com menu rápido e cronômetro."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Optional
from uuid import UUID

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from snxlinux.core.i18n import t, translate_status
from snxlinux.core.models import (
    ConnectionState,
    ConnectionStatus,
    UILayoutMode,
    UITheme,
    VPNProfile,
)
from snxlinux.ui.tray_icons import icon_for_state


def format_duration(connected_at: Optional[datetime]) -> str:
    """Formata tempo decorrido como `HH:MM:SS`."""
    if connected_at is None:
        return "00:00:00"
    delta = datetime.now(timezone.utc) - connected_at
    total_seconds = max(0, int(delta.total_seconds()))
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


_LAYOUT_TRANSLATION_KEYS: tuple[tuple[UILayoutMode, str], ...] = (
    (UILayoutMode.HERO_RING, "ui.layout.hero_ring"),
    (UILayoutMode.CARDS, "ui.layout.cards"),
    (UILayoutMode.COMPACT_BAR, "ui.layout.compact_bar"),
    (UILayoutMode.CLASSIC, "ui.layout.classic"),
)

_THEME_TRANSLATION_KEYS: tuple[tuple[UITheme, str], ...] = (
    (UITheme.DARK, "ui.theme.tray_dark"),
    (UITheme.LIGHT, "ui.theme.tray_light"),
)


class TrayController(QObject):
    """Gerencia o ícone na barra superior do Linux e seu menu de acesso rápido."""

    def __init__(
        self,
        on_toggle_window: Callable[[], None],
        on_open_window: Callable[[], None],
        on_open_logs: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_connect_profile: Callable[[UUID], None],
        on_disconnect: Callable[[], None],
        on_quit: Callable[[], None],
        on_select_layout: Optional[Callable[[UILayoutMode], None]] = None,
        on_select_theme: Optional[Callable[[UITheme], None]] = None,
        on_reconnect: Optional[Callable[[], None]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._on_toggle_window = on_toggle_window
        self._on_open_window = on_open_window
        self._on_open_logs = on_open_logs
        self._on_open_settings = on_open_settings
        self._on_connect_profile = on_connect_profile
        self._on_disconnect = on_disconnect
        self._on_reconnect = on_reconnect
        self._on_quit = on_quit
        self._on_select_layout = on_select_layout
        self._on_select_theme = on_select_theme

        self._state = ConnectionState.disconnected()
        self._profiles: list[VPNProfile] = []
        self._selected_profile_id: Optional[UUID] = None
        self._notifications_enabled = True
        self._layout_actions: dict[UILayoutMode, QAction] = {}
        self._theme_actions: dict[UITheme, QAction] = {}

        self._tray = QSystemTrayIcon(self)
        self._menu = QMenu()
        self._header_action = QAction(
            t("tray.status_prefix", status=t("status.disconnected")),
            self._menu,
        )
        self._header_action.setEnabled(False)
        self._details_action = QAction("", self._menu)
        self._details_action.setEnabled(False)
        self._details_action.setVisible(False)

        self._reconnect_action = QAction(t("action.reconnect"), self._menu)
        self._reconnect_action.setVisible(False)
        self._reconnect_action.triggered.connect(self._handle_reconnect_action)

        self._primary_action = QAction(t("action.connect"), self._menu)
        self._primary_action.triggered.connect(self._handle_primary_action)

        self._profiles_menu = QMenu(t("tray.profiles_menu"), self._menu)

        self._open_action = QAction(t("tray.open_window"), self._menu)
        self._open_action.triggered.connect(self._on_open_window)

        self._logs_action = QAction(t("tray.view_logs"), self._menu)
        self._logs_action.triggered.connect(self._on_open_logs)

        self._settings_action = QAction(t("nav.settings"), self._menu)
        self._settings_action.triggered.connect(self._on_open_settings)

        self._interface_menu = QMenu(t("tray.interface_menu"), self._menu)
        self._build_interface_menu()

        self._quit_action = QAction(t("tray.quit"), self._menu)
        self._quit_action.triggered.connect(self._on_quit)

        self._menu.addAction(self._header_action)
        self._menu.addAction(self._details_action)
        self._menu.addSeparator()
        self._menu.addAction(self._reconnect_action)
        self._menu.addAction(self._primary_action)
        self._menu.addMenu(self._profiles_menu)
        self._menu.addSeparator()
        self._menu.addAction(self._open_action)
        self._menu.addAction(self._logs_action)
        self._menu.addMenu(self._interface_menu)
        self._menu.addAction(self._settings_action)
        self._menu.addSeparator()
        self._menu.addAction(self._quit_action)

        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._handle_activated)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._refresh_header)

        self.update_state(self._state)

    def show(self) -> None:
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._tray.show()

    def hide(self) -> None:
        self._tray.hide()

    def set_notifications_enabled(self, enabled: bool) -> None:
        self._notifications_enabled = enabled

    def update_ui_preferences(self, layout: UILayoutMode, theme: UITheme) -> None:
        for mode, act in self._layout_actions.items():
            act.setChecked(mode == layout)
        for th, act in self._theme_actions.items():
            act.setChecked(th == theme)

    def _build_interface_menu(self) -> None:
        layout_group = QActionGroup(self._interface_menu)
        layout_group.setExclusive(True)
        for mode, key in _LAYOUT_TRANSLATION_KEYS:
            act = QAction(t(key), self._interface_menu)
            act.setCheckable(True)
            if self._on_select_layout is not None:
                act.triggered.connect(
                    lambda _c=False, m=mode, cb=self._on_select_layout: cb(m)
                )
            else:
                act.setEnabled(False)
            layout_group.addAction(act)
            self._interface_menu.addAction(act)
            self._layout_actions[mode] = act

        self._interface_menu.addSeparator()

        theme_group = QActionGroup(self._interface_menu)
        theme_group.setExclusive(True)
        for th, key in _THEME_TRANSLATION_KEYS:
            act = QAction(t(key), self._interface_menu)
            act.setCheckable(True)
            if self._on_select_theme is not None:
                act.triggered.connect(
                    lambda _c=False, t=th, cb=self._on_select_theme: cb(t)
                )
            else:
                act.setEnabled(False)
            theme_group.addAction(act)
            self._interface_menu.addAction(act)
            self._theme_actions[th] = act

    def retranslate_ui(self) -> None:
        self._reconnect_action.setText(t("action.reconnect"))
        self._profiles_menu.setTitle(t("tray.profiles_menu"))
        self._open_action.setText(t("tray.open_window"))
        self._logs_action.setText(t("tray.view_logs"))
        self._settings_action.setText(t("nav.settings"))
        self._interface_menu.setTitle(t("tray.interface_menu"))
        self._quit_action.setText(t("tray.quit"))
        for mode, key in _LAYOUT_TRANSLATION_KEYS:
            if mode in self._layout_actions:
                self._layout_actions[mode].setText(t(key))
        for th, key in _THEME_TRANSLATION_KEYS:
            if th in self._theme_actions:
                self._theme_actions[th].setText(t(key))
        self._refresh_header()
        self._refresh_primary_action()
        self._rebuild_profiles_menu()

    def show_notification(self, title: str, message: str) -> None:
        if not self._notifications_enabled or not self._tray.isVisible():
            return
        self._tray.showMessage(title, message, self._tray.icon(), 4500)

    def update_profiles(
        self,
        profiles: list[VPNProfile],
        selected_profile_id: Optional[UUID],
    ) -> None:
        self._profiles = list(profiles)
        self._selected_profile_id = selected_profile_id
        self._rebuild_profiles_menu()
        self._refresh_primary_action()

    def update_state(self, state: ConnectionState) -> None:
        self._state = state
        self._tray.setIcon(icon_for_state(state))

        if state.is_active_tunnel:
            if not self._clock_timer.isActive():
                self._clock_timer.start()
        else:
            self._clock_timer.stop()

        self._refresh_header()
        self._refresh_primary_action()
        self._rebuild_profiles_menu()

    def _rebuild_profiles_menu(self) -> None:
        self._profiles_menu.clear()
        if not self._profiles:
            empty = QAction(t("classic.no_profile_saved"), self._profiles_menu)
            empty.setEnabled(False)
            self._profiles_menu.addAction(empty)
            return

        active_id = self._state.session.profile_id if self._state.session else None
        for profile in self._profiles:
            label = profile.name
            if active_id == profile.id:
                label = t("tray.profile_connected", name=profile.name)
            elif self._selected_profile_id == profile.id:
                label = f"▸ {profile.name}"

            action = QAction(label, self._profiles_menu)
            pid = profile.id
            action.triggered.connect(lambda _checked=False, p=pid: self._on_connect_profile(p))
            self._profiles_menu.addAction(action)

    def _refresh_primary_action(self) -> None:
        can_reconnect = self._state.is_active_tunnel and self._on_reconnect is not None
        self._reconnect_action.setVisible(self._state.is_active_tunnel)
        self._reconnect_action.setEnabled(can_reconnect)

        if self._state.is_active_tunnel or self._state.status in (
            ConnectionStatus.CONNECTING,
            ConnectionStatus.AWAITING_MFA,
            ConnectionStatus.RECONNECTING,
        ):
            self._primary_action.setText(t("action.disconnect"))
            self._primary_action.setEnabled(True)
        elif self._state.status == ConnectionStatus.DISCONNECTING:
            self._primary_action.setText(t("status.disconnecting"))
            self._primary_action.setEnabled(False)
        else:
            target = self._selected_profile()
            if target is not None:
                self._primary_action.setText(t("action.connect_profile", name=target.name))
                self._primary_action.setEnabled(True)
            else:
                self._primary_action.setText(t("action.connect"))
                self._primary_action.setEnabled(False)

    def _selected_profile(self) -> Optional[VPNProfile]:
        if self._selected_profile_id is not None:
            for profile in self._profiles:
                if profile.id == self._selected_profile_id:
                    return profile
        return self._profiles[0] if self._profiles else None

    def _refresh_header(self) -> None:
        state = self._state
        status_label = translate_status(state)
        if state.session and state.is_active_tunnel:
            elapsed = format_duration(state.session.connected_at)
            ip = state.session.assigned_ip or t("status.ip_pending")
            self._header_action.setText(
                f"{status_label}: {state.session.profile_name}"
            )
            self._details_action.setText(t("tray.details", ip=ip, elapsed=elapsed))
            self._details_action.setVisible(True)
            self._tray.setToolTip(
                t(
                    "tray.tooltip_active",
                    status=status_label,
                    profile=state.session.profile_name,
                    ip=ip,
                    elapsed=elapsed,
                )
            )
        else:
            self._header_action.setText(t("tray.status_prefix", status=status_label))
            self._details_action.setVisible(False)
            self._tray.setToolTip(t("tray.tooltip_idle", status=status_label))

    def _handle_primary_action(self) -> None:
        if self._state.is_active_tunnel or self._state.is_busy:
            self._on_disconnect()
            return
        target = self._selected_profile()
        if target is not None:
            self._on_connect_profile(target.id)

    def _handle_reconnect_action(self) -> None:
        if self._on_reconnect is not None and self._state.is_active_tunnel:
            self._on_reconnect()

    def _handle_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._on_toggle_window()

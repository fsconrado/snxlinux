"""Card superior de status da conexão, telemetria em tempo real e botão Conectar/Desconectar."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from snxlinux.core.i18n import t, translate_status
from snxlinux.core.models import ConnectionState, ConnectionStatus, VPNProfile
from snxlinux.ui.tray_controller import format_duration


class StatusCardWidget(QFrame):
    """Exibe status atual, botão principal, gateway, IP, interface, latência e cronômetro."""

    def __init__(
        self,
        on_connect_clicked: Callable[[], None],
        on_disconnect_clicked: Callable[[], None],
        on_reconnect_clicked: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("StatusCard")
        self._on_connect = on_connect_clicked
        self._on_disconnect = on_disconnect_clicked
        self._on_reconnect = on_reconnect_clicked

        self._state = ConnectionState.disconnected()
        self._selected_profile: Optional[VPNProfile] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Linha superior: badge + título + botão grande
        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        status_col = QVBoxLayout()
        status_col.setSpacing(4)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)
        self._dot = QLabel("●")
        self._dot.setStyleSheet("color: #EF4444; font-size: 16px;")
        badge_row.addWidget(self._dot)

        self._status_title = QLabel(t("status.disconnected"))
        self._status_title.setObjectName("StatusTitle")
        badge_row.addWidget(self._status_title)
        badge_row.addStretch(1)
        status_col.addLayout(badge_row)

        self._subtitle = QLabel(t("classic.status_select_hint"))
        self._subtitle.setObjectName("MutedText")
        self._subtitle.setWordWrap(True)
        status_col.addWidget(self._subtitle)

        top_row.addLayout(status_col, 1)

        self._reconnect_btn = QPushButton(f"↻ {t('action.reconnect')}")
        self._reconnect_btn.setObjectName("ReconnectButton")
        self._reconnect_btn.setToolTip(t("action.reconnect_tooltip"))
        self._reconnect_btn.setVisible(False)
        self._reconnect_btn.clicked.connect(self._handle_reconnect)
        top_row.addWidget(self._reconnect_btn)

        self._action_btn = QPushButton(t("action.connect"))
        self._action_btn.setObjectName("ConnectButton")
        self._action_btn.setMinimumWidth(160)
        self._action_btn.clicked.connect(self._handle_action)
        top_row.addWidget(self._action_btn)

        root.addLayout(top_row)

        # Grid de métricas
        metrics = QGridLayout()
        metrics.setHorizontalSpacing(12)
        metrics.setVerticalSpacing(4)

        self._gateway_title, self._gateway_val = self._add_metric(metrics, 0, t("metrics.gateway"))
        self._ip_title, self._ip_val = self._add_metric(metrics, 1, t("metrics.assigned_ip"))
        self._iface_title, self._iface_val = self._add_metric(metrics, 2, t("metrics.interface"))
        self._latency_title, self._latency_val = self._add_metric(metrics, 3, t("metrics.latency"))
        self._timer_title, self._timer_val = self._add_metric(metrics, 4, t("metrics.duration"))

        root.addLayout(metrics)

        # Banner de erro / aviso de degradação
        self._alert_box = QLabel("")
        self._alert_box.setObjectName("AlertError")
        self._alert_box.setWordWrap(True)
        self._alert_box.setVisible(False)
        root.addWidget(self._alert_box)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_elapsed)

        self.update_view(self._state, self._selected_profile)

    @staticmethod
    def _add_metric(grid: QGridLayout, col: int, title: str) -> tuple[QLabel, QLabel]:
        t_lbl = QLabel(title)
        t_lbl.setObjectName("MetricTitle")
        v_lbl = QLabel("—")
        v_lbl.setObjectName("MetricValue")
        grid.addWidget(t_lbl, 0, col)
        grid.addWidget(v_lbl, 1, col)
        return t_lbl, v_lbl

    def retranslate_ui(self) -> None:
        self._gateway_title.setText(t("metrics.gateway"))
        self._ip_title.setText(t("metrics.assigned_ip"))
        self._iface_title.setText(t("metrics.interface"))
        self._latency_title.setText(t("metrics.latency"))
        self._timer_title.setText(t("metrics.duration"))
        self._reconnect_btn.setText(f"↻ {t('action.reconnect')}")
        self._reconnect_btn.setToolTip(t("action.reconnect_tooltip"))
        self.update_view(self._state, self._selected_profile)

    def update_view(
        self,
        state: ConnectionState,
        selected_profile: Optional[VPNProfile],
    ) -> None:
        self._state = state
        self._selected_profile = selected_profile

        status = state.status
        if status == ConnectionStatus.CONNECTED:
            self._dot.setStyleSheet("color: #22C55E; font-size: 16px;")
            self._status_title.setText(translate_status(state, detailed=True))
            self._action_btn.setText(t("action.disconnect"))
            self._action_btn.setObjectName("DisconnectButton")
            self._action_btn.setEnabled(True)
            self._alert_box.setVisible(False)
        elif status == ConnectionStatus.DEGRADED:
            self._dot.setStyleSheet("color: #F59E0B; font-size: 16px;")
            self._status_title.setText(translate_status(state, detailed=True))
            self._action_btn.setText(t("action.disconnect"))
            self._action_btn.setObjectName("DisconnectButton")
            self._action_btn.setEnabled(True)
            self._alert_box.setObjectName("AlertWarning")
            self._alert_box.style().unpolish(self._alert_box)
            self._alert_box.style().polish(self._alert_box)
            self._alert_box.setText(state.degraded_reason or state.status_message)
            self._alert_box.setVisible(True)
        elif status in (
            ConnectionStatus.CONNECTING,
            ConnectionStatus.AWAITING_MFA,
            ConnectionStatus.RECONNECTING,
            ConnectionStatus.DISCONNECTING,
        ):
            self._dot.setStyleSheet("color: #F59E0B; font-size: 16px;")
            self._status_title.setText(translate_status(state, detailed=True))
            self._action_btn.setText(
                t("status.disconnecting")
                if status == ConnectionStatus.DISCONNECTING
                else t("common.cancel")
            )
            self._action_btn.setObjectName("BusyButton")
            self._action_btn.setEnabled(status != ConnectionStatus.DISCONNECTING)
            self._alert_box.setVisible(False)
        elif status == ConnectionStatus.ERROR:
            self._dot.setStyleSheet("color: #EF4444; font-size: 16px;")
            self._status_title.setText(translate_status(state, detailed=True))
            self._action_btn.setText(t("action.connect"))
            self._action_btn.setObjectName("ConnectButton")
            self._action_btn.setEnabled(selected_profile is not None)
            if state.error:
                msg = f"<b>{state.error.title}:</b> {state.error.message}"
                if state.error.suggestion:
                    msg += f"<br><i>{t('banner.suggestion', suggestion=state.error.suggestion)}</i>"
                self._alert_box.setText(msg)
                self._alert_box.setObjectName("AlertError")
                self._alert_box.style().unpolish(self._alert_box)
                self._alert_box.style().polish(self._alert_box)
                self._alert_box.setVisible(True)
            else:
                self._alert_box.setVisible(False)
        else:
            self._dot.setStyleSheet("color: #EF4444; font-size: 16px;")
            self._status_title.setText(translate_status(state, detailed=True))
            self._action_btn.setText(t("action.connect"))
            self._action_btn.setObjectName("ConnectButton")
            self._action_btn.setEnabled(selected_profile is not None)
            self._alert_box.setVisible(False)

        # Reaplica estilo após troca dinâmica do objectName
        self._action_btn.style().unpolish(self._action_btn)
        self._action_btn.style().polish(self._action_btn)

        show_reconnect = state.is_active_tunnel
        self._reconnect_btn.setVisible(show_reconnect)
        self._reconnect_btn.setEnabled(show_reconnect and self._on_reconnect is not None)

        if state.session is not None and state.is_active_tunnel:
            s = state.session
            self._subtitle.setText(t("classic.status_active_profile", name=s.profile_name))
            self._gateway_val.setText(s.gateway_address or "—")
            self._ip_val.setText(s.assigned_ip or t("status.obtaining_ip"))
            self._iface_val.setText(s.interface_name or "—")
            self._latency_val.setText(
                f"{s.latency_ms:.1f} ms" if s.latency_ms is not None else "—"
            )
            if not self._timer.isActive():
                self._timer.start()
            self._update_elapsed()
        else:
            self._timer.stop()
            if selected_profile is not None:
                self._subtitle.setText(
                    t("classic.status_selected_profile", name=selected_profile.name)
                )
                self._gateway_val.setText(selected_profile.server_address or "—")
            else:
                self._subtitle.setText(t("classic.status_select_hint"))
                self._gateway_val.setText("—")
            self._ip_val.setText("—")
            self._iface_val.setText("—")
            self._latency_val.setText("—")
            self._timer_val.setText("00:00:00")

    def _update_elapsed(self) -> None:
        if self._state.session is not None and self._state.is_active_tunnel:
            self._timer_val.setText(format_duration(self._state.session.connected_at))

    def _handle_action(self) -> None:
        if self._state.is_active_tunnel or self._state.is_busy:
            self._on_disconnect()
        else:
            self._on_connect()

    def _handle_reconnect(self) -> None:
        if self._on_reconnect is not None and self._state.is_active_tunnel:
            self._on_reconnect()

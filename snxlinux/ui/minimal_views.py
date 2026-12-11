"""Alternativas de interface minimalista do SNXLinux (Cartões, Hero Ring e Barra Compacta)."""

from __future__ import annotations

from typing import Callable, Optional
from uuid import UUID

from PySide6.QtCore import QRectF, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QContextMenuEvent,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from snxlinux import APP_NAME
from snxlinux.core.i18n import t, translate_status
from snxlinux.core.models import (
    ActiveSessionInfo,
    ConnectionState,
    ConnectionStatus,
    SystemDiagnostics,
    VPNProfile,
)
from snxlinux.ui.tray_controller import format_duration
from snxlinux.ui.tray_icons import TrayIconVisual, render_shield_pixmap, visual_for_state


def _apply_alert_banner(label: QLabel, state: ConnectionState) -> None:
    """Atualiza banner de erro ou degradação compartilhado entre os modos minimalistas."""
    if state.status == ConnectionStatus.ERROR and state.error is not None:
        msg = f"<b>{state.error.title}:</b> {state.error.message}"
        if state.error.suggestion:
            msg += f"<br><i>{t('banner.suggestion', suggestion=state.error.suggestion)}</i>"
        label.setText(msg)
        label.setObjectName("AlertError")
        label.style().unpolish(label)
        label.style().polish(label)
        label.setVisible(True)
    elif state.status == ConnectionStatus.DEGRADED:
        label.setText(state.degraded_reason or state.status_message)
        label.setObjectName("AlertWarning")
        label.style().unpolish(label)
        label.style().polish(label)
        label.setVisible(True)
    else:
        label.setVisible(False)


def _rebuild_profile_combo(
    combo: QComboBox,
    profiles: list[VPNProfile],
    selected_id: Optional[UUID],
    active_id: Optional[UUID],
) -> None:
    """Sincroniza combo de perfis usando strings de UUID no UserData (compatível PySide6 6.12)."""
    blocker = QSignalBlocker(combo)
    try:
        combo.clear()
        if not profiles:
            combo.addItem(t("classic.no_profile_saved"), None)
            combo.setEnabled(False)
            return

        combo.setEnabled(True)
        selected_idx = 0
        for idx, profile in enumerate(profiles):
            label = f"● {profile.name}" if active_id == profile.id else profile.name
            combo.addItem(label, str(profile.id))
            if profile.id == selected_id:
                selected_idx = idx
        combo.setCurrentIndex(selected_idx)
    finally:
        del blocker


def _repolish(widget: QWidget, object_name: str) -> None:
    if widget.objectName() == object_name:
        return
    widget.setObjectName(object_name)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class ClampedContentWidget(QWidget):
    """Centraliza conteúdo respeitando largura máxima quando a janela é maximizada."""

    def __init__(
        self,
        inner_widget: QWidget,
        max_width: int = 580,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._max_width = max_width
        self._inner = inner_widget
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._layout.addWidget(inner_widget)

    @property
    def max_width(self) -> int:
        return self._max_width

    @property
    def side_margin(self) -> int:
        return self._layout.contentsMargins().left()

    def set_max_width(self, max_width: int) -> None:
        self._max_width = max_width
        self._update_margins()

    def _update_margins(self) -> None:
        side = max(0, (self.width() - self._max_width) // 2)
        self._layout.setContentsMargins(side, 0, side, 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_margins()


class StatusShieldBadge(QLabel):
    """Escudo vetorial colorido sincronizado com o ConnectionState."""

    def __init__(self, size: int = 28, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._size = size
        self._last_visual: Optional[TrayIconVisual] = None
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_connection_state(ConnectionState.disconnected())

    def set_connection_state(self, state: ConnectionState) -> None:
        visual = visual_for_state(state)
        if visual == self._last_visual:
            return
        self._last_visual = visual
        self.setPixmap(render_shield_pixmap(visual, self._size))


class SecurityShortcutButton(QAbstractButton):
    """Ícone discreto de escudo no topo (visível apenas se monitoramento ativo)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._is_dark = True
        self._alert_count = 0
        self.setFixedSize(28, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setVisible(False)
        self.retranslate_ui()

    @property
    def alert_count(self) -> int:
        return self._alert_count

    def set_dark_mode(self, is_dark: bool) -> None:
        if self._is_dark != is_dark:
            self._is_dark = is_dark
            self.update()

    def set_security_status(self, enabled: bool, alert_count: int = 0) -> None:
        self._alert_count = max(0, int(alert_count))
        self.setVisible(enabled)
        self.retranslate_ui()
        self.update()

    def retranslate_ui(self) -> None:
        if self._alert_count > 0:
            tip = t("nav.security_tooltip_alerts", count=self._alert_count)
        else:
            tip = t("nav.security_tooltip")
        self.setToolTip(tip)
        self.setAccessibleName(t("nav.security"))

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        if self._is_dark:
            bg = QColor("#232328") if self.underMouse() else QColor("#161618")
            border = QColor("#3F3F46") if self.underMouse() else QColor("#242428")
            stroke = QColor("#E4E4E7")
        else:
            bg = QColor("#E2E8F0") if self.underMouse() else QColor("#EEF2F6")
            border = QColor("#94A3B8") if self.underMouse() else QColor("#D5DCE6")
            stroke = QColor("#0F172A")

        painter.setBrush(bg)
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, 8.0, 8.0)

        # Silhueta discreta do escudo centralizada
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        shield = QPainterPath()
        shield.moveTo(cx, cy - 6.5)
        shield.lineTo(cx + 5.6, cy - 4.0)
        shield.lineTo(cx + 5.0, cy + 1.5)
        shield.quadTo(cx + 3.2, cy + 5.2, cx, cy + 7.0)
        shield.quadTo(cx - 3.2, cy + 5.2, cx - 5.0, cy + 1.5)
        shield.lineTo(cx - 5.6, cy - 4.0)
        shield.closeSubpath()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(
                stroke,
                1.5,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.drawPath(shield)

        # Indicador sutil no canto superior direito apenas quando houver alerta ativo
        if self._alert_count > 0:
            painter.setPen(QPen(bg, 1.2))
            painter.setBrush(QColor("#F59E0B"))
            painter.drawEllipse(QRectF(self.width() - 8.5, 2.5, 6.0, 6.0))
        painter.end()


class ToggleSwitch(QAbstractButton):
    """Switch estilo pílula desenhado com QPainter (off / busy / on)."""

    def __init__(
        self,
        width: int = 48,
        height: int = 26,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._visual_state = "off"
        self._is_dark = True
        self.setCheckable(True)
        self.setFixedSize(width, height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    @property
    def visual_state(self) -> str:
        return self._visual_state

    def set_dark_mode(self, is_dark: bool) -> None:
        if self._is_dark != is_dark:
            self._is_dark = is_dark
            self.update()

    def set_visual_state(self, state: str) -> None:
        normalized = state if state in ("off", "busy", "on") else "off"
        changed = self._visual_state != normalized
        self._visual_state = normalized
        blocker = QSignalBlocker(self)
        self.setChecked(normalized == "on")
        del blocker
        if changed:
            self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        radius = h / 2.0

        if self._visual_state == "on":
            track_color = QColor("#16A34A")
        elif self._visual_state == "busy":
            track_color = QColor("#F59E0B")
        else:
            track_color = QColor("#3F3F46") if self._is_dark else QColor("#CBD5E1")

        if not self.isEnabled():
            track_color.setAlpha(130)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(QRectF(0.0, 0.0, w, h), radius, radius)

        margin = 3.0
        knob_d = h - 2.0 * margin
        if self._visual_state == "on":
            knob_x = w - knob_d - margin
        elif self._visual_state == "busy":
            knob_x = (w - knob_d) / 2.0
        else:
            knob_x = margin

        # Sombra sutil do knob
        painter.setBrush(QColor(0, 0, 0, 35))
        painter.drawEllipse(QRectF(knob_x, margin + 0.8, knob_d, knob_d))

        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(knob_x, margin, knob_d, knob_d))
        painter.end()


class PowerRingButton(QAbstractButton):
    """Botão circular central estilo Power Ring (Alternativa B) com pulso quando ocupado."""

    def __init__(self, size: int = 118, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._visual_state = "disconnected"
        self._label_text = t("action.connect")
        self._is_dark = True
        self._pulse_phase = 0.0

        self.setFixedSize(size + 16, size + 16)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(80)
        self._pulse_timer.timeout.connect(self._advance_pulse)

    @property
    def visual_state(self) -> str:
        return self._visual_state

    @property
    def label_text(self) -> str:
        return self._label_text

    def set_dark_mode(self, is_dark: bool) -> None:
        if self._is_dark != is_dark:
            self._is_dark = is_dark
            self.update()

    def set_status(self, visual_state: str, label_text: str) -> None:
        self._visual_state = visual_state
        self._label_text = label_text
        if visual_state == "busy":
            if not self._pulse_timer.isActive():
                self._pulse_timer.start()
        else:
            self._pulse_timer.stop()
            self._pulse_phase = 0.0
        self.update()

    def _advance_pulse(self) -> None:
        self._pulse_phase = (self._pulse_phase + 0.14) % 1.0
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        cx = w / 2.0
        cy = h / 2.0
        pad = 9.0
        ring_rect = QRectF(pad, pad, w - 2.0 * pad, h - 2.0 * pad)

        if self._visual_state == "connected":
            accent = QColor("#16A34A")
            fg_color = QColor("#22C55E") if self._is_dark else QColor("#15803D")
        elif self._visual_state in ("busy", "degraded"):
            accent = QColor("#F59E0B")
            fg_color = QColor("#FBBF24") if self._is_dark else QColor("#D97706")
        else:
            accent = QColor("#EF4444")
            fg_color = QColor("#FAFAFA") if self._is_dark else QColor("#0F172A")

        if not self.isEnabled():
            accent.setAlpha(120)
            fg_color.setAlpha(120)

        # Halo animado apenas enquanto conectando / MFA / reconectando
        if self._visual_state == "busy":
            halo_expand = 2.0 + 5.0 * self._pulse_phase
            halo_alpha = int(170 * (1.0 - self._pulse_phase))
            halo_color = QColor(accent)
            halo_color.setAlpha(max(20, halo_alpha))
            painter.setPen(QPen(halo_color, 2.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(
                QRectF(
                    pad - halo_expand,
                    pad - halo_expand,
                    w - 2.0 * (pad - halo_expand),
                    h - 2.0 * (pad - halo_expand),
                )
            )

        bg_fill = QColor("#0A0A0C") if self._is_dark else QColor("#FFFFFF")
        if self.underMouse() and self.isEnabled():
            bg_fill = QColor("#161619") if self._is_dark else QColor("#F8FAFC")

        painter.setBrush(bg_fill)
        painter.setPen(QPen(accent, 4.0))
        painter.drawEllipse(ring_rect)

        # Ícone vetorial de energia centralizado acima do rótulo
        glyph_r = 16.0
        glyph_cy = cy - 11.0
        glyph_pen = QPen(
            fg_color,
            2.6,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(glyph_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        arc_rect = QRectF(cx - glyph_r, glyph_cy - glyph_r, glyph_r * 2.0, glyph_r * 2.0)
        painter.drawArc(arc_rect, 125 * 16, 290 * 16)
        painter.drawLine(int(cx), int(glyph_cy - glyph_r - 2.0), int(cx), int(glyph_cy - 1.0))

        # Rótulo de ação abaixo do ícone
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(fg_color)
        text_rect = QRectF(pad + 6.0, cy + 14.0, w - 2.0 * (pad + 6.0), 22.0)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignCenter,
            self._label_text.upper(),
        )
        painter.end()


class ProfileToggleCard(QFrame):
    """Cartão individual de perfil da Alternativa A (nome, host, editar e switch)."""

    def __init__(
        self,
        profile_id: UUID,
        on_select: Callable[[UUID], None],
        on_toggle: Callable[[UUID], None],
        on_edit: Callable[[UUID], None],
        on_duplicate: Callable[[UUID], None],
        on_delete: Callable[[UUID], None],
        on_reconnect: Optional[Callable[[UUID], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.profile_id = profile_id
        self._on_select = on_select
        self._on_toggle = on_toggle
        self._on_edit = on_edit
        self._on_duplicate = on_duplicate
        self._on_delete = on_delete
        self._on_reconnect = on_reconnect
        self._is_active_or_busy = False
        self._is_active = False

        self.setObjectName("ProfileCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.name_label = QLabel("")
        self.name_label.setObjectName("ProfileCardTitle")
        text_col.addWidget(self.name_label)

        self.host_label = QLabel("")
        self.host_label.setObjectName("ProfileCardHost")
        text_col.addWidget(self.host_label)
        top_row.addLayout(text_col, 1)

        self.reconnect_btn = QPushButton("↻")
        self.reconnect_btn.setObjectName("IconToolButton")
        self.reconnect_btn.setFixedSize(28, 28)
        self.reconnect_btn.setToolTip(t("action.reconnect_profile_tooltip"))
        self.reconnect_btn.setVisible(False)
        self.reconnect_btn.clicked.connect(self._handle_reconnect)
        top_row.addWidget(self.reconnect_btn)

        self.edit_btn = QPushButton("✎")
        self.edit_btn.setObjectName("IconToolButton")
        self.edit_btn.setFixedSize(28, 28)
        self.edit_btn.setToolTip(t("cards.edit_tooltip"))
        self.edit_btn.clicked.connect(lambda: self._on_edit(self.profile_id))
        top_row.addWidget(self.edit_btn)

        self.toggle_switch = ToggleSwitch(width=48, height=26)
        self.toggle_switch.setToolTip(t("action.toggle_profile_tooltip"))
        self.toggle_switch.clicked.connect(lambda _c=False: self._on_toggle(self.profile_id))
        top_row.addWidget(self.toggle_switch)

        root.addLayout(top_row)

        # Telemetria inline exibida apenas quando o cartão está conectado/degradado
        self.stats_widget = QWidget()
        self.stats_widget.setVisible(False)
        stats_layout = QVBoxLayout(self.stats_widget)
        stats_layout.setContentsMargins(0, 0, 0, 0)
        stats_layout.setSpacing(8)

        divider = QFrame()
        divider.setObjectName("CardDivider")
        divider.setFixedHeight(1)
        stats_layout.addWidget(divider)

        cols = QHBoxLayout()
        cols.setSpacing(10)

        self._ip_title, self.ip_label = self._add_stat_col(cols, t("metrics.tunnel_ip"))
        self._iface_title, self.iface_label = self._add_stat_col(cols, t("metrics.interface"))
        self._timer_title, self.timer_label = self._add_stat_col(cols, t("metrics.duration"))
        stats_layout.addLayout(cols)

        root.addWidget(self.stats_widget)

    @staticmethod
    def _add_stat_col(row: QHBoxLayout, title: str) -> tuple[QLabel, QLabel]:
        col = QVBoxLayout()
        col.setSpacing(1)
        t_lbl = QLabel(title)
        t_lbl.setObjectName("MetricTitle")
        v_lbl = QLabel("—")
        v_lbl.setObjectName("MonoMetric")
        col.addWidget(t_lbl)
        col.addWidget(v_lbl)
        row.addLayout(col, 1)
        return t_lbl, v_lbl

    def retranslate_ui(self) -> None:
        self.reconnect_btn.setToolTip(t("action.reconnect_profile_tooltip"))
        self.edit_btn.setToolTip(t("cards.edit_tooltip"))
        self.toggle_switch.setToolTip(t("action.toggle_profile_tooltip"))
        self._ip_title.setText(t("metrics.tunnel_ip"))
        self._iface_title.setText(t("metrics.interface"))
        self._timer_title.setText(t("metrics.duration"))

    def set_dark_mode(self, is_dark: bool) -> None:
        self.toggle_switch.set_dark_mode(is_dark)

    def update_card(
        self,
        profile: VPNProfile,
        is_selected: bool,
        is_active: bool,
        is_busy: bool,
        session: Optional[ActiveSessionInfo],
    ) -> None:
        self.name_label.setText(profile.name)
        host_text = profile.server_address.strip() or t("cards.no_server")
        if is_selected and not (is_active or is_busy):
            host_text = t("cards.selected_suffix", host=host_text)
        self.host_label.setText(host_text)
        self.toggle_switch.setAccessibleName(t("action.connect_profile", name=profile.name))
        self._is_active_or_busy = is_active or is_busy
        self._is_active = is_active
        self.reconnect_btn.setVisible(is_active)
        self.reconnect_btn.setEnabled(is_active and self._on_reconnect is not None)

        if is_active:
            _repolish(self, "ProfileCardActive")
            self.toggle_switch.set_visual_state("on")
            self.toggle_switch.setEnabled(True)
            self.stats_widget.setVisible(True)
            if session is not None:
                self.ip_label.setText(session.assigned_ip or t("status.obtaining_ip"))
                self.iface_label.setText(session.interface_name or "—")
                self.timer_label.setText(format_duration(session.connected_at))
        elif is_busy:
            _repolish(self, "ProfileCardBusy")
            self.toggle_switch.set_visual_state("busy")
            self.toggle_switch.setEnabled(True)
            self.stats_widget.setVisible(False)
        else:
            _repolish(self, "ProfileCard")
            self.toggle_switch.set_visual_state("off")
            self.toggle_switch.setEnabled(True)
            self.stats_widget.setVisible(False)
            self.ip_label.setText("—")
            self.iface_label.setText("—")
            self.timer_label.setText("00:00:00")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_select(self.profile_id)
        super().mousePressEvent(event)

    def _handle_reconnect(self) -> None:
        if self._on_reconnect is not None and self._is_active:
            self._on_reconnect(self.profile_id)

    def _build_context_menu(self) -> QMenu:
        menu = QMenu(self)
        toggle_act = QAction(
            t("action.disconnect") if self._is_active_or_busy else t("action.connect"),
            menu,
        )
        toggle_act.triggered.connect(lambda: self._on_toggle(self.profile_id))
        menu.addAction(toggle_act)

        if self._is_active and self._on_reconnect is not None:
            reconnect_act = QAction(t("action.reconnect"), menu)
            reconnect_act.triggered.connect(self._handle_reconnect)
            menu.addAction(reconnect_act)

        edit_act = QAction(t("cards.edit_tooltip"), menu)
        edit_act.triggered.connect(lambda: self._on_edit(self.profile_id))
        menu.addAction(edit_act)

        dup_act = QAction(t("common.duplicate"), menu)
        dup_act.triggered.connect(lambda: self._on_duplicate(self.profile_id))
        menu.addAction(dup_act)

        menu.addSeparator()
        del_act = QAction(t("common.delete"), menu)
        del_act.triggered.connect(lambda: self._on_delete(self.profile_id))
        menu.addAction(del_act)
        return menu

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._build_context_menu().exec(event.globalPos())


class ProfileCardsView(QWidget):
    """Alternativa A — Cartões Minimalistas com Switch individual."""

    def __init__(
        self,
        on_select_profile: Callable[[UUID], None],
        on_toggle_profile: Callable[[UUID], None],
        on_edit_profile: Callable[[UUID], None],
        on_duplicate_profile: Callable[[UUID], None],
        on_delete_profile: Callable[[UUID], None],
        on_new_profile: Callable[[], None],
        on_open_logs: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_open_about: Callable[[], None],
        on_open_appearance: Optional[Callable[[QWidget], None]] = None,
        on_reconnect_profile: Optional[Callable[[UUID], None]] = None,
        on_open_security: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._on_select_profile = on_select_profile
        self._on_toggle_profile = on_toggle_profile
        self._on_edit_profile = on_edit_profile
        self._on_duplicate_profile = on_duplicate_profile
        self._on_delete_profile = on_delete_profile
        self._on_reconnect_profile = on_reconnect_profile
        self._cards: dict[UUID, ProfileToggleCard] = {}
        self._card_order: list[UUID] = []
        self._state = ConnectionState.disconnected()
        self._diagnostics = SystemDiagnostics(snxctl_found=False, daemon_running=False)
        self._mock_mode = False
        self._is_dark = True

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Cabeçalho
        header = QFrame()
        header.setObjectName("MinimalHeader")
        h_outer = QVBoxLayout(header)
        h_outer.setContentsMargins(0, 0, 0, 0)
        h_outer.setSpacing(0)

        header_inner = QWidget()
        h_layout = QHBoxLayout(header_inner)
        h_layout.setContentsMargins(14, 11, 14, 11)
        h_layout.setSpacing(8)

        self.shield_badge = StatusShieldBadge(28)
        h_layout.addWidget(self.shield_badge)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title_lbl = QLabel(APP_NAME)
        title_lbl.setObjectName("ProfileCardTitle")
        title_col.addWidget(title_lbl)

        self.subtitle_label = QLabel(t("status.disconnected"))
        self.subtitle_label.setObjectName("MutedText")
        title_col.addWidget(self.subtitle_label)
        h_layout.addLayout(title_col, 1)

        self.visual_btn = QPushButton(t("ui.visual_btn"))
        self.visual_btn.setObjectName("CompactChipButton")
        self.visual_btn.setToolTip(t("ui.visual_tooltip"))
        if on_open_appearance is not None:
            self.visual_btn.clicked.connect(
                lambda _c=False, cb=on_open_appearance, b=self.visual_btn: cb(b)
            )
        h_layout.addWidget(self.visual_btn)

        self.security_btn = SecurityShortcutButton()
        if on_open_security is not None:
            self.security_btn.clicked.connect(lambda _c=False, cb=on_open_security: cb())
        h_layout.addWidget(self.security_btn)

        self.add_btn = self._tool_btn("+", t("cards.new_tooltip"), on_new_profile)
        self.logs_btn = self._tool_btn("≡", t("cards.logs_tooltip"), on_open_logs)
        self.settings_btn = self._tool_btn("⚙", t("nav.settings"), on_open_settings)
        self.about_btn = self._tool_btn("i", t("nav.about_app", app=APP_NAME), on_open_about)
        for btn in (self.add_btn, self.logs_btn, self.settings_btn, self.about_btn):
            h_layout.addWidget(btn)

        h_outer.addWidget(ClampedContentWidget(header_inner, max_width=640))
        root.addWidget(header)

        # Corpo rolável de cartões (centralizado quando maximizado)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_content = QWidget()
        body = QVBoxLayout(scroll_content)
        body.setContentsMargins(14, 12, 14, 12)
        body.setSpacing(10)

        self._section_lbl = QLabel(t("cards.section_title"))
        self._section_lbl.setObjectName("MetricTitle")
        body.addWidget(self._section_lbl)

        self.alert_label = QLabel("")
        self.alert_label.setObjectName("AlertError")
        self.alert_label.setWordWrap(True)
        self.alert_label.setVisible(False)
        body.addWidget(self.alert_label)

        self._cards_layout = QVBoxLayout()
        self._cards_layout.setSpacing(9)
        body.addLayout(self._cards_layout)

        self._empty_box = QFrame()
        self._empty_box.setObjectName("ProfileCard")
        empty_layout = QVBoxLayout(self._empty_box)
        empty_layout.setContentsMargins(16, 20, 16, 20)
        empty_layout.setSpacing(10)
        self._empty_lbl = QLabel(t("cards.empty_label"))
        self._empty_lbl.setObjectName("MutedText")
        self._empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self._empty_lbl)
        self._empty_btn = QPushButton(t("cards.empty_create_btn"))
        self._empty_btn.setObjectName("PrimaryButton")
        self._empty_btn.clicked.connect(on_new_profile)
        empty_layout.addWidget(self._empty_btn, 0, Qt.AlignmentFlag.AlignCenter)
        self._empty_box.setVisible(False)
        body.addWidget(self._empty_box)

        body.addStretch(1)
        scroll.setWidget(ClampedContentWidget(scroll_content, max_width=580))
        root.addWidget(scroll, 1)

        # Rodapé discreto
        footer = QFrame()
        footer.setObjectName("MinimalFooter")
        f_outer = QVBoxLayout(footer)
        f_outer.setContentsMargins(0, 0, 0, 0)
        f_outer.setSpacing(0)

        footer_inner = QWidget()
        f_layout = QHBoxLayout(footer_inner)
        f_layout.setContentsMargins(14, 8, 14, 8)
        f_layout.setSpacing(8)

        self.daemon_label = QLabel(t("cards.daemon_checking"))
        self.daemon_label.setObjectName("MutedText")
        f_layout.addWidget(self.daemon_label, 1)

        self.latency_label = QLabel(t("cards.latency_none"))
        self.latency_label.setObjectName("MutedText")
        f_layout.addWidget(self.latency_label)

        f_outer.addWidget(ClampedContentWidget(footer_inner, max_width=640))
        root.addWidget(footer)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_active_timer)

    @staticmethod
    def _tool_btn(text: str, tooltip: str, callback: Callable[[], None]) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("IconToolButton")
        btn.setFixedSize(28, 28)
        btn.setToolTip(tooltip)
        btn.clicked.connect(callback)
        return btn

    def set_dark_mode(self, is_dark: bool) -> None:
        self._is_dark = is_dark
        self.security_btn.set_dark_mode(is_dark)
        for card in self._cards.values():
            card.set_dark_mode(is_dark)

    def set_security_status(self, enabled: bool, alert_count: int = 0) -> None:
        self.security_btn.set_security_status(enabled, alert_count)

    def retranslate_ui(self) -> None:
        self.visual_btn.setText(t("ui.visual_btn"))
        self.visual_btn.setToolTip(t("ui.visual_tooltip"))
        self.security_btn.retranslate_ui()
        self.add_btn.setToolTip(t("cards.new_tooltip"))
        self.logs_btn.setToolTip(t("cards.logs_tooltip"))
        self.settings_btn.setToolTip(t("nav.settings"))
        self.about_btn.setToolTip(t("nav.about_app", app=APP_NAME))
        self._section_lbl.setText(t("cards.section_title"))
        self._empty_lbl.setText(t("cards.empty_label"))
        self._empty_btn.setText(t("cards.empty_create_btn"))
        for card in self._cards.values():
            card.retranslate_ui()
        self._refresh_header_and_footer()

    def _refresh_header_and_footer(self) -> None:
        state = self._state
        if state.session is not None and state.is_active_tunnel:
            prefix = translate_status(state)
            self.subtitle_label.setText(f"{prefix} • {state.session.profile_name}")
            lat = state.session.latency_ms
            self.latency_label.setText(
                t("cards.latency_value", ms=f"{lat:.1f}")
                if lat is not None
                else t("cards.latency_none")
            )
        else:
            self.subtitle_label.setText(translate_status(state))
            self.latency_label.setText(t("cards.latency_none"))

        if self._mock_mode:
            self.daemon_label.setText(t("cards.daemon_mock"))
        elif self._diagnostics.is_healthy:
            ver = self._diagnostics.snxctl_version or "snxctl"
            self.daemon_label.setText(t("cards.daemon_active", ver=ver))
        elif self._diagnostics.snxctl_found:
            self.daemon_label.setText(t("cards.daemon_stopped"))
        else:
            self.daemon_label.setText(t("cards.daemon_missing"))

    def card_for_profile(self, profile_id: UUID) -> Optional[ProfileToggleCard]:
        return self._cards.get(profile_id)

    def update_view(
        self,
        profiles: list[VPNProfile],
        selected_id: Optional[UUID],
        active_id: Optional[UUID],
        state: ConnectionState,
        diagnostics: SystemDiagnostics,
        mock_mode: bool,
    ) -> None:
        self._state = state
        self._diagnostics = diagnostics
        self._mock_mode = mock_mode
        self.shield_badge.set_connection_state(state)
        _apply_alert_banner(self.alert_label, state)

        if state.session is not None and state.is_active_tunnel:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
        self._refresh_header_and_footer()

        desired_ids = [p.id for p in profiles]
        if desired_ids != self._card_order:
            self._rebuild_cards(profiles)

        self._empty_box.setVisible(not profiles)

        for profile in profiles:
            card = self._cards.get(profile.id)
            if card is None:
                continue
            is_target = active_id == profile.id
            card.update_card(
                profile=profile,
                is_selected=(profile.id == selected_id),
                is_active=is_target and state.is_active_tunnel,
                is_busy=is_target and state.is_busy,
                session=state.session if (is_target and state.is_active_tunnel) else None,
            )

    def _rebuild_cards(self, profiles: list[VPNProfile]) -> None:
        while self._cards_layout.count():
            item = self._cards_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        self._cards.clear()
        self._card_order = [p.id for p in profiles]
        for profile in profiles:
            card = ProfileToggleCard(
                profile_id=profile.id,
                on_select=self._on_select_profile,
                on_toggle=self._on_toggle_profile,
                on_edit=self._on_edit_profile,
                on_duplicate=self._on_duplicate_profile,
                on_delete=self._on_delete_profile,
                on_reconnect=self._on_reconnect_profile,
            )
            card.set_dark_mode(self._is_dark)
            self._cards[profile.id] = card
            self._cards_layout.addWidget(card)

    def _update_active_timer(self) -> None:
        session = self._state.session
        if session is None or not self._state.is_active_tunnel:
            return
        card = self._cards.get(session.profile_id)
        if card is not None:
            card.timer_label.setText(format_duration(session.connected_at))


class HeroRingView(QWidget):
    """Alternativa B — Hero Power Ring (Minimalista Zen com botão circular central)."""

    def __init__(
        self,
        on_profile_changed: Callable[[UUID], None],
        on_toggle_connect: Callable[[], None],
        on_new_profile: Callable[[], None],
        on_edit_profile: Callable[[], None],
        on_open_logs: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_open_about: Callable[[], None],
        on_open_appearance: Optional[Callable[[QWidget], None]] = None,
        on_reconnect: Optional[Callable[[], None]] = None,
        on_open_security: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._on_profile_changed = on_profile_changed
        self._on_reconnect = on_reconnect
        self._state = ConnectionState.disconnected()
        self._profiles: list[VPNProfile] = []
        self._selected_id: Optional[UUID] = None
        self._selected_profile: Optional[VPNProfile] = None
        self._active_id: Optional[UUID] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Barra superior
        header = QFrame()
        header.setObjectName("MinimalHeader")
        h_outer = QVBoxLayout(header)
        h_outer.setContentsMargins(0, 0, 0, 0)
        h_outer.setSpacing(0)

        header_inner = QWidget()
        h_layout = QHBoxLayout(header_inner)
        h_layout.setContentsMargins(14, 10, 14, 10)
        h_layout.setSpacing(8)

        self.shield_badge = StatusShieldBadge(24)
        h_layout.addWidget(self.shield_badge)

        title = QLabel(APP_NAME)
        title.setObjectName("ProfileCardTitle")
        h_layout.addWidget(title)

        h_layout.addStretch(1)

        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(135)
        self.profile_combo.currentIndexChanged.connect(self._handle_combo_changed)
        h_layout.addWidget(self.profile_combo)

        self.visual_btn = QPushButton(t("ui.visual_btn"))
        self.visual_btn.setObjectName("CompactChipButton")
        self.visual_btn.setToolTip(t("ui.visual_tooltip"))
        if on_open_appearance is not None:
            self.visual_btn.clicked.connect(
                lambda _c=False, cb=on_open_appearance, b=self.visual_btn: cb(b)
            )
        h_layout.addWidget(self.visual_btn)

        self.security_btn = SecurityShortcutButton()
        if on_open_security is not None:
            self.security_btn.clicked.connect(lambda _c=False, cb=on_open_security: cb())
        h_layout.addWidget(self.security_btn)

        self.add_btn = QPushButton("+")
        self.add_btn.setObjectName("IconToolButton")
        self.add_btn.setFixedSize(28, 28)
        self.add_btn.setToolTip(t("cards.new_tooltip"))
        self.add_btn.clicked.connect(on_new_profile)
        h_layout.addWidget(self.add_btn)

        h_outer.addWidget(ClampedContentWidget(header_inner, max_width=560))
        root.addWidget(header)

        # Área central Hero (vertical e horizontalmente centralizada ao maximizar)
        center_inner = QWidget()
        center = QVBoxLayout(center_inner)
        center.setContentsMargins(20, 20, 20, 18)
        center.setSpacing(12)

        self.power_btn = PowerRingButton(size=118)
        self.power_btn.clicked.connect(on_toggle_connect)
        center.addWidget(self.power_btn, 0, Qt.AlignmentFlag.AlignCenter)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self.status_label = QLabel(t("status.disconnected"))
        self.status_label.setObjectName("StatusTitle")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_col.addWidget(self.status_label)

        self.gateway_label = QLabel("—")
        self.gateway_label.setObjectName("ProfileCardHost")
        self.gateway_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_col.addWidget(self.gateway_label)

        self.timer_label = QLabel("00:00:00")
        self.timer_label.setObjectName("HeroTimer")
        self.timer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_col.addWidget(self.timer_label)
        center.addLayout(info_col)

        # Pílula de telemetria
        pill = QFrame()
        pill.setObjectName("TelemetryPill")
        pill_layout = QHBoxLayout(pill)
        pill_layout.setContentsMargins(12, 9, 12, 9)
        pill_layout.setSpacing(8)

        self._ip_title, self.ip_label = self._add_pill_col(pill_layout, t("metrics.ip"))
        pill_layout.addWidget(self._divider())
        self._iface_title, self.iface_label = self._add_pill_col(pill_layout, t("metrics.interface"))
        pill_layout.addWidget(self._divider())
        self._latency_title, self.latency_label = self._add_pill_col(pill_layout, t("metrics.latency"))

        center.addWidget(pill)

        self.reconnect_btn = QPushButton(f"↻ {t('action.reconnect')}")
        self.reconnect_btn.setObjectName("CompactChipButton")
        self.reconnect_btn.setToolTip(t("action.reconnect_tooltip"))
        self.reconnect_btn.setVisible(False)
        self.reconnect_btn.clicked.connect(self._handle_reconnect)
        center.addWidget(self.reconnect_btn, 0, Qt.AlignmentFlag.AlignCenter)

        self.alert_label = QLabel("")
        self.alert_label.setObjectName("AlertError")
        self.alert_label.setWordWrap(True)
        self.alert_label.setVisible(False)
        center.addWidget(self.alert_label)

        root.addStretch(1)
        root.addWidget(ClampedContentWidget(center_inner, max_width=440))
        root.addStretch(1)

        # Rodapé de ações rápidas
        footer = QFrame()
        footer.setObjectName("MinimalFooter")
        f_outer = QVBoxLayout(footer)
        f_outer.setContentsMargins(0, 0, 0, 0)
        f_outer.setSpacing(0)

        footer_inner = QWidget()
        f_layout = QHBoxLayout(footer_inner)
        f_layout.setContentsMargins(12, 9, 12, 9)
        f_layout.setSpacing(6)

        self._footer_buttons: list[tuple[QPushButton, str]] = []
        for key, cb in (
            ("hero.footer_profile", on_edit_profile),
            ("hero.footer_logs", on_open_logs),
            ("hero.footer_config", on_open_settings),
            ("hero.footer_about", on_open_about),
        ):
            btn = QPushButton(t(key))
            btn.setObjectName("FooterActionButton")
            btn.clicked.connect(cb)
            f_layout.addWidget(btn, 1)
            self._footer_buttons.append((btn, key))

        f_outer.addWidget(ClampedContentWidget(footer_inner, max_width=520))
        root.addWidget(footer)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_elapsed)

    @staticmethod
    def _add_pill_col(row: QHBoxLayout, title: str) -> tuple[QLabel, QLabel]:
        col = QVBoxLayout()
        col.setSpacing(1)
        t_lbl = QLabel(title)
        t_lbl.setObjectName("MetricTitle")
        t_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v_lbl = QLabel("—")
        v_lbl.setObjectName("MonoMetric")
        v_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(t_lbl)
        col.addWidget(v_lbl)
        row.addLayout(col, 1)
        return t_lbl, v_lbl

    @staticmethod
    def _divider() -> QFrame:
        div = QFrame()
        div.setObjectName("VerticalDivider")
        div.setFixedWidth(1)
        div.setMinimumHeight(26)
        return div

    def set_dark_mode(self, is_dark: bool) -> None:
        self.power_btn.set_dark_mode(is_dark)
        self.security_btn.set_dark_mode(is_dark)

    def set_security_status(self, enabled: bool, alert_count: int = 0) -> None:
        self.security_btn.set_security_status(enabled, alert_count)

    def retranslate_ui(self) -> None:
        self.visual_btn.setText(t("ui.visual_btn"))
        self.visual_btn.setToolTip(t("ui.visual_tooltip"))
        self.security_btn.retranslate_ui()
        self.add_btn.setToolTip(t("cards.new_tooltip"))
        self._ip_title.setText(t("metrics.ip"))
        self._iface_title.setText(t("metrics.interface"))
        self._latency_title.setText(t("metrics.latency"))
        self.reconnect_btn.setText(f"↻ {t('action.reconnect')}")
        self.reconnect_btn.setToolTip(t("action.reconnect_tooltip"))
        for btn, key in self._footer_buttons:
            btn.setText(t(key))
        self.update_view(
            self._profiles,
            self._selected_id,
            self._selected_profile,
            self._active_id,
            self._state,
        )

    def _handle_combo_changed(self, _idx: int) -> None:
        raw_id = self.profile_combo.currentData()
        if raw_id:
            self._on_profile_changed(UUID(str(raw_id)))

    def _handle_reconnect(self) -> None:
        if self._on_reconnect is not None and self._state.is_active_tunnel:
            self._on_reconnect()

    def update_view(
        self,
        profiles: list[VPNProfile],
        selected_id: Optional[UUID],
        selected_profile: Optional[VPNProfile],
        active_id: Optional[UUID],
        state: ConnectionState,
    ) -> None:
        self._profiles = list(profiles)
        self._selected_id = selected_id
        self._selected_profile = selected_profile
        self._active_id = active_id
        self._state = state
        self.shield_badge.set_connection_state(state)
        _rebuild_profile_combo(self.profile_combo, profiles, selected_id, active_id)
        _apply_alert_banner(self.alert_label, state)
        self.reconnect_btn.setVisible(state.is_active_tunnel)
        self.reconnect_btn.setEnabled(
            state.is_active_tunnel and self._on_reconnect is not None
        )

        status = state.status
        if status == ConnectionStatus.CONNECTED:
            self.power_btn.set_status("connected", t("action.disconnect"))
            self.power_btn.setEnabled(True)
            self.status_label.setText(translate_status(state, detailed=True))
        elif status == ConnectionStatus.DEGRADED:
            self.power_btn.set_status("degraded", t("action.disconnect"))
            self.power_btn.setEnabled(True)
            self.status_label.setText(translate_status(state, detailed=True))
        elif state.is_busy:
            btn_lbl = (
                t("status.leaving")
                if status == ConnectionStatus.DISCONNECTING
                else t("common.cancel")
            )
            self.power_btn.set_status("busy", btn_lbl)
            self.power_btn.setEnabled(status != ConnectionStatus.DISCONNECTING)
            self.status_label.setText(translate_status(state, detailed=True))
        elif status == ConnectionStatus.ERROR:
            self.power_btn.set_status("error", t("action.connect"))
            self.power_btn.setEnabled(selected_profile is not None)
            self.status_label.setText(translate_status(state, detailed=True))
        else:
            self.power_btn.set_status("disconnected", t("action.connect"))
            self.power_btn.setEnabled(selected_profile is not None)
            self.status_label.setText(translate_status(state, detailed=True))

        if state.session is not None and state.is_active_tunnel:
            s = state.session
            self.gateway_label.setText(s.gateway_address or "—")
            self.ip_label.setText(s.assigned_ip or t("status.obtaining_ip"))
            self.iface_label.setText(s.interface_name or "—")
            self.latency_label.setText(
                f"{s.latency_ms:.1f} ms" if s.latency_ms is not None else "—"
            )
            if not self._timer.isActive():
                self._timer.start()
            self._update_elapsed()
        else:
            self._timer.stop()
            gw = selected_profile.server_address.strip() if selected_profile else ""
            self.gateway_label.setText(gw or t("hero.no_profile"))
            self.ip_label.setText("—")
            self.iface_label.setText("—")
            self.latency_label.setText("—")
            self.timer_label.setText("00:00:00")

    def _update_elapsed(self) -> None:
        if self._state.session is not None and self._state.is_active_tunnel:
            self.timer_label.setText(format_duration(self._state.session.connected_at))


class CompactTabsView(QWidget):
    """Alternativa C — Barra Ultra-Compacta + Gaveta Expansível em Abas (Perfil | Logs)."""

    def __init__(
        self,
        on_profile_changed: Callable[[UUID], None],
        on_toggle_connect: Callable[[], None],
        on_new_profile: Callable[[], None],
        on_duplicate_profile: Callable[[], None],
        on_delete_profile: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_open_about: Callable[[], None],
        on_drawer_toggled: Callable[[bool], None],
        on_open_appearance: Optional[Callable[[QWidget], None]] = None,
        on_reconnect: Optional[Callable[[], None]] = None,
        on_open_security: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._on_profile_changed = on_profile_changed
        self._on_drawer_toggled = on_drawer_toggled
        self._on_reconnect = on_reconnect
        self._state = ConnectionState.disconnected()
        self._profiles: list[VPNProfile] = []
        self._selected_id: Optional[UUID] = None
        self._selected_profile: Optional[VPNProfile] = None
        self._active_id: Optional[UUID] = None
        self._drawer_expanded = False

        self._outer_layout = QVBoxLayout(self)
        self._outer_layout.setContentsMargins(8, 8, 8, 8)
        self._outer_layout.setSpacing(0)

        self._top_spacer = QWidget()
        self._top_spacer.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Expanding,
        )
        self._outer_layout.addWidget(self._top_spacer, 1)

        self._shell = QFrame()
        self._shell.setObjectName("CompactShell")
        shell_layout = QVBoxLayout(self._shell)
        shell_layout.setContentsMargins(1, 1, 1, 1)
        shell_layout.setSpacing(0)

        # Faixa principal ultra-compacta
        header = QFrame()
        header.setObjectName("MinimalHeader")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(14, 10, 14, 10)
        h_layout.setSpacing(10)

        self.shield_badge = StatusShieldBadge(32)
        h_layout.addWidget(self.shield_badge)

        mid_col = QVBoxLayout()
        mid_col.setSpacing(3)
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(180)
        self.profile_combo.currentIndexChanged.connect(self._handle_combo_changed)
        mid_col.addWidget(self.profile_combo)

        self.mini_status_label = QLabel(t("status.disconnected"))
        self.mini_status_label.setObjectName("ProfileCardHost")
        mid_col.addWidget(self.mini_status_label)
        h_layout.addLayout(mid_col, 1)

        self.reconnect_btn = QPushButton("↻")
        self.reconnect_btn.setObjectName("IconToolButton")
        self.reconnect_btn.setFixedSize(28, 28)
        self.reconnect_btn.setToolTip(t("action.reconnect_tooltip"))
        self.reconnect_btn.setVisible(False)
        self.reconnect_btn.clicked.connect(self._handle_reconnect)
        h_layout.addWidget(self.reconnect_btn)

        self.toggle_switch = ToggleSwitch(width=54, height=28)
        self.toggle_switch.setToolTip(t("action.toggle_vpn_tooltip"))
        self.toggle_switch.clicked.connect(lambda _c=False: on_toggle_connect())
        h_layout.addWidget(self.toggle_switch)

        self.expand_btn = QPushButton("▾")
        self.expand_btn.setObjectName("IconToolButton")
        self.expand_btn.setFixedSize(28, 28)
        self.expand_btn.setToolTip(t("compact.expand_tooltip"))
        self.expand_btn.clicked.connect(
            lambda: self.set_drawer_expanded(not self._drawer_expanded)
        )
        h_layout.addWidget(self.expand_btn)

        shell_layout.addWidget(header)

        # Sub-barra de telemetria rápida + atalhos
        sub_bar = QFrame()
        sub_bar.setObjectName("MinimalSubBar")
        s_layout = QHBoxLayout(sub_bar)
        s_layout.setContentsMargins(14, 7, 14, 7)
        s_layout.setSpacing(5)

        self.telemetry_summary_label = QLabel(
            t("compact.summary_format", ip="—", duration="00:00:00")
        )
        self.telemetry_summary_label.setObjectName("MutedText")
        s_layout.addWidget(self.telemetry_summary_label, 1)

        self.visual_btn = QPushButton(t("ui.visual_btn"))
        self.visual_btn.setObjectName("CompactChipButton")
        self.visual_btn.setToolTip(t("ui.visual_tooltip"))
        if on_open_appearance is not None:
            self.visual_btn.clicked.connect(
                lambda _c=False, cb=on_open_appearance, b=self.visual_btn: cb(b)
            )
        s_layout.addWidget(self.visual_btn)

        self.security_btn = SecurityShortcutButton()
        if on_open_security is not None:
            self.security_btn.clicked.connect(lambda _c=False, cb=on_open_security: cb())
        s_layout.addWidget(self.security_btn)

        self._add_chip = self._chip_btn("+", on_new_profile, tooltip=t("cards.new_tooltip"))
        self._edit_chip = self._chip_btn(
            t("compact.edit_chip"),
            lambda: self.set_drawer_expanded(True, 0),
        )
        self._logs_chip = self._chip_btn(
            t("nav.logs"),
            lambda: self.set_drawer_expanded(True, 1),
        )
        self._cfg_chip = self._chip_btn("⚙", on_open_settings, tooltip=t("nav.settings"))
        self._about_chip = self._chip_btn(
            "i",
            on_open_about,
            tooltip=t("nav.about_app", app=APP_NAME),
        )
        for btn in (
            self._add_chip,
            self._edit_chip,
            self._logs_chip,
            self._cfg_chip,
            self._about_chip,
        ):
            s_layout.addWidget(btn)

        shell_layout.addWidget(sub_bar)

        # Banner de erro/degradação visível mesmo com gaveta fechada
        self._alert_container = QWidget()
        alert_wrap = QVBoxLayout(self._alert_container)
        alert_wrap.setContentsMargins(12, 6, 12, 4)
        alert_wrap.setSpacing(0)
        self.alert_label = QLabel("")
        self.alert_label.setObjectName("AlertError")
        self.alert_label.setWordWrap(True)
        self.alert_label.setVisible(False)
        alert_wrap.addWidget(self.alert_label)
        self._alert_container.setVisible(False)
        shell_layout.addWidget(self._alert_container)

        # Gaveta expansível em abas (sem sidebar)
        self.drawer_container = QWidget()
        self.drawer_container.setVisible(False)
        drawer_layout = QVBoxLayout(self.drawer_container)
        drawer_layout.setContentsMargins(12, 10, 12, 12)
        drawer_layout.setSpacing(8)

        self.drawer_tabs = QTabWidget()

        # Aba 0: Perfil (ações de lista + slot para ProfileEditorWidget compartilhado)
        profile_tab = QWidget()
        p_tab_layout = QVBoxLayout(profile_tab)
        p_tab_layout.setContentsMargins(10, 10, 10, 10)
        p_tab_layout.setSpacing(8)

        p_actions = QHBoxLayout()
        p_actions.setSpacing(6)
        self._new_p_btn = QPushButton(t("common.new_profile"))
        self._new_p_btn.setObjectName("PrimaryButton")
        self._new_p_btn.clicked.connect(on_new_profile)
        p_actions.addWidget(self._new_p_btn)

        self.duplicate_btn = QPushButton(t("common.duplicate"))
        self.duplicate_btn.clicked.connect(on_duplicate_profile)
        p_actions.addWidget(self.duplicate_btn)

        self.delete_btn = QPushButton(t("common.delete"))
        self.delete_btn.setObjectName("DangerButton")
        self.delete_btn.clicked.connect(on_delete_profile)
        p_actions.addWidget(self.delete_btn)
        p_actions.addStretch(1)
        p_tab_layout.addLayout(p_actions)

        self.editor_slot = QWidget()
        self.editor_slot_layout = QVBoxLayout(self.editor_slot)
        self.editor_slot_layout.setContentsMargins(0, 0, 0, 0)
        self.editor_slot_layout.setSpacing(0)
        p_tab_layout.addWidget(self.editor_slot, 1)

        # Aba 1: Logs (slot para LogPanelWidget compartilhado)
        logs_tab = QWidget()
        l_tab_layout = QVBoxLayout(logs_tab)
        l_tab_layout.setContentsMargins(10, 10, 10, 10)
        l_tab_layout.setSpacing(0)
        self.logs_slot = QWidget()
        self.logs_slot_layout = QVBoxLayout(self.logs_slot)
        self.logs_slot_layout.setContentsMargins(0, 0, 0, 0)
        self.logs_slot_layout.setSpacing(0)
        l_tab_layout.addWidget(self.logs_slot, 1)

        self.drawer_tabs.addTab(profile_tab, t("nav.profile"))
        self.drawer_tabs.addTab(logs_tab, t("nav.logs"))
        drawer_layout.addWidget(self.drawer_tabs, 1)

        shell_layout.addWidget(self.drawer_container, 1)

        self._clamped_shell = ClampedContentWidget(self._shell, max_width=600)
        self._outer_layout.addWidget(self._clamped_shell, 0)

        self._bottom_spacer = QWidget()
        self._bottom_spacer.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Expanding,
        )
        self._outer_layout.addWidget(self._bottom_spacer, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_summary)

    @staticmethod
    def _chip_btn(
        text: str,
        callback: Callable[[], None],
        tooltip: Optional[str] = None,
    ) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("CompactChipButton")
        if tooltip:
            btn.setToolTip(tooltip)
        btn.clicked.connect(callback)
        return btn

    @property
    def is_drawer_expanded(self) -> bool:
        return self._drawer_expanded

    def set_dark_mode(self, is_dark: bool) -> None:
        self.toggle_switch.set_dark_mode(is_dark)
        self.security_btn.set_dark_mode(is_dark)

    def set_security_status(self, enabled: bool, alert_count: int = 0) -> None:
        self.security_btn.set_security_status(enabled, alert_count)

    def retranslate_ui(self) -> None:
        self.reconnect_btn.setToolTip(t("action.reconnect_tooltip"))
        self.toggle_switch.setToolTip(t("action.toggle_vpn_tooltip"))
        self.expand_btn.setToolTip(t("compact.expand_tooltip"))
        self.visual_btn.setText(t("ui.visual_btn"))
        self.visual_btn.setToolTip(t("ui.visual_tooltip"))
        self.security_btn.retranslate_ui()
        self._add_chip.setToolTip(t("cards.new_tooltip"))
        self._edit_chip.setText(t("compact.edit_chip"))
        self._logs_chip.setText(t("nav.logs"))
        self._cfg_chip.setToolTip(t("nav.settings"))
        self._about_chip.setToolTip(t("nav.about_app", app=APP_NAME))
        self._new_p_btn.setText(t("common.new_profile"))
        self.duplicate_btn.setText(t("common.duplicate"))
        self.delete_btn.setText(t("common.delete"))
        self.drawer_tabs.setTabText(0, t("nav.profile"))
        self.drawer_tabs.setTabText(1, t("nav.logs"))
        self.update_view(
            self._profiles,
            self._selected_id,
            self._selected_profile,
            self._active_id,
            self._state,
        )

    def set_drawer_expanded(
        self,
        expanded: bool,
        tab_index: Optional[int] = None,
        notify: bool = True,
    ) -> None:
        self._drawer_expanded = expanded
        self.drawer_container.setVisible(expanded)
        self._top_spacer.setVisible(not expanded)
        self._bottom_spacer.setVisible(not expanded)
        self._outer_layout.setStretchFactor(self._clamped_shell, 1 if expanded else 0)
        self._clamped_shell.set_max_width(800 if expanded else 600)
        self.expand_btn.setText("▴" if expanded else "▾")
        if expanded and tab_index is not None and 0 <= tab_index < self.drawer_tabs.count():
            self.drawer_tabs.setCurrentIndex(tab_index)
        if notify:
            self._on_drawer_toggled(expanded)

    def _handle_combo_changed(self, _idx: int) -> None:
        raw_id = self.profile_combo.currentData()
        if raw_id:
            self._on_profile_changed(UUID(str(raw_id)))

    def _handle_reconnect(self) -> None:
        if self._on_reconnect is not None and self._state.is_active_tunnel:
            self._on_reconnect()

    def update_view(
        self,
        profiles: list[VPNProfile],
        selected_id: Optional[UUID],
        selected_profile: Optional[VPNProfile],
        active_id: Optional[UUID],
        state: ConnectionState,
    ) -> None:
        self._profiles = list(profiles)
        self._selected_id = selected_id
        self._selected_profile = selected_profile
        self._active_id = active_id
        self._state = state
        self.shield_badge.set_connection_state(state)
        _rebuild_profile_combo(self.profile_combo, profiles, selected_id, active_id)
        _apply_alert_banner(self.alert_label, state)
        self.reconnect_btn.setVisible(state.is_active_tunnel)
        self.reconnect_btn.setEnabled(
            state.is_active_tunnel and self._on_reconnect is not None
        )
        self._alert_container.setVisible(not self.alert_label.isHidden())

        has_sel = selected_profile is not None
        self.duplicate_btn.setEnabled(has_sel)
        self.delete_btn.setEnabled(has_sel)

        if state.is_active_tunnel and state.session is not None:
            self.toggle_switch.set_visual_state("on")
            self.toggle_switch.setEnabled(True)
            s = state.session
            iface = s.interface_name or "—"
            lat = f" • {s.latency_ms:.1f} ms" if s.latency_ms is not None else ""
            prefix = translate_status(state)
            self.mini_status_label.setText(f"{prefix} • {iface}{lat}")
            if not self._timer.isActive():
                self._timer.start()
            self._update_summary()
        elif state.is_busy:
            self.toggle_switch.set_visual_state("busy")
            self.toggle_switch.setEnabled(state.status != ConnectionStatus.DISCONNECTING)
            self.mini_status_label.setText(translate_status(state))
            self._timer.stop()
            self.telemetry_summary_label.setText(t("compact.summary_connecting"))
        else:
            self._timer.stop()
            self.toggle_switch.set_visual_state("off")
            self.toggle_switch.setEnabled(has_sel)
            host = (
                selected_profile.server_address.strip()
                if selected_profile and selected_profile.server_address.strip()
                else t("compact.no_server_short")
            )
            self.mini_status_label.setText(f"{translate_status(state)} • {host}")
            self.telemetry_summary_label.setText(
                t("compact.summary_format", ip="—", duration="00:00:00")
            )

    def _update_summary(self) -> None:
        session = self._state.session
        if session is None or not self._state.is_active_tunnel:
            return
        ip = session.assigned_ip or t("status.obtaining_ip")
        self.telemetry_summary_label.setText(
            t(
                "compact.summary_format",
                ip=ip,
                duration=format_duration(session.connected_at),
            )
        )

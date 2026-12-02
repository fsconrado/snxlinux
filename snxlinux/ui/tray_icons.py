"""Geração dinâmica de ícones coloridos de escudo para a bandeja do sistema (System Tray)."""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from snxlinux.core.models import ConnectionState, ConnectionStatus


class TrayIconVisual(str, Enum):
    """Variações visuais exatas exigidas para a barra superior."""

    DISCONNECTED_RED = "disconnected_red"
    TRANSITION_ORANGE = "transition_orange"
    CONNECTED_GREEN_CHECK = "connected_green_check"
    ERROR_RED_X = "error_red_x"


_PALETTE: dict[TrayIconVisual, tuple[QColor, QColor]] = {
    TrayIconVisual.DISCONNECTED_RED: (QColor("#E53935"), QColor("#8E0000")),
    TrayIconVisual.TRANSITION_ORANGE: (QColor("#FB8C00"), QColor("#B25E00")),
    TrayIconVisual.CONNECTED_GREEN_CHECK: (QColor("#00C853"), QColor("#00600F")),
    TrayIconVisual.ERROR_RED_X: (QColor("#D32F2F"), QColor("#7F0000")),
}


def visual_for_state(state: ConnectionState) -> TrayIconVisual:
    """Mapeia `ConnectionState` para a cor e símbolo exatos do ícone."""
    if state.status == ConnectionStatus.CONNECTED:
        return TrayIconVisual.CONNECTED_GREEN_CHECK
    if state.status in (
        ConnectionStatus.CONNECTING,
        ConnectionStatus.RECONNECTING,
        ConnectionStatus.DISCONNECTING,
        ConnectionStatus.AWAITING_MFA,
        ConnectionStatus.DEGRADED,
    ):
        return TrayIconVisual.TRANSITION_ORANGE
    if state.status == ConnectionStatus.ERROR:
        return TrayIconVisual.ERROR_RED_X
    return TrayIconVisual.DISCONNECTED_RED


def render_shield_pixmap(visual: TrayIconVisual, size: int = 32) -> QPixmap:
    """Renderiza um escudo nítido com preenchimento colorido e símbolo opcional."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    s = float(size)
    shield = QPainterPath()
    shield.moveTo(s * 0.50, s * 0.08)
    shield.lineTo(s * 0.88, s * 0.22)
    shield.cubicTo(
        s * 0.88,
        s * 0.54,
        s * 0.74,
        s * 0.78,
        s * 0.50,
        s * 0.92,
    )
    shield.cubicTo(
        s * 0.26,
        s * 0.78,
        s * 0.12,
        s * 0.54,
        s * 0.12,
        s * 0.22,
    )
    shield.closeSubpath()

    fill_color, border_color = _PALETTE[visual]
    painter.setBrush(fill_color)
    painter.setPen(QPen(border_color, max(1.5, s * 0.06), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(shield)

    # Brilho sutil na metade superior para nitidez em painéis claros e escuros.
    highlight = QPainterPath()
    highlight.moveTo(s * 0.50, s * 0.14)
    highlight.lineTo(s * 0.80, s * 0.25)
    highlight.lineTo(s * 0.50, s * 0.48)
    highlight.lineTo(s * 0.20, s * 0.25)
    highlight.closeSubpath()
    painter.fillPath(highlight, QColor(255, 255, 255, 38))

    if visual == TrayIconVisual.CONNECTED_GREEN_CHECK:
        pen = QPen(
            QColor("#FFFFFF"),
            max(2.2, s * 0.11),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.drawLine(QPointF(s * 0.30, s * 0.52), QPointF(s * 0.44, s * 0.66))
        painter.drawLine(QPointF(s * 0.44, s * 0.66), QPointF(s * 0.72, s * 0.36))
    elif visual == TrayIconVisual.ERROR_RED_X:
        pen = QPen(
            QColor("#FFFFFF"),
            max(2.2, s * 0.11),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.drawLine(QPointF(s * 0.34, s * 0.36), QPointF(s * 0.66, s * 0.66))
        painter.drawLine(QPointF(s * 0.66, s * 0.36), QPointF(s * 0.34, s * 0.66))

    painter.end()
    return pixmap


def icon_for_state(state: ConnectionState) -> QIcon:
    """Retorna um `QIcon` multi-resolução para o estado atual."""
    visual = visual_for_state(state)
    icon = QIcon()
    for sz in (22, 32, 48, 64):
        icon.addPixmap(render_shield_pixmap(visual, sz))
    return icon

"""Geração dinâmica de ícones coloridos com cadeado estilizado para bandeja e barra de tarefas."""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from snxlinux.core.models import ConnectionState, ConnectionStatus


class TrayIconVisual(str, Enum):
    """Variações visuais de status exibidas na bandeja do sistema e na barra de tarefas."""

    DISCONNECTED_RED = "disconnected_red"
    TRANSITION_ORANGE = "transition_orange"
    CONNECTED_GREEN_CHECK = "connected_green_check"
    ERROR_RED_X = "error_red_x"


_PALETTE: dict[TrayIconVisual, tuple[QColor, QColor, QColor]] = {
    TrayIconVisual.DISCONNECTED_RED: (
        QColor("#F44336"),
        QColor("#C62828"),
        QColor("#7F0000"),
    ),
    TrayIconVisual.TRANSITION_ORANGE: (
        QColor("#FFA726"),
        QColor("#EF6C00"),
        QColor("#9A3F00"),
    ),
    TrayIconVisual.CONNECTED_GREEN_CHECK: (
        QColor("#00E676"),
        QColor("#00A844"),
        QColor("#005A1E"),
    ),
    TrayIconVisual.ERROR_RED_X: (
        QColor("#D32F2F"),
        QColor("#8E1515"),
        QColor("#5C0000"),
    ),
}


def visual_for_state(state: ConnectionState) -> TrayIconVisual:
    """Mapeia `ConnectionState` para a cor e estado do cadeado."""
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


def _build_shield_path(s: float) -> QPainterPath:
    shield = QPainterPath()
    shield.moveTo(s * 0.50, s * 0.06)
    shield.lineTo(s * 0.89, s * 0.21)
    shield.cubicTo(
        s * 0.89,
        s * 0.55,
        s * 0.74,
        s * 0.80,
        s * 0.50,
        s * 0.94,
    )
    shield.cubicTo(
        s * 0.26,
        s * 0.80,
        s * 0.11,
        s * 0.55,
        s * 0.11,
        s * 0.21,
    )
    shield.closeSubpath()
    return shield


def _build_vault_body_path(s: float, dy: float = 0.0) -> QPainterPath:
    """Corpo de cadeado estilizado em silhueta 'sculpted vault' acompanhando o escudo."""
    p = QPainterPath()
    # Topo levemente arqueado com ombros chanfrados
    p.moveTo(s * 0.34, s * 0.495 + dy)
    p.quadTo(s * 0.50, s * 0.470 + dy, s * 0.66, s * 0.495 + dy)
    p.cubicTo(
        s * 0.715,
        s * 0.505 + dy,
        s * 0.735,
        s * 0.545 + dy,
        s * 0.725,
        s * 0.600 + dy,
    )
    # Flanco direito afunilado até quilha inferior suave
    p.cubicTo(
        s * 0.712,
        s * 0.700 + dy,
        s * 0.630,
        s * 0.785 + dy,
        s * 0.500,
        s * 0.835 + dy,
    )
    # Flanco esquerdo simétrico
    p.cubicTo(
        s * 0.370,
        s * 0.785 + dy,
        s * 0.288,
        s * 0.700 + dy,
        s * 0.275,
        s * 0.600 + dy,
    )
    p.cubicTo(
        s * 0.265,
        s * 0.545 + dy,
        s * 0.285,
        s * 0.505 + dy,
        s * 0.340,
        s * 0.495 + dy,
    )
    p.closeSubpath()
    return p


def _build_shackle_path(visual: TrayIconVisual, s: float, dy: float = 0.0) -> QPainterPath:
    """Arco do cadeado: fechado (conectado), entreaberto (transição) ou aberto (desconectado/erro)."""
    shackle = QPainterPath()
    if visual == TrayIconVisual.CONNECTED_GREEN_CHECK:
        shackle.moveTo(s * 0.380, s * 0.505 + dy)
        shackle.lineTo(s * 0.380, s * 0.425 + dy)
        shackle.arcTo(
            QRectF(s * 0.380, s * 0.305 + dy, s * 0.240, s * 0.240),
            180.0,
            -180.0,
        )
        shackle.lineTo(s * 0.620, s * 0.505 + dy)
    elif visual == TrayIconVisual.TRANSITION_ORANGE:
        shackle.moveTo(s * 0.375, s * 0.505 + dy)
        shackle.lineTo(s * 0.375, s * 0.425 + dy)
        shackle.arcTo(
            QRectF(s * 0.375, s * 0.305 + dy, s * 0.245, s * 0.240),
            180.0,
            -165.0,
        )
    else:
        # Aberto com haste em arco contínuo suave e vão amplo acima do ombro direito
        shackle.moveTo(s * 0.370, s * 0.505 + dy)
        shackle.lineTo(s * 0.370, s * 0.425 + dy)
        shackle.cubicTo(
            s * 0.370,
            s * 0.285 + dy,
            s * 0.600,
            s * 0.285 + dy,
            s * 0.680,
            s * 0.385 + dy,
        )
    return shackle


def render_shield_pixmap(visual: TrayIconVisual, size: int = 32) -> QPixmap:
    """Renderiza escudo colorido com cadeado estilizado aberto/fechado e detalhes por estado."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    s = float(size)
    top_color, bottom_color, border_color = _PALETTE[visual]

    # 1. Escudo com gradiente vertical mantendo as cores de status
    shield = _build_shield_path(s)
    shield_grad = QLinearGradient(0.0, s * 0.06, 0.0, s * 0.94)
    shield_grad.setColorAt(0.0, top_color)
    shield_grad.setColorAt(1.0, bottom_color)

    painter.setBrush(shield_grad)
    painter.setPen(
        QPen(
            border_color,
            max(1.4, s * 0.055),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(shield)

    # Brilho sutil na metade superior para destacar em painéis escuros e claros
    sheen = QPainterPath()
    sheen.moveTo(s * 0.50, s * 0.11)
    sheen.lineTo(s * 0.83, s * 0.23)
    sheen.quadTo(s * 0.65, s * 0.44, s * 0.17, s * 0.40)
    sheen.lineTo(s * 0.17, s * 0.23)
    sheen.closeSubpath()
    painter.fillPath(sheen, QColor(255, 255, 255, 42))

    # 2. Cadeado estilizado (sombra sutil + arco + corpo "sculpted vault")
    shackle_w = max(2.0, s * 0.088)
    shadow_offset = max(0.7, s * 0.025)
    shadow_color = QColor(0, 0, 0, 75)

    shackle_shadow = _build_shackle_path(visual, s, dy=shadow_offset)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(
        QPen(
            shadow_color,
            shackle_w,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(shackle_shadow)

    body_shadow = _build_vault_body_path(s, dy=shadow_offset)
    painter.fillPath(body_shadow, shadow_color)

    shackle = _build_shackle_path(visual, s)
    painter.setPen(
        QPen(
            QColor("#F8FAFC"),
            shackle_w,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(shackle)

    body = _build_vault_body_path(s)
    body_grad = QLinearGradient(0.0, s * 0.47, 0.0, s * 0.84)
    body_grad.setColorAt(0.0, QColor("#FFFFFF"))
    body_grad.setColorAt(1.0, QColor("#DCE5F2"))
    painter.setBrush(body_grad)
    painter.setPen(
        QPen(
            border_color.darker(115),
            max(0.8, s * 0.022),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(body)

    # 3. Núcleo gravado dentro do corpo branco
    engraving = border_color
    if visual == TrayIconVisual.ERROR_RED_X:
        painter.setPen(
            QPen(
                engraving,
                max(1.8, s * 0.078),
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.drawLine(QPointF(s * 0.425, s * 0.585), QPointF(s * 0.575, s * 0.725))
        painter.drawLine(QPointF(s * 0.575, s * 0.585), QPointF(s * 0.425, s * 0.725))
    elif visual == TrayIconVisual.TRANSITION_ORANGE:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(engraving)
        r_dot = max(1.0, s * 0.036)
        for dx in (-0.095, 0.0, 0.095):
            painter.drawEllipse(QPointF(s * (0.50 + dx), s * 0.650), r_dot, r_dot)
    else:
        # Fechadura estilizada moderna (ponto + fenda afunilada)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(engraving)
        r_key = max(1.4, s * 0.056)
        painter.drawEllipse(QPointF(s * 0.500, s * 0.610), r_key, r_key)
        slot = QPainterPath()
        slot.moveTo(s * 0.472, s * 0.635)
        slot.lineTo(s * 0.528, s * 0.635)
        slot.lineTo(s * 0.516, s * 0.745)
        slot.lineTo(s * 0.484, s * 0.745)
        slot.closeSubpath()
        painter.drawPath(slot)

    painter.end()
    return pixmap


def icon_for_state(state: ConnectionState) -> QIcon:
    """Retorna um `QIcon` multi-resolução para o estado atual."""
    visual = visual_for_state(state)
    icon = QIcon()
    for sz in (22, 32, 48, 64, 128):
        icon.addPixmap(render_shield_pixmap(visual, sz))
    return icon

"""Geração dinâmica de ícones de cadeado-escudo estilizado para bandeja e barra de tarefas."""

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


def _build_shackle_path(visual: TrayIconVisual, s: float) -> QPainterPath:
    """Arco protagonista do cadeado: fechado, entreaberto ou amplamente aberto."""
    shackle = QPainterPath()
    if visual == TrayIconVisual.CONNECTED_GREEN_CHECK:
        shackle.moveTo(s * 0.28, s * 0.45)
        shackle.lineTo(s * 0.28, s * 0.30)
        shackle.arcTo(
            QRectF(s * 0.28, s * 0.09, s * 0.44, s * 0.42),
            180.0,
            -180.0,
        )
        shackle.lineTo(s * 0.72, s * 0.45)
    elif visual == TrayIconVisual.TRANSITION_ORANGE:
        shackle.moveTo(s * 0.27, s * 0.45)
        shackle.lineTo(s * 0.27, s * 0.30)
        shackle.arcTo(
            QRectF(s * 0.27, s * 0.09, s * 0.45, s * 0.40),
            180.0,
            -142.0,
        )
    else:
        shackle.moveTo(s * 0.26, s * 0.45)
        shackle.lineTo(s * 0.26, s * 0.29)
        shackle.cubicTo(
            s * 0.26,
            s * 0.065,
            s * 0.66,
            s * 0.055,
            s * 0.82,
            s * 0.22,
        )
    return shackle


def _build_plump_body_path(s: float) -> QPainterPath:
    """Corpo estilo 'squircle-cushion vault' largo e gordinho (~83% da largura)."""
    p = QPainterPath()
    # Topo levemente abobadado
    p.moveTo(s * 0.20, s * 0.425)
    p.quadTo(s * 0.50, s * 0.390, s * 0.80, s * 0.425)
    # Ombro direito arredondado
    p.cubicTo(
        s * 0.885,
        s * 0.435,
        s * 0.915,
        s * 0.485,
        s * 0.915,
        s * 0.565,
    )
    # Bochecha direita cheia
    p.cubicTo(
        s * 0.915,
        s * 0.775,
        s * 0.860,
        s * 0.895,
        s * 0.720,
        s * 0.928,
    )
    # Base acolchoada larga e macia
    p.quadTo(s * 0.50, s * 0.955, s * 0.280, s * 0.928)
    # Bochecha esquerda simétrica
    p.cubicTo(
        s * 0.140,
        s * 0.895,
        s * 0.085,
        s * 0.775,
        s * 0.085,
        s * 0.565,
    )
    # Ombro esquerdo simétrico
    p.cubicTo(
        s * 0.085,
        s * 0.485,
        s * 0.115,
        s * 0.435,
        s * 0.20,
        s * 0.425,
    )
    p.closeSubpath()
    return p


def _draw_keyhole(painter: QPainter, s: float, dy: float, color: QColor) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    r_head = max(2.1, s * 0.095)
    painter.drawEllipse(QPointF(s * 0.50, s * 0.625 + dy), r_head, r_head)

    stem = QPainterPath()
    stem.moveTo(s * 0.445, s * 0.665 + dy)
    stem.lineTo(s * 0.555, s * 0.665 + dy)
    stem.lineTo(s * 0.532, s * 0.825 + dy)
    stem.lineTo(s * 0.468, s * 0.825 + dy)
    stem.closeSubpath()
    painter.drawPath(stem)


def _draw_emblem(
    painter: QPainter,
    visual: TrayIconVisual,
    s: float,
    dy: float,
    color: QColor,
) -> None:
    if visual == TrayIconVisual.ERROR_RED_X:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(
                color,
                max(2.5, s * 0.112),
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.drawLine(
            QPointF(s * 0.36, s * 0.56 + dy),
            QPointF(s * 0.64, s * 0.80 + dy),
        )
        painter.drawLine(
            QPointF(s * 0.64, s * 0.56 + dy),
            QPointF(s * 0.36, s * 0.80 + dy),
        )
    elif visual == TrayIconVisual.TRANSITION_ORANGE:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        r_dot = max(1.5, s * 0.058)
        for dx in (-0.16, 0.0, 0.16):
            painter.drawEllipse(QPointF(s * (0.50 + dx), s * 0.680 + dy), r_dot, r_dot)
    else:
        _draw_keyhole(painter, s, dy, color)


def render_shield_pixmap(visual: TrayIconVisual, size: int = 32) -> QPixmap:
    """Renderiza cadeado estilizado protagonista (aberto/fechado) com as cores de status."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    s = float(size)
    top_color, bottom_color, border_color = _PALETTE[visual]

    # 1. Arco espesso de alto contraste em duas camadas (borda profunda + núcleo claro)
    shackle = _build_shackle_path(visual, s)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(
        QPen(
            border_color,
            max(3.6, s * 0.185),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(shackle)

    painter.setPen(
        QPen(
            QColor("#F8FAFC"),
            max(2.1, s * 0.110),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(shackle)

    # 2. Corpo gordinho do cadeado em silhueta squircle-cushion vault
    body = _build_plump_body_path(s)
    body_grad = QLinearGradient(0.0, s * 0.39, 0.0, s * 0.955)
    body_grad.setColorAt(0.0, top_color)
    body_grad.setColorAt(1.0, bottom_color)

    painter.setBrush(body_grad)
    painter.setPen(
        QPen(
            border_color,
            max(1.5, s * 0.055),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(body)

    # Brilho vítreo superior acompanhando toda a largura do corpo gordinho
    sheen = QPainterPath()
    sheen.moveTo(s * 0.20, s * 0.445)
    sheen.quadTo(s * 0.50, s * 0.415, s * 0.80, s * 0.445)
    sheen.cubicTo(s * 0.855, s * 0.458, s * 0.875, s * 0.495, s * 0.865, s * 0.555)
    sheen.quadTo(s * 0.50, s * 0.650, s * 0.135, s * 0.590)
    sheen.cubicTo(s * 0.125, s * 0.515, s * 0.145, s * 0.458, s * 0.20, s * 0.445)
    sheen.closeSubpath()
    painter.fillPath(sheen, QColor(255, 255, 255, 48))

    # 3. Emblema central luminoso com sombra suave
    shadow_dy = max(0.7, s * 0.025)
    _draw_emblem(painter, visual, s, shadow_dy, QColor(0, 0, 0, 72))
    _draw_emblem(painter, visual, s, 0.0, QColor("#FFFFFF"))

    painter.end()
    return pixmap


def icon_for_state(state: ConnectionState) -> QIcon:
    """Retorna um `QIcon` multi-resolução para o estado atual."""
    visual = visual_for_state(state)
    icon = QIcon()
    for sz in (22, 32, 48, 64, 128):
        icon.addPixmap(render_shield_pixmap(visual, sz))
    return icon

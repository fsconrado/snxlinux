"""Estilos e paletas visuais (Preto Minimalista e Claro/Nativo) do SNXLinux."""

from __future__ import annotations

from pathlib import Path

from snxlinux.core.models import UITheme

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def _asset(name: str) -> str:
    return (_ASSETS_DIR / name).as_posix()


_DARK_PALETTE: dict[str, str] = {
    "window_bg": "#000000",
    "sidebar_bg": "#070708",
    "surface": "#0C0C0E",
    "surface_2": "#161618",
    "card_bg": "#0D0D0F",
    "card_hover_bg": "#151518",
    "card_active_bg": "#07180E",
    "card_busy_bg": "#1A1406",
    "border": "#242428",
    "border_strong": "#3F3F46",
    "tab_pane_bg": "#0A0A0C",
    "about_card_bg": "#0C0C0E",
    "input_bg": "#070709",
    "input_disabled_bg": "#111114",
    "log_bg": "#050506",
    "fg": "#F4F4F5",
    "fg_strong": "#FFFFFF",
    "fg_body": "#E4E4E7",
    "fg_muted": "#A1A1AA",
    "fg_disabled": "#52525B",
    "accent": "#38BDF8",
    "primary_bg": "#0284C7",
    "primary_border": "#0EA5E9",
    "primary_hover": "#0369A1",
    "selected_bg": "#1D4ED8",
    "hover_bg": "#232328",
    "pressed_bg": "#09090B",
    "list_hover_bg": "#18181B",
    "btn_bg": "#161619",
    "btn_disabled_bg": "#0E0E10",
    "btn_disabled_border": "#1F1F23",
    "diag_bg": "#240B0B",
    "diag_border": "#EF4444",
    "diag_title": "#FECACA",
    "diag_text": "#FEE2E2",
    "mock_bg": "#0B1E2D",
    "mock_border": "#0EA5E9",
    "mock_text": "#7DD3FC",
    "alert_err_bg": "#1F0A0C",
    "alert_err_border": "#EF4444",
    "alert_err_fg": "#FECACA",
    "alert_warn_bg": "#211606",
    "alert_warn_border": "#F59E0B",
    "alert_warn_fg": "#FDE68A",
    "alert_info_bg": "#081C2C",
    "alert_info_border": "#0EA5E9",
    "alert_info_fg": "#BAE6FD",
    "chevron_up": _asset("chevron_up_dark.svg"),
    "chevron_down": _asset("chevron_down_dark.svg"),
    "check_icon": _asset("check_white.svg"),
}

_LIGHT_PALETTE: dict[str, str] = {
    "window_bg": "#F4F6F9",
    "sidebar_bg": "#E9EEF5",
    "surface": "#FFFFFF",
    "surface_2": "#EEF2F6",
    "card_bg": "#FFFFFF",
    "card_hover_bg": "#F8FAFC",
    "card_active_bg": "#F0FDF4",
    "card_busy_bg": "#FFFBEB",
    "border": "#D5DCE6",
    "border_strong": "#94A3B8",
    "tab_pane_bg": "#FFFFFF",
    "about_card_bg": "#F8FAFC",
    "input_bg": "#FFFFFF",
    "input_disabled_bg": "#F1F5F9",
    "log_bg": "#F8FAFC",
    "fg": "#0F172A",
    "fg_strong": "#0F172A",
    "fg_body": "#1E293B",
    "fg_muted": "#5B6B82",
    "fg_disabled": "#94A3B8",
    "accent": "#0284C7",
    "primary_bg": "#0284C7",
    "primary_border": "#0284C7",
    "primary_hover": "#0369A1",
    "selected_bg": "#2563EB",
    "hover_bg": "#E2E8F0",
    "pressed_bg": "#CBD5E1",
    "list_hover_bg": "#E2E8F0",
    "btn_bg": "#EEF2F6",
    "btn_disabled_bg": "#F1F5F9",
    "btn_disabled_border": "#E2E8F0",
    "diag_bg": "#FEF2F2",
    "diag_border": "#DC2626",
    "diag_title": "#991B1B",
    "diag_text": "#7F1D1D",
    "mock_bg": "#E0F2FE",
    "mock_border": "#0284C7",
    "mock_text": "#0369A1",
    "alert_err_bg": "#FEF2F2",
    "alert_err_border": "#DC2626",
    "alert_err_fg": "#991B1B",
    "alert_warn_bg": "#FFFBEB",
    "alert_warn_border": "#D97706",
    "alert_warn_fg": "#92400E",
    "alert_info_bg": "#EFF6FF",
    "alert_info_border": "#0284C7",
    "alert_info_fg": "#1E40AF",
    "chevron_up": _asset("chevron_up_light.svg"),
    "chevron_down": _asset("chevron_down_light.svg"),
    "check_icon": _asset("check_white.svg"),
}


def _build_stylesheet(p: dict[str, str]) -> str:
    return f"""
QMainWindow, QDialog, QWidget#CentralRoot, QWidget#SubViewPage {{
    background-color: {p['window_bg']};
    color: {p['fg']};
    font-family: "Inter", "Cantarell", "Noto Sans", "Ubuntu", sans-serif;
    font-size: 13px;
}}

QLabel {{
    color: {p['fg']};
    background-color: transparent;
}}

QWidget#Sidebar {{
    background-color: {p['sidebar_bg']};
    border-right: 1px solid {p['border']};
}}

QLabel#AppTitle {{
    color: {p['fg_strong']};
    font-size: 17px;
    font-weight: 700;
}}

QLabel#AppSubtitle, QLabel#MutedText {{
    color: {p['fg_muted']};
    font-size: 11px;
}}

QLabel#StatusTitle {{
    color: {p['fg_strong']};
    font-size: 16px;
    font-weight: 700;
}}

QListWidget#ProfileList {{
    background-color: transparent;
    border: none;
    outline: none;
    padding: 4px;
}}

QListWidget#ProfileList::item {{
    background-color: transparent;
    color: {p['fg_body']};
    border-radius: 8px;
    padding: 10px 10px;
    margin: 2px 0px;
}}

QListWidget#ProfileList::item:hover {{
    background-color: {p['list_hover_bg']};
}}

QListWidget#ProfileList::item:selected {{
    background-color: {p['selected_bg']};
    color: #FFFFFF;
    font-weight: 600;
}}

QFrame#StatusCard, QFrame#EditorCard, QFrame#LogCard {{
    background-color: {p['card_bg']};
    border: 1px solid {p['border']};
    border-radius: 12px;
}}

QFrame#MinimalHeader {{
    background-color: {p['surface']};
    border-bottom: 1px solid {p['border']};
}}

QFrame#MinimalSubBar {{
    background-color: {p['window_bg']};
    border-bottom: 1px solid {p['border']};
}}

QFrame#MinimalFooter {{
    background-color: {p['surface']};
    border-top: 1px solid {p['border']};
}}

QFrame#ProfileCard {{
    background-color: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 12px;
}}

QFrame#ProfileCard:hover {{
    background-color: {p['card_hover_bg']};
    border-color: {p['border_strong']};
}}

QFrame#ProfileCardActive {{
    background-color: {p['card_active_bg']};
    border: 1.5px solid #16A34A;
    border-radius: 12px;
}}

QFrame#ProfileCardBusy {{
    background-color: {p['card_busy_bg']};
    border: 1.5px solid #F59E0B;
    border-radius: 12px;
}}

QLabel#ProfileCardTitle {{
    color: {p['fg_strong']};
    font-size: 13px;
    font-weight: 700;
}}

QLabel#ProfileCardHost {{
    color: {p['fg_muted']};
    font-family: "JetBrains Mono", "Fira Code", "Ubuntu Mono", monospace;
    font-size: 11px;
}}

QLabel#MonoMetric {{
    color: {p['fg_strong']};
    font-family: "JetBrains Mono", "Fira Code", "Ubuntu Mono", monospace;
    font-size: 12px;
    font-weight: 600;
}}

QLabel#HeroTimer {{
    color: {p['fg_muted']};
    font-family: "JetBrains Mono", "Fira Code", "Ubuntu Mono", monospace;
    font-size: 19px;
    font-weight: 700;
}}

QFrame#TelemetryPill {{
    background-color: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 12px;
}}

QFrame#VerticalDivider, QFrame#CardDivider {{
    background-color: {p['border']};
    border: none;
}}

QFrame#DiagnosticsBanner {{
    background-color: {p['diag_bg']};
    border: 1px solid {p['diag_border']};
    border-radius: 10px;
}}

QLabel#DiagBannerTitle {{
    color: {p['diag_title']};
    font-weight: 700;
    font-size: 13px;
}}

QLabel#DiagBannerText {{
    color: {p['diag_text']};
    font-size: 12px;
}}

QFrame#MockBanner {{
    background-color: {p['mock_bg']};
    border: 1px solid {p['mock_border']};
    border-radius: 8px;
}}

QLabel#MockBannerText {{
    color: {p['mock_text']};
    font-weight: 600;
    font-size: 12px;
}}

QLabel#AlertError {{
    background-color: {p['alert_err_bg']};
    border: 1px solid {p['alert_err_border']};
    border-radius: 8px;
    padding: 8px 10px;
    color: {p['alert_err_fg']};
    font-size: 12px;
}}

QLabel#AlertWarning {{
    background-color: {p['alert_warn_bg']};
    border: 1px solid {p['alert_warn_border']};
    border-radius: 8px;
    padding: 8px 10px;
    color: {p['alert_warn_fg']};
    font-size: 12px;
}}

QLabel#AlertInfo {{
    background-color: {p['alert_info_bg']};
    border: 1px solid {p['alert_info_border']};
    border-radius: 8px;
    padding: 6px 10px;
    color: {p['alert_info_fg']};
    font-size: 12px;
}}

QLabel#SectionHeader {{
    color: {p['fg_strong']};
    font-size: 14px;
    font-weight: 700;
}}

QLabel#FieldLabel {{
    color: {p['fg_muted']};
    font-size: 12px;
    font-weight: 600;
}}

QLabel#MetricTitle {{
    color: {p['fg_muted']};
    font-size: 10px;
    font-weight: 600;
    text-transform: uppercase;
}}

QLabel#MetricValue {{
    color: {p['fg_strong']};
    font-size: 13px;
    font-weight: 600;
}}

QLabel#AboutTitle {{
    color: {p['fg_strong']};
    font-size: 18px;
    font-weight: 700;
}}

QLabel#AboutBody {{
    color: {p['fg_body']};
    font-size: 12px;
}}

QLineEdit, QSpinBox, QComboBox {{
    background-color: {p['input_bg']};
    color: {p['fg_strong']};
    border: 1px solid {p['border_strong']};
    border-radius: 7px;
    padding: 5px 10px;
    min-height: 22px;
}}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border: 1.5px solid {p['accent']};
}}

QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{
    background-color: {p['input_disabled_bg']};
    color: {p['fg_disabled']};
}}

QSpinBox {{
    padding: 5px 28px 5px 10px;
}}

QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    width: 24px;
    background-color: {p['surface_2']};
    border-left: 1px solid {p['border']};
}}

QSpinBox::up-button {{
    subcontrol-position: top right;
    border-top-right-radius: 6px;
    border-bottom: 1px solid {p['border']};
}}

QSpinBox::down-button {{
    subcontrol-position: bottom right;
    border-bottom-right-radius: 6px;
}}

QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {p['hover_bg']};
}}

QSpinBox::up-button:pressed, QSpinBox::down-button:pressed {{
    background-color: {p['pressed_bg']};
}}

QSpinBox::up-button:disabled, QSpinBox::down-button:disabled {{
    background-color: {p['input_disabled_bg']};
}}

QSpinBox::up-arrow {{
    image: url({p['chevron_up']});
    width: 11px;
    height: 11px;
}}

QSpinBox::down-arrow {{
    image: url({p['chevron_down']});
    width: 11px;
    height: 11px;
}}

QComboBox {{
    padding: 5px 26px 5px 10px;
}}

QComboBox::drop-down {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    border: none;
    width: 24px;
}}

QComboBox::down-arrow {{
    image: url({p['chevron_down']});
    width: 11px;
    height: 11px;
}}

QComboBox QAbstractItemView {{
    background-color: {p['surface']};
    color: {p['fg_strong']};
    selection-background-color: {p['selected_bg']};
    selection-color: #FFFFFF;
    border: 1px solid {p['border']};
}}

QCheckBox {{
    color: {p['fg_body']};
    spacing: 8px;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {p['border_strong']};
    background-color: {p['input_bg']};
}}

QCheckBox::indicator:checked {{
    background-color: {p['primary_border']};
    border-color: {p['accent']};
    image: url({p['check_icon']});
}}

QPushButton {{
    background-color: {p['btn_bg']};
    color: {p['fg']};
    border: 1px solid {p['border']};
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: {p['hover_bg']};
    border-color: {p['border_strong']};
}}

QPushButton:pressed {{
    background-color: {p['pressed_bg']};
}}

QPushButton:disabled {{
    background-color: {p['btn_disabled_bg']};
    color: {p['fg_disabled']};
    border-color: {p['btn_disabled_border']};
}}

QPushButton#IconToolButton {{
    background-color: {p['surface_2']};
    color: {p['fg']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 0px;
    font-size: 13px;
    font-weight: 700;
}}

QPushButton#IconToolButton:hover {{
    background-color: {p['hover_bg']};
    border-color: {p['border_strong']};
}}

QPushButton#FooterActionButton {{
    background-color: {p['surface_2']};
    color: {p['fg']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 6px 8px;
    font-size: 12px;
    font-weight: 600;
}}

QPushButton#FooterActionButton:hover {{
    background-color: {p['hover_bg']};
    border-color: {p['border_strong']};
}}

QPushButton#CompactChipButton {{
    background-color: {p['surface_2']};
    color: {p['fg']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}}

QPushButton#CompactChipButton:hover {{
    background-color: {p['hover_bg']};
}}

QPushButton#PrimaryButton {{
    background-color: {p['primary_bg']};
    border-color: {p['primary_border']};
    color: #FFFFFF;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {p['primary_hover']};
}}

QPushButton#ConnectButton {{
    background-color: #16A34A;
    border-color: #22C55E;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 700;
    padding: 10px 22px;
    border-radius: 9px;
}}

QPushButton#ConnectButton:hover {{
    background-color: #15803D;
}}

QPushButton#DisconnectButton {{
    background-color: #DC2626;
    border-color: #EF4444;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 700;
    padding: 10px 22px;
    border-radius: 9px;
}}

QPushButton#DisconnectButton:hover {{
    background-color: #B91C1C;
}}

QPushButton#ReconnectButton {{
    background-color: {p['btn_bg']};
    border-color: {p['border']};
    color: {p['fg']};
    font-size: 13px;
    font-weight: 700;
    padding: 10px 16px;
    border-radius: 9px;
}}

QPushButton#ReconnectButton:hover {{
    background-color: {p['hover_bg']};
    border-color: {p['border_strong']};
}}

QPushButton#ReconnectButton:pressed {{
    background-color: {p['pressed_bg']};
}}

QPushButton#BusyButton {{
    background-color: #D97706;
    border-color: #F59E0B;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 700;
    padding: 10px 22px;
    border-radius: 9px;
}}

QPushButton#DangerButton {{
    background-color: #991B1B;
    border-color: #DC2626;
    color: #FFFFFF;
}}

QPushButton#DangerButton:hover {{
    background-color: #B91C1C;
}}

QPushButton#SectionToggle {{
    background-color: transparent;
    border: 1px solid {p['border']};
    color: {p['accent']};
    text-align: left;
    padding: 7px 12px;
}}

QPushButton#SectionToggle:hover {{
    background-color: {p['surface_2']};
}}

QPlainTextEdit#LogOutput {{
    background-color: {p['log_bg']};
    color: {p['fg_body']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    font-family: "JetBrains Mono", "Fira Code", "Ubuntu Mono", monospace;
    font-size: 12px;
    padding: 6px;
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

QTabWidget::pane {{
    border: 1px solid {p['border']};
    border-radius: 10px;
    background-color: {p['tab_pane_bg']};
    top: -1px;
}}

QTabBar::tab {{
    background-color: {p['window_bg']};
    color: {p['fg_muted']};
    border: 1px solid {p['border']};
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 8px 16px;
    margin-right: 4px;
    font-weight: 600;
}}

QTabBar::tab:selected {{
    background-color: {p['tab_pane_bg']};
    color: {p['fg_strong']};
    border-color: {p['accent']};
}}

QFrame#AboutCard {{
    background-color: {p['about_card_bg']};
    border: 1px solid {p['border']};
    border-radius: 10px;
}}

QFrame#CompactShell {{
    background-color: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 14px;
}}

QFrame#CompactShell > QFrame#MinimalHeader {{
    border-top-left-radius: 13px;
    border-top-right-radius: 13px;
}}

QMenu {{
    background-color: {p['surface']};
    color: {p['fg']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 6px 4px;
}}

QMenu::item {{
    padding: 6px 24px 6px 12px;
    border-radius: 5px;
}}

QMenu::item:selected {{
    background-color: {p['selected_bg']};
    color: #FFFFFF;
}}

QMenu::item:disabled {{
    color: {p['fg_muted']};
    font-size: 11px;
    font-weight: 700;
}}

QMenu::separator {{
    height: 1px;
    background-color: {p['border']};
    margin: 5px 8px;
}}

QToolTip {{
    background-color: {p['surface']};
    color: {p['fg']};
    border: 1px solid {p['border_strong']};
    border-radius: 6px;
    padding: 4px 8px;
}}
"""


DARK_STYLESHEET = _build_stylesheet(_DARK_PALETTE)
LIGHT_STYLESHEET = _build_stylesheet(_LIGHT_PALETTE)
APP_STYLESHEET = DARK_STYLESHEET


def stylesheet_for_theme(theme: UITheme | str) -> str:
    """Retorna a folha de estilo QSS correspondente ao tema informado."""
    value = theme.value if isinstance(theme, UITheme) else str(theme)
    return LIGHT_STYLESHEET if value == UITheme.LIGHT.value else DARK_STYLESHEET

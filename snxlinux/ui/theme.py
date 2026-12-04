"""Estilos e paleta visual moderna do SNXLinux."""

from __future__ import annotations

APP_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0F172A;
    color: #E2E8F0;
    font-family: "Inter", "Cantarell", "Noto Sans", "Ubuntu", sans-serif;
    font-size: 13px;
}

QWidget#Sidebar {
    background-color: #111C33;
    border-right: 1px solid #1E293B;
}

QLabel#AppTitle {
    color: #F8FAFC;
    font-size: 17px;
    font-weight: 700;
}

QLabel#AppSubtitle {
    color: #94A3B8;
    font-size: 11px;
}

QListWidget#ProfileList {
    background-color: transparent;
    border: none;
    outline: none;
    padding: 4px;
}

QListWidget#ProfileList::item {
    background-color: transparent;
    color: #CBD5E1;
    border-radius: 8px;
    padding: 10px 10px;
    margin: 2px 0px;
}

QListWidget#ProfileList::item:hover {
    background-color: #1E293B;
}

QListWidget#ProfileList::item:selected {
    background-color: #1D4ED8;
    color: #FFFFFF;
    font-weight: 600;
}

QFrame#StatusCard, QFrame#EditorCard, QFrame#LogCard {
    background-color: #16223B;
    border: 1px solid #24324D;
    border-radius: 12px;
}

QFrame#DiagnosticsBanner {
    background-color: #3B1D1A;
    border: 1px solid #EF4444;
    border-radius: 10px;
}

QFrame#MockBanner {
    background-color: #172E46;
    border: 1px solid #0EA5E9;
    border-radius: 8px;
}

QLabel#SectionHeader {
    color: #F1F5F9;
    font-size: 14px;
    font-weight: 700;
}

QLabel#FieldLabel {
    color: #94A3B8;
    font-size: 12px;
    font-weight: 600;
}

QLabel#MetricTitle {
    color: #94A3B8;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
}

QLabel#MetricValue {
    color: #F8FAFC;
    font-size: 13px;
    font-weight: 600;
}

QLineEdit, QSpinBox, QComboBox {
    background-color: #0B1324;
    color: #F8FAFC;
    border: 1px solid #475569;
    border-radius: 7px;
    padding: 6px 10px;
    min-height: 22px;
}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
    border: 1.5px solid #38BDF8;
}

QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    background-color: #131D33;
    color: #64748B;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #0F172A;
    color: #F8FAFC;
    selection-background-color: #1D4ED8;
    border: 1px solid #334155;
}

QCheckBox {
    color: #E2E8F0;
    spacing: 8px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #0B1324;
}

QCheckBox::indicator:checked {
    background-color: #0EA5E9;
    border-color: #38BDF8;
}

QPushButton {
    background-color: #1E293B;
    color: #F1F5F9;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #283548;
    border-color: #475569;
}

QPushButton:pressed {
    background-color: #0F172A;
}

QPushButton:disabled {
    background-color: #172033;
    color: #64748B;
    border-color: #1E293B;
}

QPushButton#PrimaryButton {
    background-color: #0284C7;
    border-color: #0EA5E9;
    color: #FFFFFF;
}

QPushButton#PrimaryButton:hover {
    background-color: #0369A1;
}

QPushButton#ConnectButton {
    background-color: #16A34A;
    border-color: #22C55E;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 700;
    padding: 10px 22px;
    border-radius: 9px;
}

QPushButton#ConnectButton:hover {
    background-color: #15803D;
}

QPushButton#DisconnectButton {
    background-color: #DC2626;
    border-color: #EF4444;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 700;
    padding: 10px 22px;
    border-radius: 9px;
}

QPushButton#DisconnectButton:hover {
    background-color: #B91C1C;
}

QPushButton#BusyButton {
    background-color: #D97706;
    border-color: #F59E0B;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 700;
    padding: 10px 22px;
    border-radius: 9px;
}

QPushButton#DangerButton {
    background-color: #991B1B;
    border-color: #DC2626;
    color: #FFFFFF;
}

QPushButton#DangerButton:hover {
    background-color: #B91C1C;
}

QPushButton#SectionToggle {
    background-color: transparent;
    border: 1px solid #2A3A59;
    color: #7DD3FC;
    text-align: left;
    padding: 7px 12px;
}

QPushButton#SectionToggle:hover {
    background-color: #1E293B;
}

QPlainTextEdit#LogOutput {
    background-color: #080E1A;
    color: #CBD5E1;
    border: 1px solid #1E293B;
    border-radius: 8px;
    font-family: "JetBrains Mono", "Fira Code", "Ubuntu Mono", monospace;
    font-size: 12px;
    padding: 6px;
}

QScrollArea {
    border: none;
    background-color: transparent;
}

QScrollArea > QWidget > QWidget {
    background-color: transparent;
}

QTabWidget::pane {
    border: 1px solid #24324D;
    border-radius: 10px;
    background-color: #131E36;
    top: -1px;
}

QTabBar::tab {
    background-color: #0F172A;
    color: #94A3B8;
    border: 1px solid #24324D;
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 8px 16px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #131E36;
    color: #F8FAFC;
    border-color: #38BDF8;
}

QFrame#AboutCard {
    background-color: #0E172B;
    border: 1px solid #2A3A59;
    border-radius: 10px;
}
"""

"""Painel/gaveta de logs em tempo real com busca, filtro por nível e cópia."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtGui import QGuiApplication, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from snxlinux.core.i18n import t
from snxlinux.core.models import LogEntry, LogLevel


class LogPanelWidget(QFrame):
    """Exibição de logs sanitizados em monospace com filtro e auto-scroll."""

    def __init__(
        self,
        on_clear_requested: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("LogCard")
        self._on_clear_requested = on_clear_requested
        self._entries: list[LogEntry] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self._title_lbl = QLabel(t("logs.title"))
        self._title_lbl.setObjectName("SectionHeader")
        toolbar.addWidget(self._title_lbl)

        toolbar.addStretch(1)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText(t("logs.filter_placeholder"))
        self._search_edit.setMaximumWidth(220)
        self._search_edit.textChanged.connect(self._rerender)
        toolbar.addWidget(self._search_edit)

        self._level_combo = QComboBox()
        self._level_combo.addItem(t("logs.all"), None)
        self._level_combo.addItem("DEBUG", LogLevel.DEBUG.value)
        self._level_combo.addItem("INFO", LogLevel.INFO.value)
        self._level_combo.addItem("WARNING", LogLevel.WARNING.value)
        self._level_combo.addItem("ERROR", LogLevel.ERROR.value)
        self._level_combo.currentIndexChanged.connect(self._rerender)
        toolbar.addWidget(self._level_combo)

        self._autoscroll_check = QCheckBox(t("logs.autoscroll"))
        self._autoscroll_check.setChecked(True)
        toolbar.addWidget(self._autoscroll_check)

        self._copy_btn = QPushButton(t("common.copy"))
        self._copy_btn.clicked.connect(self._copy_logs)
        toolbar.addWidget(self._copy_btn)

        self._clear_btn = QPushButton(t("common.clear"))
        self._clear_btn.clicked.connect(self._on_clear_requested)
        toolbar.addWidget(self._clear_btn)

        root.addLayout(toolbar)

        self._text = QPlainTextEdit()
        self._text.setObjectName("LogOutput")
        self._text.setReadOnly(True)
        self._text.setMaximumBlockCount(2000)
        root.addWidget(self._text, 1)

    def retranslate_ui(self) -> None:
        self._title_lbl.setText(t("logs.title"))
        self._search_edit.setPlaceholderText(t("logs.filter_placeholder"))
        self._level_combo.setItemText(0, t("logs.all"))
        self._autoscroll_check.setText(t("logs.autoscroll"))
        self._copy_btn.setText(t("common.copy"))
        self._clear_btn.setText(t("common.clear"))

    def set_entries(self, entries: list[LogEntry]) -> None:
        self._entries = list(entries)
        self._rerender()

    def append_entry(self, entry: LogEntry) -> None:
        self._entries.append(entry)
        if len(self._entries) > 2000:
            del self._entries[: len(self._entries) - 2000]
        if self._matches(entry):
            self._text.appendPlainText(self._format_entry(entry))
            if self._autoscroll_check.isChecked():
                self._scroll_to_bottom()

    def clear_entries(self) -> None:
        self._entries.clear()
        self._text.clear()

    def _matches(self, entry: LogEntry) -> bool:
        selected_level = self._level_combo.currentData()
        if selected_level is not None and entry.level.value != str(selected_level):
            return False

        query = self._search_edit.text().strip().lower()
        if query:
            haystack = f"{entry.level.value} {entry.source} {entry.message}".lower()
            if query not in haystack:
                return False
        return True

    @staticmethod
    def _format_entry(entry: LogEntry) -> str:
        ts = entry.timestamp.astimezone().strftime("%H:%M:%S")
        return f"[{ts}] [{entry.level.value:<7}] [{entry.source}] {entry.message}"

    def _rerender(self) -> None:
        lines = [self._format_entry(e) for e in self._entries if self._matches(e)]
        self._text.setPlainText("\n".join(lines))
        if self._autoscroll_check.isChecked():
            self._scroll_to_bottom()

    def _scroll_to_bottom(self) -> None:
        cursor = self._text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self._text.setTextCursor(cursor)

    def _copy_logs(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._text.toPlainText())

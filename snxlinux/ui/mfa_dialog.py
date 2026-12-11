"""Diálogo modal nativo para solicitação de código MFA / OTP / Token."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from snxlinux.core.i18n import t


class MFAPromptDialog(QDialog):
    """Modal para inserção do código de verificação em duas etapas (2FA/OTP)."""

    def __init__(self, prompt_text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("mfa.title"))
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)

        title = QLabel(t("mfa.header"))
        title.setObjectName("SectionHeader")
        layout.addWidget(title)

        prompt_label = QLabel(prompt_text or t("mfa.prompt_default"))
        prompt_label.setWordWrap(True)
        layout.addWidget(prompt_label)

        self._code_input = QLineEdit()
        self._code_input.setPlaceholderText(t("mfa.placeholder"))
        self._code_input.setEchoMode(QLineEdit.EchoMode.Normal)
        self._code_input.returnPressed.connect(self._on_confirm)
        layout.addWidget(self._code_input)

        buttons = QHBoxLayout()
        buttons.addStretch(1)

        cancel_btn = QPushButton(t("common.cancel"))
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        self._confirm_btn = QPushButton(t("mfa.submit"))
        self._confirm_btn.setObjectName("PrimaryButton")
        self._confirm_btn.setDefault(True)
        self._confirm_btn.clicked.connect(self._on_confirm)
        buttons.addWidget(self._confirm_btn)

        layout.addLayout(buttons)

        self._code_input.setFocus()

    def code(self) -> str:
        return self._code_input.text().strip()

    def _on_confirm(self) -> None:
        if not self.code():
            self._code_input.setFocus()
            return
        self.accept()

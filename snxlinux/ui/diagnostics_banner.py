"""Banner de diagnóstico no topo da janela quando `snxctl` ou `snx-rs` não estão prontos."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from snxlinux.core.models import SystemDiagnostics

SYSTEMD_CMD = "sudo systemctl enable --now snx-rs"


class DiagnosticsBanner(QFrame):
    """Exibido apenas quando não está em Modo Simulação e há problema com `snxctl`/`snx-rs`."""

    def __init__(
        self,
        on_recheck: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DiagnosticsBanner")
        self._on_recheck = on_recheck
        self.setVisible(False)

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        self._title = QLabel("Motor VPN snx-rs requer atenção")
        self._title.setStyleSheet("color: #FECACA; font-weight: 700; font-size: 13px;")
        text_col.addWidget(self._title)

        self._details = QLabel("")
        self._details.setWordWrap(True)
        self._details.setStyleSheet("color: #FEE2E2; font-size: 12px;")
        text_col.addWidget(self._details)

        root.addLayout(text_col, 1)

        self._copy_btn = QPushButton("Copiar comando")
        self._copy_btn.clicked.connect(self._copy_systemd_cmd)
        root.addWidget(self._copy_btn)

        self._recheck_btn = QPushButton("Reverificar")
        self._recheck_btn.setObjectName("PrimaryButton")
        self._recheck_btn.clicked.connect(self._on_recheck)
        root.addWidget(self._recheck_btn)

    def update_diagnostics(self, diagnostics: SystemDiagnostics, mock_mode: bool) -> None:
        if mock_mode or diagnostics.is_healthy:
            self.setVisible(False)
            return

        self.setVisible(True)
        if not diagnostics.snxctl_found:
            self._title.setText("Binário snxctl não encontrado")
            self._details.setText(
                diagnostics.message
                or "Instale o snx-rs ou configure o caminho do snxctl em Configurações."
            )
            self._copy_btn.setVisible(False)
        else:
            self._title.setText("Serviço systemd snx-rs parado ou inacessível")
            self._details.setText(
                f"Inicie e habilite o daemon no terminal: {SYSTEMD_CMD}"
            )
            self._copy_btn.setVisible(True)

    def _copy_systemd_cmd(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(SYSTEMD_CMD)
        self._copy_btn.setText("Copiado!")
        QTimer.singleShot(2000, lambda: self._copy_btn.setText("Copiar comando"))

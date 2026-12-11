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

from snxlinux.core.i18n import t
from snxlinux.core.models import SystemDiagnostics

SYSTEMD_CMD = "sudo systemctl enable --now snx-rs"


class DiagnosticsBanner(QFrame):
    """Exibido apenas quando não está em Modo Simulação e há problema com `snxctl`/`snx-rs`."""

    def __init__(
        self,
        on_recheck: Callable[[], None],
        on_install_snx: Optional[Callable[[], None]] = None,
        on_start_service: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DiagnosticsBanner")
        self._on_recheck = on_recheck
        self._on_install_snx = on_install_snx
        self._on_start_service = on_start_service
        self._last_diagnostics: Optional[SystemDiagnostics] = None
        self._last_mock_mode = False
        self._busy = False
        self.setVisible(False)

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        self._title = QLabel(t("diag.title_default"))
        self._title.setObjectName("DiagBannerTitle")
        text_col.addWidget(self._title)

        self._details = QLabel("")
        self._details.setObjectName("DiagBannerText")
        self._details.setWordWrap(True)
        text_col.addWidget(self._details)

        root.addLayout(text_col, 1)

        self._install_btn = QPushButton(t("diag.install_snx_btn"))
        self._install_btn.setObjectName("PrimaryButton")
        self._install_btn.setVisible(False)
        if self._on_install_snx is not None:
            self._install_btn.clicked.connect(self._on_install_snx)
        root.addWidget(self._install_btn)

        self._start_service_btn = QPushButton(t("diag.start_service_btn"))
        self._start_service_btn.setObjectName("PrimaryButton")
        self._start_service_btn.setVisible(False)
        if self._on_start_service is not None:
            self._start_service_btn.clicked.connect(self._on_start_service)
        root.addWidget(self._start_service_btn)

        self._copy_btn = QPushButton(t("diag.copy_cmd"))
        self._copy_btn.clicked.connect(self._copy_systemd_cmd)
        root.addWidget(self._copy_btn)

        self._recheck_btn = QPushButton(t("diag.recheck"))
        self._recheck_btn.clicked.connect(self._on_recheck)
        root.addWidget(self._recheck_btn)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._install_btn.setEnabled(not busy)
        self._start_service_btn.setEnabled(not busy)
        self._recheck_btn.setEnabled(not busy)
        self._install_btn.setText(
            t("diag.install_working") if busy else t("diag.install_snx_btn")
        )

    def update_diagnostics(self, diagnostics: SystemDiagnostics, mock_mode: bool) -> None:
        self._last_diagnostics = diagnostics
        self._last_mock_mode = mock_mode
        if mock_mode or diagnostics.is_healthy:
            self.setVisible(False)
            return

        self.setVisible(True)
        if not diagnostics.snxctl_found:
            self._title.setText(t("diag.missing_title"))
            self._details.setText(diagnostics.message or t("diag.missing_desc"))
            self._install_btn.setVisible(self._on_install_snx is not None)
            self._start_service_btn.setVisible(False)
            self._copy_btn.setVisible(False)
        else:
            self._title.setText(t("diag.stopped_title"))
            self._details.setText(t("diag.stopped_desc", cmd=SYSTEMD_CMD))
            self._install_btn.setVisible(False)
            self._start_service_btn.setVisible(self._on_start_service is not None)
            self._copy_btn.setVisible(True)

    def retranslate_ui(self) -> None:
        self._install_btn.setText(
            t("diag.install_working") if self._busy else t("diag.install_snx_btn")
        )
        self._start_service_btn.setText(t("diag.start_service_btn"))
        self._copy_btn.setText(t("diag.copy_cmd"))
        self._recheck_btn.setText(t("diag.recheck"))
        if self._last_diagnostics is not None:
            self.update_diagnostics(self._last_diagnostics, self._last_mock_mode)
        else:
            self._title.setText(t("diag.title_default"))

    def _copy_systemd_cmd(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(SYSTEMD_CMD)
        self._copy_btn.setText(t("common.copied"))
        QTimer.singleShot(2000, lambda: self._copy_btn.setText(t("diag.copy_cmd")))

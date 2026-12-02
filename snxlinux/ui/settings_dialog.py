"""Janela de configurações globais do SNXLinux."""

from __future__ import annotations

import os
from copy import deepcopy
from typing import Callable, Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from snxlinux.core.models import AppSettings, SystemDiagnostics


class SettingsDialog(QDialog):
    """Configurações de binário, simulação, monitoramento e sistema."""

    def __init__(
        self,
        settings: AppSettings,
        on_test_snxctl: Callable[[Optional[str], Callable[[SystemDiagnostics], None]], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Configurações do SNXLinux")
        self.setModal(True)
        self.setMinimumWidth(520)

        self._settings = deepcopy(settings)
        self._on_test_snxctl = on_test_snxctl

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(20, 20, 20, 20)

        form = QFormLayout()
        form.setSpacing(10)

        # Caminho customizado do snxctl + botão Testar
        path_row = QHBoxLayout()
        self._snxctl_edit = QLineEdit(self._settings.custom_snxctl_path or "")
        self._snxctl_edit.setPlaceholderText("Detecção automática (PATH / /usr/local/bin)")
        path_row.addWidget(self._snxctl_edit, 1)

        browse_btn = QPushButton("Procurar...")
        browse_btn.clicked.connect(self._browse_snxctl)
        path_row.addWidget(browse_btn)

        self._test_btn = QPushButton("Testar")
        self._test_btn.clicked.connect(self._handle_test_click)
        path_row.addWidget(self._test_btn)

        form.addRow("Caminho do snxctl:", path_row)

        self._test_result_label = QLabel("")
        self._test_result_label.setWordWrap(True)
        self._test_result_label.setVisible(False)
        form.addRow("", self._test_result_label)

        # Intervalo do monitor
        self._interval_combo = QComboBox()
        self._interval_combo.addItem("3 segundos", 3)
        self._interval_combo.addItem("5 segundos (Padrão)", 5)
        self._interval_combo.addItem("10 segundos", 10)
        idx = self._interval_combo.findData(self._settings.monitor_interval_seconds)
        self._interval_combo.setCurrentIndex(idx if idx >= 0 else 1)
        form.addRow("Intervalo de verificação:", self._interval_combo)

        layout.addLayout(form)

        # Toggles
        self._mock_check = QCheckBox("Modo Simulação (MockVPNBackend)")
        self._mock_check.setChecked(self._settings.mock_mode)
        if os.environ.get("SNXLINUX_MOCK") == "1":
            self._mock_check.setText(
                "Modo Simulação (MockVPNBackend) — Forçado por SNXLINUX_MOCK=1"
            )
        layout.addWidget(self._mock_check)

        self._disconnect_quit_check = QCheckBox("Desconectar VPN ao sair do aplicativo")
        self._disconnect_quit_check.setChecked(self._settings.disconnect_on_quit)
        layout.addWidget(self._disconnect_quit_check)

        self._notifications_check = QCheckBox(
            "Notificações desktop ao conectar/desconectar/cair"
        )
        self._notifications_check.setChecked(self._settings.desktop_notifications)
        layout.addWidget(self._notifications_check)

        self._autostart_check = QCheckBox("Iniciar automaticamente ao fazer login")
        self._autostart_check.setChecked(self._settings.autostart)
        layout.addWidget(self._autostart_check)

        layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_btn = QPushButton("Cancelar")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        save_btn = QPushButton("Salvar Configurações")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)
        buttons.addWidget(save_btn)
        layout.addLayout(buttons)

    def result_settings(self) -> AppSettings:
        custom_path = self._snxctl_edit.text().strip() or None
        interval = int(self._interval_combo.currentData() or 5)
        return AppSettings(
            custom_snxctl_path=custom_path,
            mock_mode=self._mock_check.isChecked(),
            monitor_interval_seconds=interval,
            disconnect_on_quit=self._disconnect_quit_check.isChecked(),
            desktop_notifications=self._notifications_check.isChecked(),
            autostart=self._autostart_check.isChecked(),
            compact_mode=self._settings.compact_mode,
        )

    def _browse_snxctl(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar executável snxctl",
            "/usr/local/bin",
            "Todos os arquivos (*)",
        )
        if selected:
            self._snxctl_edit.setText(selected)

    def _handle_test_click(self) -> None:
        self._test_btn.setEnabled(False)
        self._test_result_label.setVisible(True)
        self._test_result_label.setText("Testando binário e serviço snx-rs...")
        self._test_result_label.setStyleSheet("color: #94A3B8;")

        custom_path = self._snxctl_edit.text().strip() or None
        self._on_test_snxctl(custom_path, self._apply_test_result)

    def _apply_test_result(self, diag: SystemDiagnostics) -> None:
        self._test_btn.setEnabled(True)
        self._test_result_label.setVisible(True)
        if diag.is_healthy:
            ver = diag.snxctl_version or "versão detectada"
            self._test_result_label.setText(
                f"OK: {diag.snxctl_path} ({ver}) — serviço snx-rs ativo."
            )
            self._test_result_label.setStyleSheet("color: #4ADE80;")
        elif diag.snxctl_found:
            self._test_result_label.setText(
                f"Binário encontrado ({diag.snxctl_path}), mas serviço snx-rs parado. "
                "Execute: sudo systemctl enable --now snx-rs"
            )
            self._test_result_label.setStyleSheet("color: #FBBF24;")
        else:
            self._test_result_label.setText(
                diag.message or "Binário snxctl não encontrado."
            )
            self._test_result_label.setStyleSheet("color: #F87171;")

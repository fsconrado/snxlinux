"""Janela de configurações globais e aba Sobre/Créditos do SNXLinux."""

from __future__ import annotations

import os
from copy import deepcopy
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from snxlinux import APP_NAME, __version__
from snxlinux.core.models import (
    AppSettings,
    SystemDiagnostics,
    UILayoutMode,
    UITheme,
    _parse_enum,
)

PIX_DONATION_KEY = "7cbe5ca4-587c-495e-9121-99c8afa32e4a"


class SettingsDialog(QDialog):
    """Configurações de binário, monitoramento, e-mail SMTP e seção Sobre."""

    def __init__(
        self,
        settings: AppSettings,
        on_test_snxctl: Callable[[Optional[str], Callable[[SystemDiagnostics], None]], None],
        saved_smtp_password: Optional[str] = None,
        on_test_email: Optional[
            Callable[[AppSettings, Optional[str], Callable[[bool, str], None]], None]
        ] = None,
        initial_tab: int = 0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Configurações do {APP_NAME}")
        self.setModal(True)
        self.setMinimumWidth(580)

        self._settings = deepcopy(settings)
        self._on_test_snxctl = on_test_snxctl
        self._on_test_email = on_test_email

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(18, 18, 18, 18)

        self.tab_widget = QTabWidget()
        self.tab_widget.addTab(self._build_general_tab(), "Geral")
        self.tab_widget.addTab(
            self._build_email_tab(saved_smtp_password),
            "E-mail (SMTP)",
        )
        self.tab_widget.addTab(self._build_about_tab(), "Sobre")

        if 0 <= initial_tab < self.tab_widget.count():
            self.tab_widget.setCurrentIndex(initial_tab)

        layout.addWidget(self.tab_widget, 1)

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

    def _build_general_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        form = QFormLayout()
        form.setSpacing(10)

        self._layout_combo = QComboBox()
        self._layout_combo.addItem(
            "Cartões de Perfil — Prático (Alt. A)",
            UILayoutMode.CARDS.value,
        )
        self._layout_combo.addItem(
            "Botão Central — Simples / Zen (Alt. B)",
            UILayoutMode.HERO_RING.value,
        )
        self._layout_combo.addItem(
            "Barra Ultra-Compacta + Abas (Alt. C)",
            UILayoutMode.COMPACT_BAR.value,
        )
        self._layout_combo.addItem(
            "Completa — Sidebar, Editor e Logs (Avançado)",
            UILayoutMode.CLASSIC.value,
        )
        layout_idx = self._layout_combo.findData(self._settings.ui_layout.value)
        self._layout_combo.setCurrentIndex(layout_idx if layout_idx >= 0 else 0)
        form.addRow("Estilo da Interface:", self._layout_combo)

        ui_hint = QLabel(
            "Todos os modos dão acesso completo — escolha o nível de simplicidade visual que preferir."
        )
        ui_hint.setObjectName("MutedText")
        ui_hint.setWordWrap(True)
        form.addRow("", ui_hint)

        self._theme_combo = QComboBox()
        self._theme_combo.addItem("Escuro Minimalista", UITheme.DARK.value)
        self._theme_combo.addItem("Claro / Nativo", UITheme.LIGHT.value)
        theme_idx = self._theme_combo.findData(self._settings.ui_theme.value)
        self._theme_combo.setCurrentIndex(theme_idx if theme_idx >= 0 else 0)
        form.addRow("Tema Visual:", self._theme_combo)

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

        self._interval_combo = QComboBox()
        self._interval_combo.addItem("3 segundos", 3)
        self._interval_combo.addItem("5 segundos (Padrão)", 5)
        self._interval_combo.addItem("10 segundos", 10)
        idx = self._interval_combo.findData(self._settings.monitor_interval_seconds)
        self._interval_combo.setCurrentIndex(idx if idx >= 0 else 1)
        form.addRow("Intervalo de verificação:", self._interval_combo)

        layout.addLayout(form)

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
        return tab

    def _build_email_tab(self, saved_smtp_password: Optional[str]) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        email_title = QLabel("Notificação por E-mail ao Receber IP")
        email_title.setObjectName("SectionHeader")
        layout.addWidget(email_title)

        self._email_notify_check = QCheckBox(
            "Enviar e-mail automaticamente quando um IP VPN for atribuído"
        )
        self._email_notify_check.setChecked(self._settings.email_notify_on_ip)
        self._email_notify_check.toggled.connect(self._update_email_fields_enabled)
        layout.addWidget(self._email_notify_check)

        email_form = QFormLayout()
        email_form.setSpacing(8)

        self._email_recipient_edit = QLineEdit(self._settings.email_recipient)
        self._email_recipient_edit.setPlaceholderText("destino@exemplo.com")
        email_form.addRow("E-mail de destino:", self._email_recipient_edit)

        smtp_row = QHBoxLayout()
        smtp_row.setSpacing(8)
        self._smtp_host_edit = QLineEdit(self._settings.smtp_host)
        self._smtp_host_edit.setPlaceholderText("smtp.gmail.com")
        smtp_row.addWidget(self._smtp_host_edit, 1)

        smtp_row.addWidget(QLabel("Porta:"))
        self._smtp_port_spin = QSpinBox()
        self._smtp_port_spin.setRange(1, 65535)
        self._smtp_port_spin.setValue(self._settings.smtp_port)
        self._smtp_port_spin.setFixedWidth(104)
        smtp_row.addWidget(self._smtp_port_spin)

        self._smtp_tls_check = QCheckBox("TLS")
        self._smtp_tls_check.setChecked(self._settings.smtp_use_tls)
        smtp_row.addWidget(self._smtp_tls_check)
        email_form.addRow("Servidor SMTP:", smtp_row)

        self._smtp_user_edit = QLineEdit(self._settings.smtp_username)
        self._smtp_user_edit.setPlaceholderText("remetente@gmail.com")
        email_form.addRow("E-mail remetente:", self._smtp_user_edit)

        smtp_pass_row = QHBoxLayout()
        smtp_pass_row.setSpacing(8)
        self._smtp_pass_edit = QLineEdit(saved_smtp_password or "")
        self._smtp_pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._smtp_pass_edit.setPlaceholderText("Senha ou Senha de App (salva no Keyring)")
        smtp_pass_row.addWidget(self._smtp_pass_edit, 1)

        self._toggle_smtp_pass_btn = QPushButton("Mostrar")
        self._toggle_smtp_pass_btn.setCheckable(True)
        self._toggle_smtp_pass_btn.toggled.connect(self._toggle_smtp_password_visibility)
        smtp_pass_row.addWidget(self._toggle_smtp_pass_btn)
        email_form.addRow("Senha SMTP:", smtp_pass_row)

        test_email_row = QHBoxLayout()
        self._test_email_btn = QPushButton("Enviar E-mail de Teste")
        self._test_email_btn.clicked.connect(self._handle_test_email_click)
        test_email_row.addWidget(self._test_email_btn)

        self._email_test_label = QLabel("")
        self._email_test_label.setWordWrap(True)
        self._email_test_label.setVisible(False)
        test_email_row.addWidget(self._email_test_label, 1)
        email_form.addRow("", test_email_row)

        layout.addLayout(email_form)
        layout.addStretch(1)
        self._update_email_fields_enabled()
        return tab

    def _build_about_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(14)
        layout.setContentsMargins(20, 20, 20, 20)

        header = QHBoxLayout()
        header.setSpacing(14)

        icon_path = Path(__file__).resolve().parent.parent.parent / "assets" / "snxlinux.png"
        if icon_path.is_file():
            icon_lbl = QLabel()
            px = QPixmap(str(icon_path)).scaled(
                64,
                64,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            icon_lbl.setPixmap(px)
            header.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        name_lbl = QLabel(f"{APP_NAME}  v{__version__}")
        name_lbl.setObjectName("AboutTitle")
        title_col.addWidget(name_lbl)

        desc_lbl = QLabel(
            "Gerenciador gráfico nativo para Linux da VPN Check Point utilizando snx-rs e snxctl."
        )
        desc_lbl.setObjectName("MutedText")
        desc_lbl.setWordWrap(True)
        title_col.addWidget(desc_lbl)
        header.addLayout(title_col, 1)
        layout.addLayout(header)

        credits_card = QFrame()
        credits_card.setObjectName("AboutCard")
        card_layout = QVBoxLayout(credits_card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(8)

        author_lbl = QLabel("<b>Créditos:</b> Desenvolvido por Fabiano Santos Conrado")
        author_lbl.setObjectName("AboutBody")
        card_layout.addWidget(author_lbl)

        legal_lbl = QLabel(
            "Projeto independente e open-source (Licença MIT), sem afiliação com a "
            "Check Point Software Technologies."
        )
        legal_lbl.setWordWrap(True)
        legal_lbl.setObjectName("MutedText")
        card_layout.addWidget(legal_lbl)

        link_color = "#0284C7" if self._settings.ui_theme == UITheme.LIGHT else "#38BDF8"
        links_lbl = QLabel(
            f'<b>GitHub:</b> <a href="https://github.com/fsconrado/snxlinux" '
            f'style="color: {link_color};">github.com/fsconrado/snxlinux</a><br>'
            f'<b>Contato Profissional:</b> <a href="https://github.com/fsconrado" '
            f'style="color: {link_color};">github.com/fsconrado</a>'
        )
        links_lbl.setOpenExternalLinks(True)
        links_lbl.setObjectName("AboutBody")
        card_layout.addWidget(links_lbl)

        layout.addWidget(credits_card)

        support_card = QFrame()
        support_card.setObjectName("AboutCard")
        support_layout = QVBoxLayout(support_card)
        support_layout.setContentsMargins(14, 12, 14, 12)
        support_layout.setSpacing(8)

        support_title = QLabel("Apoie o Projeto (Opcional)")
        support_title.setObjectName("SectionHeader")
        support_layout.addWidget(support_title)

        self.donation_label = QLabel(
            "Se o SNXLinux ajudou você no dia a dia e quiser apoiar o desenvolvimento "
            "contínuo para Linux e macOS, qualquer contribuição via Pix é bem-vinda:"
        )
        self.donation_label.setWordWrap(True)
        self.donation_label.setObjectName("MutedText")
        support_layout.addWidget(self.donation_label)

        pix_row = QHBoxLayout()
        pix_row.setSpacing(8)
        self.pix_key_edit = QLineEdit(PIX_DONATION_KEY)
        self.pix_key_edit.setReadOnly(True)
        self.pix_key_edit.setToolTip("Chave Pix aleatória (EVP) para apoio opcional")
        pix_row.addWidget(self.pix_key_edit, 1)

        self._copy_pix_btn = QPushButton("Copiar Chave Pix")
        self._copy_pix_btn.setObjectName("PrimaryButton")
        self._copy_pix_btn.clicked.connect(self._copy_pix_key)
        pix_row.addWidget(self._copy_pix_btn)
        support_layout.addLayout(pix_row)

        layout.addWidget(support_card)
        layout.addStretch(1)
        return tab

    def _copy_pix_key(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(PIX_DONATION_KEY)
        self._copy_pix_btn.setText("Copiada!")
        QTimer.singleShot(2000, lambda: self._copy_pix_btn.setText("Copiar Chave Pix"))

    def result_settings(self) -> AppSettings:
        custom_path = self._snxctl_edit.text().strip() or None
        interval = int(self._interval_combo.currentData() or 5)
        ui_layout = _parse_enum(
            UILayoutMode,
            self._layout_combo.currentData(),
            UILayoutMode.CARDS,
        )
        ui_theme = _parse_enum(
            UITheme,
            self._theme_combo.currentData(),
            UITheme.DARK,
        )
        return AppSettings(
            custom_snxctl_path=custom_path,
            mock_mode=self._mock_check.isChecked(),
            monitor_interval_seconds=interval,
            disconnect_on_quit=self._disconnect_quit_check.isChecked(),
            desktop_notifications=self._notifications_check.isChecked(),
            autostart=self._autostart_check.isChecked(),
            compact_mode=self._settings.compact_mode,
            ui_layout=ui_layout,
            ui_theme=ui_theme,
            email_notify_on_ip=self._email_notify_check.isChecked(),
            email_recipient=self._email_recipient_edit.text().strip(),
            smtp_host=self._smtp_host_edit.text().strip(),
            smtp_port=int(self._smtp_port_spin.value()),
            smtp_use_tls=self._smtp_tls_check.isChecked(),
            smtp_username=self._smtp_user_edit.text().strip(),
        )

    def smtp_password(self) -> str:
        return self._smtp_pass_edit.text()

    def _update_email_fields_enabled(self) -> None:
        enabled = self._email_notify_check.isChecked()
        for w in (
            self._email_recipient_edit,
            self._smtp_host_edit,
            self._smtp_port_spin,
            self._smtp_tls_check,
            self._smtp_user_edit,
            self._smtp_pass_edit,
            self._toggle_smtp_pass_btn,
            self._test_email_btn,
        ):
            w.setEnabled(enabled)

    def _toggle_smtp_password_visibility(self, visible: bool) -> None:
        self._smtp_pass_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        )
        self._toggle_smtp_pass_btn.setText("Ocultar" if visible else "Mostrar")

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
        is_light = self._theme_combo.currentData() == UITheme.LIGHT.value
        self._test_btn.setEnabled(True)
        self._test_result_label.setVisible(True)
        if diag.is_healthy:
            ver = diag.snxctl_version or "versão detectada"
            self._test_result_label.setText(
                f"OK: {diag.snxctl_path} ({ver}) — serviço snx-rs ativo."
            )
            self._test_result_label.setStyleSheet(
                "color: #15803D;" if is_light else "color: #4ADE80;"
            )
        elif diag.snxctl_found:
            self._test_result_label.setText(
                f"Binário encontrado ({diag.snxctl_path}), mas serviço snx-rs parado. "
                "Execute: sudo systemctl enable --now snx-rs"
            )
            self._test_result_label.setStyleSheet(
                "color: #B45309;" if is_light else "color: #FBBF24;"
            )
        else:
            self._test_result_label.setText(
                diag.message or "Binário snxctl não encontrado."
            )
            self._test_result_label.setStyleSheet(
                "color: #DC2626;" if is_light else "color: #F87171;"
            )

    def _handle_test_email_click(self) -> None:
        if self._on_test_email is None:
            return
        self._test_email_btn.setEnabled(False)
        self._email_test_label.setVisible(True)
        self._email_test_label.setText("Enviando e-mail de teste...")
        self._email_test_label.setStyleSheet("color: #64748B;")

        cfg = self.result_settings()
        pwd = self.smtp_password() or None
        self._on_test_email(cfg, pwd, self._apply_email_test_result)

    def _apply_email_test_result(self, ok: bool, message: str) -> None:
        is_light = self._theme_combo.currentData() == UITheme.LIGHT.value
        self._test_email_btn.setEnabled(self._email_notify_check.isChecked())
        self._email_test_label.setVisible(True)
        self._email_test_label.setText(message)
        if ok:
            self._email_test_label.setStyleSheet(
                "color: #15803D;" if is_light else "color: #4ADE80;"
            )
        else:
            self._email_test_label.setStyleSheet(
                "color: #DC2626;" if is_light else "color: #F87171;"
            )

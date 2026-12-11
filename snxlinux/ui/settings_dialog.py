"""Janela de configurações globais, segurança/atualizações, idioma e Sobre do SNXLinux."""

from __future__ import annotations

import os
from copy import deepcopy
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPixmap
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
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from snxlinux import APP_NAME, __version__
from snxlinux.core.i18n import (
    LANGUAGE_NAMES,
    SUPPORTED_LANGUAGES,
    get_language,
    set_language,
    t,
)
from snxlinux.core.models import (
    AppSettings,
    SystemDiagnostics,
    UILayoutMode,
    UITheme,
    _parse_enum,
)
from snxlinux.core.security_monitor import (
    AlertKind,
    AlertSeverity,
    ComponentSecurityStatus,
    SecurityAlert,
    SecurityCheckReport,
    TrustedReferenceSources,
    UpdatePolicy,
    build_developer_issue_url,
)

PIX_DONATION_KEY = "7cbe5ca4-587c-495e-9121-99c8afa32e4a"


class SettingsDialog(QDialog):
    """Configurações gerais/idioma, e-mail SMTP, segurança/atualizações e Sobre."""

    TAB_GENERAL = 0
    TAB_EMAIL = 1
    TAB_SECURITY = 2
    TAB_ABOUT = 3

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
        *,
        on_language_changed: Optional[Callable[[str], None]] = None,
        security_report: Optional[SecurityCheckReport] = None,
        on_check_security: Optional[Callable[[], None]] = None,
        on_toggle_security_monitor: Optional[Callable[[bool, int], None]] = None,
        on_ignore_security_alert: Optional[Callable[[str], None]] = None,
        on_restore_ignored_alerts: Optional[Callable[[], None]] = None,
        on_update_component: Optional[Callable[[str, str, str], None]] = None,
        on_rollback_component: Optional[Callable[[str], None]] = None,
        on_delete_old_backup: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(parent)
        self._settings = deepcopy(settings)
        self._original_language = get_language()
        self._on_test_snxctl = on_test_snxctl
        self._on_test_email = on_test_email
        self._on_language_changed = on_language_changed
        self._on_check_security = on_check_security
        self._on_toggle_security_monitor = on_toggle_security_monitor
        self._on_ignore_security_alert = on_ignore_security_alert
        self._on_restore_ignored_alerts = on_restore_ignored_alerts
        self._on_update_component = on_update_component
        self._on_rollback_component = on_rollback_component
        self._on_delete_old_backup = on_delete_old_backup

        self._security_report = security_report or SecurityCheckReport()
        self._ignored_ids = list(self._settings.ignored_security_alerts)
        self._security_busy = False
        self._label_bindings: list[tuple[QLabel, str]] = []

        self.setWindowTitle(t("settings.title", app=APP_NAME))
        self.setModal(True)
        self.setMinimumWidth(640)
        self.resize(680, 620)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(18, 18, 18, 18)

        self.tab_widget = QTabWidget()
        self.tab_widget.addTab(self._build_general_tab(), t("settings.tab.general"))
        self.tab_widget.addTab(
            self._build_email_tab(saved_smtp_password),
            t("settings.tab.email"),
        )
        self.tab_widget.addTab(self._build_security_tab(), t("settings.tab.security"))
        self.tab_widget.addTab(self._build_about_tab(), t("settings.tab.about"))

        if 0 <= initial_tab < self.tab_widget.count():
            self.tab_widget.setCurrentIndex(initial_tab)

        layout.addWidget(self.tab_widget, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._cancel_btn = QPushButton(t("common.cancel"))
        self._cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(self._cancel_btn)

        self._save_btn = QPushButton(t("common.save_settings"))
        self._save_btn.setObjectName("PrimaryButton")
        self._save_btn.setDefault(True)
        self._save_btn.clicked.connect(self.accept)
        buttons.addWidget(self._save_btn)
        layout.addLayout(buttons)

        self.refresh_security_report(self._security_report, self._ignored_ids)

    def _add_bound_row(
        self,
        form: QFormLayout,
        label_key: str,
        field_widget: object,
    ) -> QLabel:
        lbl = QLabel(t(label_key))
        self._label_bindings.append((lbl, label_key))
        form.addRow(lbl, field_widget)  # type: ignore[arg-type]
        return lbl

    def _build_general_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        form = QFormLayout()
        form.setSpacing(10)

        self._language_combo = QComboBox()
        for code in SUPPORTED_LANGUAGES:
            self._language_combo.addItem(LANGUAGE_NAMES[code], code)
        lang_idx = self._language_combo.findData(self._settings.language)
        self._language_combo.setCurrentIndex(lang_idx if lang_idx >= 0 else 1)
        self._language_combo.currentIndexChanged.connect(self._handle_language_selected)
        self._add_bound_row(form, "settings.general.language", self._language_combo)

        self._lang_hint = QLabel(t("settings.general.language_hint"))
        self._lang_hint.setObjectName("MutedText")
        self._lang_hint.setWordWrap(True)
        form.addRow("", self._lang_hint)

        self._layout_combo = QComboBox()
        self._layout_combo.addItem(t("ui.layout.hero_ring"), UILayoutMode.HERO_RING.value)
        self._layout_combo.addItem(t("ui.layout.cards"), UILayoutMode.CARDS.value)
        self._layout_combo.addItem(t("ui.layout.compact_bar"), UILayoutMode.COMPACT_BAR.value)
        self._layout_combo.addItem(t("ui.layout.classic"), UILayoutMode.CLASSIC.value)
        layout_idx = self._layout_combo.findData(self._settings.ui_layout.value)
        self._layout_combo.setCurrentIndex(layout_idx if layout_idx >= 0 else 0)
        self._add_bound_row(form, "settings.general.layout", self._layout_combo)

        self._ui_hint = QLabel(t("ui.layout_hint"))
        self._ui_hint.setObjectName("MutedText")
        self._ui_hint.setWordWrap(True)
        form.addRow("", self._ui_hint)

        self._theme_combo = QComboBox()
        self._theme_combo.addItem(t("ui.theme.dark_default"), UITheme.DARK.value)
        self._theme_combo.addItem(t("ui.theme.light"), UITheme.LIGHT.value)
        theme_idx = self._theme_combo.findData(self._settings.ui_theme.value)
        self._theme_combo.setCurrentIndex(theme_idx if theme_idx >= 0 else 0)
        self._add_bound_row(form, "settings.general.theme", self._theme_combo)

        path_row = QHBoxLayout()
        self._snxctl_edit = QLineEdit(self._settings.custom_snxctl_path or "")
        self._snxctl_edit.setPlaceholderText(t("settings.general.snxctl_placeholder"))
        path_row.addWidget(self._snxctl_edit, 1)

        self._browse_btn = QPushButton(t("common.browse"))
        self._browse_btn.clicked.connect(self._browse_snxctl)
        path_row.addWidget(self._browse_btn)

        self._test_btn = QPushButton(t("settings.general.test"))
        self._test_btn.clicked.connect(self._handle_test_click)
        path_row.addWidget(self._test_btn)

        self._add_bound_row(form, "settings.general.snxctl_path", path_row)

        self._test_result_label = QLabel("")
        self._test_result_label.setWordWrap(True)
        self._test_result_label.setVisible(False)
        form.addRow("", self._test_result_label)

        self._interval_combo = QComboBox()
        self._interval_combo.addItem(t("settings.general.interval_3"), 3)
        self._interval_combo.addItem(t("settings.general.interval_5"), 5)
        self._interval_combo.addItem(t("settings.general.interval_10"), 10)
        idx = self._interval_combo.findData(self._settings.monitor_interval_seconds)
        self._interval_combo.setCurrentIndex(idx if idx >= 0 else 1)
        self._add_bound_row(form, "settings.general.interval", self._interval_combo)

        layout.addLayout(form)

        self._mock_check = QCheckBox(
            t("settings.general.mock_forced")
            if os.environ.get("SNXLINUX_MOCK") == "1"
            else t("settings.general.mock")
        )
        self._mock_check.setChecked(self._settings.mock_mode)
        layout.addWidget(self._mock_check)

        self._disconnect_quit_check = QCheckBox(t("settings.general.disconnect_quit"))
        self._disconnect_quit_check.setChecked(self._settings.disconnect_on_quit)
        layout.addWidget(self._disconnect_quit_check)

        self._notifications_check = QCheckBox(t("settings.general.notifications"))
        self._notifications_check.setChecked(self._settings.desktop_notifications)
        layout.addWidget(self._notifications_check)

        self._autostart_check = QCheckBox(t("settings.general.autostart"))
        self._autostart_check.setChecked(self._settings.autostart)
        layout.addWidget(self._autostart_check)

        layout.addStretch(1)
        return tab

    def _build_email_tab(self, saved_smtp_password: Optional[str]) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        self._email_title = QLabel(t("settings.email.header"))
        self._email_title.setObjectName("SectionHeader")
        layout.addWidget(self._email_title)

        self._email_notify_check = QCheckBox(t("settings.email.enable"))
        self._email_notify_check.setChecked(self._settings.email_notify_on_ip)
        self._email_notify_check.toggled.connect(self._update_email_fields_enabled)
        layout.addWidget(self._email_notify_check)

        email_form = QFormLayout()
        email_form.setSpacing(8)

        self._email_recipient_edit = QLineEdit(self._settings.email_recipient)
        self._email_recipient_edit.setPlaceholderText("destino@exemplo.com")
        self._add_bound_row(email_form, "settings.email.recipient", self._email_recipient_edit)

        smtp_row = QHBoxLayout()
        smtp_row.setSpacing(8)
        self._smtp_host_edit = QLineEdit(self._settings.smtp_host)
        self._smtp_host_edit.setPlaceholderText(t("settings.email.smtp_host_placeholder"))
        smtp_row.addWidget(self._smtp_host_edit, 1)

        self._smtp_port_lbl = QLabel(t("common.port"))
        smtp_row.addWidget(self._smtp_port_lbl)
        self._smtp_port_spin = QSpinBox()
        self._smtp_port_spin.setRange(1, 65535)
        self._smtp_port_spin.setValue(self._settings.smtp_port)
        self._smtp_port_spin.setFixedWidth(104)
        smtp_row.addWidget(self._smtp_port_spin)

        self._smtp_tls_check = QCheckBox("TLS")
        self._smtp_tls_check.setChecked(self._settings.smtp_use_tls)
        smtp_row.addWidget(self._smtp_tls_check)
        self._add_bound_row(email_form, "settings.email.smtp_server", smtp_row)

        self._smtp_user_edit = QLineEdit(self._settings.smtp_username)
        self._smtp_user_edit.setPlaceholderText("remetente@gmail.com")
        self._add_bound_row(email_form, "settings.email.sender", self._smtp_user_edit)

        smtp_pass_row = QHBoxLayout()
        smtp_pass_row.setSpacing(8)
        self._smtp_pass_edit = QLineEdit(saved_smtp_password or "")
        self._smtp_pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._smtp_pass_edit.setPlaceholderText(t("settings.email.password_placeholder"))
        smtp_pass_row.addWidget(self._smtp_pass_edit, 1)

        self._toggle_smtp_pass_btn = QPushButton(t("common.show"))
        self._toggle_smtp_pass_btn.setCheckable(True)
        self._toggle_smtp_pass_btn.toggled.connect(self._toggle_smtp_password_visibility)
        smtp_pass_row.addWidget(self._toggle_smtp_pass_btn)
        self._add_bound_row(email_form, "settings.email.password", smtp_pass_row)

        test_email_row = QHBoxLayout()
        self._test_email_btn = QPushButton(t("settings.email.test_btn"))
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

    def _build_security_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        self._security_title = QLabel(t("settings.security.title"))
        self._security_title.setObjectName("SectionHeader")
        layout.addWidget(self._security_title)

        self._security_enable_check = QCheckBox(t("settings.security.enable"))
        self._security_enable_check.setChecked(self._settings.security_monitor_enabled)
        self._security_enable_check.toggled.connect(self._handle_security_toggle)
        layout.addWidget(self._security_enable_check)

        self._security_desc_lbl = QLabel(t("settings.security.desc"))
        self._security_desc_lbl.setObjectName("MutedText")
        self._security_desc_lbl.setWordWrap(True)
        layout.addWidget(self._security_desc_lbl)

        controls_row = QHBoxLayout()
        controls_row.setSpacing(8)
        self._security_freq_lbl = QLabel(t("settings.security.frequency"))
        controls_row.addWidget(self._security_freq_lbl)

        self._security_freq_combo = QComboBox()
        self._security_freq_combo.addItem(t("settings.security.freq_12h"), 12)
        self._security_freq_combo.addItem(t("settings.security.freq_24h"), 24)
        self._security_freq_combo.addItem(t("settings.security.freq_7d"), 168)
        freq_idx = self._security_freq_combo.findData(
            self._settings.security_check_interval_hours
        )
        self._security_freq_combo.setCurrentIndex(freq_idx if freq_idx >= 0 else 1)
        self._security_freq_combo.currentIndexChanged.connect(self._handle_security_freq_changed)
        controls_row.addWidget(self._security_freq_combo)

        controls_row.addStretch(1)

        self._security_restore_btn = QPushButton(
            t("settings.security.restore_ignored", count=len(self._ignored_ids))
        )
        self._security_restore_btn.setEnabled(bool(self._ignored_ids))
        self._security_restore_btn.clicked.connect(self._handle_restore_ignored_click)
        controls_row.addWidget(self._security_restore_btn)

        self._security_check_btn = QPushButton(t("settings.security.check_now"))
        self._security_check_btn.setObjectName("PrimaryButton")
        self._security_check_btn.clicked.connect(self._handle_check_security_click)
        controls_row.addWidget(self._security_check_btn)
        layout.addLayout(controls_row)

        self._security_whitelist_lbl = QLabel(t("settings.security.whitelist_note"))
        self._security_whitelist_lbl.setObjectName("MutedText")
        self._security_whitelist_lbl.setWordWrap(True)
        layout.addWidget(self._security_whitelist_lbl)

        self._security_last_check_lbl = QLabel(t("settings.security.last_check_never"))
        self._security_last_check_lbl.setObjectName("MutedText")
        layout.addWidget(self._security_last_check_lbl)

        self._security_action_feedback = QLabel("")
        self._security_action_feedback.setObjectName("AlertInfo")
        self._security_action_feedback.setWordWrap(True)
        self._security_action_feedback.setVisible(False)
        layout.addWidget(self._security_action_feedback)

        self._security_disabled_hint = QLabel(t("settings.security.disabled_hint"))
        self._security_disabled_hint.setObjectName("AlertWarning")
        self._security_disabled_hint.setWordWrap(True)
        self._security_disabled_hint.setVisible(False)
        layout.addWidget(self._security_disabled_hint)

        self._security_components_header = QLabel(t("settings.security.components_title"))
        self._security_components_header.setObjectName("SectionHeader")
        layout.addWidget(self._security_components_header)

        self._security_components_host = QWidget()
        self._security_components_layout = QVBoxLayout(self._security_components_host)
        self._security_components_layout.setContentsMargins(0, 0, 0, 0)
        self._security_components_layout.setSpacing(8)
        layout.addWidget(self._security_components_host)

        self._security_alerts_header = QLabel(t("settings.security.alerts_title"))
        self._security_alerts_header.setObjectName("SectionHeader")
        layout.addWidget(self._security_alerts_header)

        self._security_alerts_host = QWidget()
        self._security_alerts_layout = QVBoxLayout(self._security_alerts_host)
        self._security_alerts_layout.setContentsMargins(0, 0, 0, 0)
        self._security_alerts_layout.setSpacing(8)
        layout.addWidget(self._security_alerts_host)

        layout.addStretch(1)
        scroll.setWidget(tab)
        return scroll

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

        self._about_desc_lbl = QLabel(t("settings.about.desc"))
        self._about_desc_lbl.setObjectName("MutedText")
        self._about_desc_lbl.setWordWrap(True)
        title_col.addWidget(self._about_desc_lbl)
        header.addLayout(title_col, 1)
        layout.addLayout(header)

        credits_card = QFrame()
        credits_card.setObjectName("AboutCard")
        card_layout = QVBoxLayout(credits_card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(8)

        self._about_credits_lbl = QLabel(t("settings.about.credits"))
        self._about_credits_lbl.setObjectName("AboutBody")
        card_layout.addWidget(self._about_credits_lbl)

        self._about_legal_lbl = QLabel(t("settings.about.legal"))
        self._about_legal_lbl.setWordWrap(True)
        self._about_legal_lbl.setObjectName("MutedText")
        card_layout.addWidget(self._about_legal_lbl)

        self._about_links_lbl = QLabel("")
        self._about_links_lbl.setOpenExternalLinks(True)
        self._about_links_lbl.setObjectName("AboutBody")
        self._refresh_about_links()
        card_layout.addWidget(self._about_links_lbl)

        layout.addWidget(credits_card)

        support_card = QFrame()
        support_card.setObjectName("AboutCard")
        support_layout = QVBoxLayout(support_card)
        support_layout.setContentsMargins(14, 12, 14, 12)
        support_layout.setSpacing(8)

        self._support_title_lbl = QLabel(t("settings.about.support_title"))
        self._support_title_lbl.setObjectName("SectionHeader")
        support_layout.addWidget(self._support_title_lbl)

        self.donation_label = QLabel(t("settings.about.support_body"))
        self.donation_label.setWordWrap(True)
        self.donation_label.setObjectName("MutedText")
        support_layout.addWidget(self.donation_label)

        pix_row = QHBoxLayout()
        pix_row.setSpacing(8)
        self.pix_key_edit = QLineEdit(PIX_DONATION_KEY)
        self.pix_key_edit.setReadOnly(True)
        self.pix_key_edit.setToolTip(t("settings.about.pix_tooltip"))
        pix_row.addWidget(self.pix_key_edit, 1)

        self._copy_pix_btn = QPushButton(t("settings.about.copy_pix"))
        self._copy_pix_btn.setObjectName("PrimaryButton")
        self._copy_pix_btn.clicked.connect(self._copy_pix_key)
        pix_row.addWidget(self._copy_pix_btn)
        support_layout.addLayout(pix_row)

        layout.addWidget(support_card)
        layout.addStretch(1)
        return tab

    def _refresh_about_links(self) -> None:
        link_color = "#0284C7" if self._settings.ui_theme == UITheme.LIGHT else "#38BDF8"
        self._about_links_lbl.setText(
            f'<b>{t("settings.about.github")}</b> '
            f'<a href="https://github.com/fsconrado/snxlinux" '
            f'style="color: {link_color};">github.com/fsconrado/snxlinux</a><br>'
            f'<b>{t("settings.about.contact")}</b> '
            f'<a href="https://github.com/fsconrado" '
            f'style="color: {link_color};">github.com/fsconrado</a>'
        )

    def _handle_language_selected(self, _idx: int) -> None:
        lang_code = str(self._language_combo.currentData() or "en")
        set_language(lang_code)
        self.retranslate_ui()
        if self._on_language_changed is not None:
            self._on_language_changed(lang_code)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(t("settings.title", app=APP_NAME))
        self.tab_widget.setTabText(self.TAB_GENERAL, t("settings.tab.general"))
        self.tab_widget.setTabText(self.TAB_EMAIL, t("settings.tab.email"))
        self.tab_widget.setTabText(self.TAB_SECURITY, t("settings.tab.security"))
        self.tab_widget.setTabText(self.TAB_ABOUT, t("settings.tab.about"))
        self._cancel_btn.setText(t("common.cancel"))
        self._save_btn.setText(t("common.save_settings"))

        for lbl, key in self._label_bindings:
            lbl.setText(t(key))

        self._lang_hint.setText(t("settings.general.language_hint"))
        for idx, key in enumerate(
            (
                "ui.layout.hero_ring",
                "ui.layout.cards",
                "ui.layout.compact_bar",
                "ui.layout.classic",
            )
        ):
            self._layout_combo.setItemText(idx, t(key))
        self._ui_hint.setText(t("ui.layout_hint"))
        self._theme_combo.setItemText(0, t("ui.theme.dark_default"))
        self._theme_combo.setItemText(1, t("ui.theme.light"))
        self._snxctl_edit.setPlaceholderText(t("settings.general.snxctl_placeholder"))
        self._browse_btn.setText(t("common.browse"))
        self._test_btn.setText(t("settings.general.test"))
        self._interval_combo.setItemText(0, t("settings.general.interval_3"))
        self._interval_combo.setItemText(1, t("settings.general.interval_5"))
        self._interval_combo.setItemText(2, t("settings.general.interval_10"))
        self._mock_check.setText(
            t("settings.general.mock_forced")
            if os.environ.get("SNXLINUX_MOCK") == "1"
            else t("settings.general.mock")
        )
        self._disconnect_quit_check.setText(t("settings.general.disconnect_quit"))
        self._notifications_check.setText(t("settings.general.notifications"))
        self._autostart_check.setText(t("settings.general.autostart"))

        # Email tab
        self._email_title.setText(t("settings.email.header"))
        self._email_notify_check.setText(t("settings.email.enable"))
        self._smtp_host_edit.setPlaceholderText(t("settings.email.smtp_host_placeholder"))
        self._smtp_port_lbl.setText(t("common.port"))
        self._smtp_pass_edit.setPlaceholderText(t("settings.email.password_placeholder"))
        self._toggle_smtp_pass_btn.setText(
            t("common.hide") if self._toggle_smtp_pass_btn.isChecked() else t("common.show")
        )
        self._test_email_btn.setText(t("settings.email.test_btn"))

        # Security tab
        self._security_title.setText(t("settings.security.title"))
        self._security_enable_check.setText(t("settings.security.enable"))
        self._security_desc_lbl.setText(t("settings.security.desc"))
        self._security_freq_lbl.setText(t("settings.security.frequency"))
        self._security_freq_combo.setItemText(0, t("settings.security.freq_12h"))
        self._security_freq_combo.setItemText(1, t("settings.security.freq_24h"))
        self._security_freq_combo.setItemText(2, t("settings.security.freq_7d"))
        self._security_whitelist_lbl.setText(t("settings.security.whitelist_note"))
        self._security_disabled_hint.setText(t("settings.security.disabled_hint"))
        self._security_components_header.setText(t("settings.security.components_title"))
        self._security_alerts_header.setText(t("settings.security.alerts_title"))
        self.refresh_security_report(self._security_report, self._ignored_ids)

        # About tab
        self._about_desc_lbl.setText(t("settings.about.desc"))
        self._about_credits_lbl.setText(t("settings.about.credits"))
        self._about_legal_lbl.setText(t("settings.about.legal"))
        self._refresh_about_links()
        self._support_title_lbl.setText(t("settings.about.support_title"))
        self.donation_label.setText(t("settings.about.support_body"))
        self.pix_key_edit.setToolTip(t("settings.about.pix_tooltip"))
        self._copy_pix_btn.setText(t("settings.about.copy_pix"))

    def reject(self) -> None:
        if get_language() != self._original_language:
            set_language(self._original_language)
            if self._on_language_changed is not None:
                self._on_language_changed(self._original_language)
        super().reject()

    def _copy_pix_key(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(PIX_DONATION_KEY)
        self._copy_pix_btn.setText(t("settings.about.copied_pix"))
        QTimer.singleShot(
            2000, lambda: self._copy_pix_btn.setText(t("settings.about.copy_pix"))
        )

    def _handle_security_toggle(self, enabled: bool) -> None:
        hours = int(self._security_freq_combo.currentData() or 24)
        self._security_disabled_hint.setVisible(
            not enabled and self._security_report.checked_at is None
        )
        if self._on_toggle_security_monitor is not None:
            self._on_toggle_security_monitor(enabled, hours)

    def _handle_security_freq_changed(self, _idx: int) -> None:
        enabled = self._security_enable_check.isChecked()
        hours = int(self._security_freq_combo.currentData() or 24)
        if enabled and self._on_toggle_security_monitor is not None:
            self._on_toggle_security_monitor(enabled, hours)

    def _handle_check_security_click(self) -> None:
        self._security_busy = True
        self._security_check_btn.setEnabled(False)
        self._security_check_btn.setText(t("settings.security.checking"))
        self._security_action_feedback.setVisible(False)
        if self._on_check_security is not None:
            self._on_check_security()

    def _handle_restore_ignored_click(self) -> None:
        self._ignored_ids.clear()
        if self._on_restore_ignored_alerts is not None:
            self._on_restore_ignored_alerts()
        self.refresh_security_report(self._security_report, self._ignored_ids)

    def _handle_ignore_alert_click(self, alert_id: str) -> None:
        if alert_id not in self._ignored_ids:
            self._ignored_ids.append(alert_id)
        if self._on_ignore_security_alert is not None:
            self._on_ignore_security_alert(alert_id)
        self.refresh_security_report(self._security_report, self._ignored_ids)

    @staticmethod
    def _open_official_url(url: str) -> None:
        validated = TrustedReferenceSources.validate_url(url)
        QDesktopServices.openUrl(QUrl(validated))

    def _confirm_update_snx_rs(self, alert: SecurityAlert) -> None:
        target_ver = alert.latest_version or alert.fixed_version or ""
        dl_url = alert.release_download_url or ""
        if not dl_url:
            self._open_official_url(alert.reference_url)
            return
        reply = QMessageBox.warning(
            self,
            t("settings.security.confirm_update_title"),
            t(
                "settings.security.confirm_update_body",
                source=alert.source_label,
                version=target_ver,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes and self._on_update_component is not None:
            self._security_busy = True
            self._security_check_btn.setEnabled(False)
            self._on_update_component(alert.component, dl_url, target_ver)

    def _confirm_rollback_component(self, comp: ComponentSecurityStatus) -> None:
        if comp.backup_info is None:
            return
        reply = QMessageBox.warning(
            self,
            t("settings.security.confirm_rollback_title"),
            t(
                "settings.security.confirm_rollback_body",
                current=comp.installed_version or t("settings.security.unknown"),
                previous=comp.backup_info.version,
                source=comp.source_label,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes and self._on_rollback_component is not None:
            self._security_busy = True
            self._security_check_btn.setEnabled(False)
            self._on_rollback_component(comp.component)

    def _confirm_delete_old_backup(self, comp: ComponentSecurityStatus) -> None:
        if comp.backup_info is None:
            return
        reply = QMessageBox.warning(
            self,
            t("settings.security.confirm_delete_title", version=comp.backup_info.version),
            t(
                "settings.security.confirm_delete_body",
                version=comp.backup_info.version,
                source=comp.source_label,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes and self._on_delete_old_backup is not None:
            self._on_delete_old_backup(comp.component)

    @staticmethod
    def _clear_layout(target_layout: QVBoxLayout) -> None:
        while target_layout.count():
            item = target_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()

    def show_security_action_feedback(self, ok: bool, message: str) -> None:
        self._security_busy = False
        self._security_check_btn.setEnabled(True)
        self._security_check_btn.setText(t("settings.security.check_now"))
        self._security_action_feedback.setObjectName("AlertInfo" if ok else "AlertError")
        self._security_action_feedback.style().unpolish(self._security_action_feedback)
        self._security_action_feedback.style().polish(self._security_action_feedback)
        self._security_action_feedback.setText(message)
        self._security_action_feedback.setVisible(True)

    def refresh_security_report(
        self,
        report: SecurityCheckReport,
        ignored_ids: Optional[list[str]] = None,
    ) -> None:
        self._security_report = report
        if ignored_ids is not None:
            self._ignored_ids = list(ignored_ids)

        self._security_busy = False
        self._security_check_btn.setEnabled(True)
        self._security_check_btn.setText(t("settings.security.check_now"))

        ignored_count = report.ignored_count(self._ignored_ids)
        self._security_restore_btn.setText(
            t("settings.security.restore_ignored", count=ignored_count)
        )
        self._security_restore_btn.setEnabled(ignored_count > 0)

        if report.checked_at is not None:
            ts = report.checked_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
            self._security_last_check_lbl.setText(
                t("settings.security.last_check_at", timestamp=ts)
            )
        else:
            self._security_last_check_lbl.setText(t("settings.security.last_check_never"))

        self._security_disabled_hint.setVisible(
            not self._security_enable_check.isChecked() and report.checked_at is None
        )

        if report.error_message:
            self._security_action_feedback.setObjectName("AlertWarning")
            self._security_action_feedback.style().unpolish(self._security_action_feedback)
            self._security_action_feedback.style().polish(self._security_action_feedback)
            self._security_action_feedback.setText(report.error_message)
            self._security_action_feedback.setVisible(True)

        # Renderiza cards dos componentes monitorados
        self._clear_layout(self._security_components_layout)
        for comp in report.components:
            card = QFrame()
            card.setObjectName("ProfileCard")
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(12, 10, 12, 10)
            c_layout.setSpacing(6)

            top = QHBoxLayout()
            name_lbl = QLabel(comp.display_name)
            name_lbl.setObjectName("ProfileCardTitle")
            top.addWidget(name_lbl, 1)

            ver_lbl = QLabel(
                f"{t('settings.security.installed')} {comp.installed_version or t('settings.security.unknown')}  •  "
                f"{t('settings.security.latest')} {comp.latest_version or '—'}"
            )
            ver_lbl.setObjectName("MonoMetric")
            top.addWidget(ver_lbl)
            c_layout.addLayout(top)

            src_lbl = QLabel(f"{t('settings.security.source_label')} {comp.source_label}")
            src_lbl.setObjectName("MutedText")
            src_lbl.setWordWrap(True)
            c_layout.addWidget(src_lbl)

            if comp.release_summary:
                rel_lbl = QLabel(comp.release_summary)
                rel_lbl.setWordWrap(True)
                rel_lbl.setObjectName("AboutBody")
                c_layout.addWidget(rel_lbl)

            actions = QHBoxLayout()
            actions.setSpacing(8)
            rel_btn = QPushButton(t("settings.security.view_release"))
            rel_btn.setObjectName("CompactChipButton")
            rel_btn.clicked.connect(
                lambda _c=False, url=comp.release_url: self._open_official_url(url)
            )
            actions.addWidget(rel_btn)

            if comp.policy == UpdatePolicy.MANAGED_EXTERNAL_UPDATE and comp.backup_info is not None:
                b_ver = comp.backup_info.version
                rb_btn = QPushButton(t("settings.security.rollback_btn", version=b_ver))
                rb_btn.clicked.connect(
                    lambda _c=False, c_obj=comp: self._confirm_rollback_component(c_obj)
                )
                actions.addWidget(rb_btn)

                del_btn = QPushButton(t("settings.security.delete_old_btn", version=b_ver))
                del_btn.setObjectName("DangerButton")
                del_btn.clicked.connect(
                    lambda _c=False, c_obj=comp: self._confirm_delete_old_backup(c_obj)
                )
                actions.addWidget(del_btn)

            actions.addStretch(1)
            c_layout.addLayout(actions)
            self._security_components_layout.addWidget(card)

        # Renderiza alertas visíveis (filtrando os ignorados)
        self._clear_layout(self._security_alerts_layout)
        visible_alerts = report.visible_alerts(self._ignored_ids)
        if report.checked_at is not None and not visible_alerts:
            ok_lbl = QLabel(t("settings.security.no_alerts"))
            ok_lbl.setObjectName("MutedText")
            self._security_alerts_layout.addWidget(ok_lbl)
            return

        sev_key_map = {
            AlertSeverity.CRITICAL: "settings.security.sev_critical",
            AlertSeverity.HIGH: "settings.security.sev_high",
            AlertSeverity.MEDIUM: "settings.security.sev_medium",
            AlertSeverity.LOW: "settings.security.sev_low",
            AlertSeverity.UPDATE: "settings.security.sev_update",
        }
        for alert in visible_alerts:
            a_card = QFrame()
            a_card.setObjectName("ProfileCard")
            a_layout = QVBoxLayout(a_card)
            a_layout.setContentsMargins(12, 10, 12, 10)
            a_layout.setSpacing(6)

            sev_txt = t(sev_key_map.get(alert.severity, "settings.security.sev_medium"))
            kind_txt = t(
                "settings.security.kind_vuln"
                if alert.kind == AlertKind.VULNERABILITY
                else "settings.security.kind_update"
            )
            title_lbl = QLabel(f"[{sev_txt} • {kind_txt}] {alert.title}")
            title_lbl.setObjectName("ProfileCardTitle")
            title_lbl.setWordWrap(True)
            a_layout.addWidget(title_lbl)

            if alert.summary:
                sum_lbl = QLabel(alert.summary)
                sum_lbl.setObjectName("AboutBody")
                sum_lbl.setWordWrap(True)
                a_layout.addWidget(sum_lbl)

            src_lbl = QLabel(f"{t('settings.security.source_label')} {alert.source_label}")
            src_lbl.setObjectName("MutedText")
            src_lbl.setWordWrap(True)
            a_layout.addWidget(src_lbl)

            btn_row = QHBoxLayout()
            btn_row.setSpacing(8)
            if alert.policy == UpdatePolicy.REPORT_TO_DEVELOPER:
                dev_btn = QPushButton(t("settings.security.report_dev"))
                dev_btn.setObjectName("PrimaryButton")
                dev_btn.clicked.connect(
                    lambda _c=False, al=alert: self._open_official_url(
                        build_developer_issue_url(al)
                    )
                )
                btn_row.addWidget(dev_btn)
            elif alert.policy == UpdatePolicy.MANAGED_EXTERNAL_UPDATE and alert.release_download_url:
                target_ver = alert.latest_version or alert.fixed_version or ""
                upd_btn = QPushButton(t("settings.security.update_btn", version=target_ver))
                upd_btn.setObjectName("PrimaryButton")
                upd_btn.clicked.connect(
                    lambda _c=False, al=alert: self._confirm_update_snx_rs(al)
                )
                btn_row.addWidget(upd_btn)

            ref_btn = QPushButton(t("settings.security.view_release"))
            ref_btn.clicked.connect(
                lambda _c=False, u=alert.reference_url: self._open_official_url(u)
            )
            btn_row.addWidget(ref_btn)

            btn_row.addStretch(1)

            ign_btn = QPushButton(t("settings.security.ignore"))
            ign_btn.clicked.connect(
                lambda _c=False, aid=alert.id: self._handle_ignore_alert_click(aid)
            )
            btn_row.addWidget(ign_btn)
            a_layout.addLayout(btn_row)

            self._security_alerts_layout.addWidget(a_card)

    def result_settings(self) -> AppSettings:
        custom_path = self._snxctl_edit.text().strip() or None
        interval = int(self._interval_combo.currentData() or 5)
        ui_layout = _parse_enum(
            UILayoutMode,
            self._layout_combo.currentData(),
            UILayoutMode.HERO_RING,
        )
        ui_theme = _parse_enum(
            UITheme,
            self._theme_combo.currentData(),
            UITheme.DARK,
        )
        lang_code = str(self._language_combo.currentData() or "en")
        sec_hours = int(self._security_freq_combo.currentData() or 24)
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
            language=lang_code,
            security_monitor_enabled=self._security_enable_check.isChecked(),
            security_check_interval_hours=sec_hours,
            ignored_security_alerts=list(self._ignored_ids),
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
        self._toggle_smtp_pass_btn.setText(
            t("common.hide") if visible else t("common.show")
        )

    def _browse_snxctl(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            t("settings.general.snxctl_dialog"),
            "/usr/local/bin",
            t("common.all_files_filter"),
        )
        if selected:
            self._snxctl_edit.setText(selected)

    def _handle_test_click(self) -> None:
        self._test_btn.setEnabled(False)
        self._test_result_label.setVisible(True)
        self._test_result_label.setText(t("settings.general.testing"))
        self._test_result_label.setStyleSheet("color: #A1A1AA;")

        custom_path = self._snxctl_edit.text().strip() or None
        self._on_test_snxctl(custom_path, self._apply_test_result)

    def _apply_test_result(self, diag: SystemDiagnostics) -> None:
        is_light = self._theme_combo.currentData() == UITheme.LIGHT.value
        self._test_btn.setEnabled(True)
        self._test_result_label.setVisible(True)
        if diag.is_healthy:
            ver = diag.snxctl_version or "snxctl"
            self._test_result_label.setText(
                t("settings.general.test_ok", path=diag.snxctl_path, ver=ver)
            )
            self._test_result_label.setStyleSheet(
                "color: #15803D;" if is_light else "color: #4ADE80;"
            )
        elif diag.snxctl_found:
            self._test_result_label.setText(
                t("settings.general.test_stopped", path=diag.snxctl_path)
            )
            self._test_result_label.setStyleSheet(
                "color: #B45309;" if is_light else "color: #FBBF24;"
            )
        else:
            self._test_result_label.setText(
                diag.message or t("settings.general.test_missing")
            )
            self._test_result_label.setStyleSheet(
                "color: #DC2626;" if is_light else "color: #F87171;"
            )

    def _handle_test_email_click(self) -> None:
        if self._on_test_email is None:
            return
        self._test_email_btn.setEnabled(False)
        self._email_test_label.setVisible(True)
        self._email_test_label.setText(t("settings.email.sending"))
        self._email_test_label.setStyleSheet("color: #A1A1AA;")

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

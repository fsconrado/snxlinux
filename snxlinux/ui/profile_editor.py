"""Editor de perfis VPN com sincronização imediata e auto-save."""

from __future__ import annotations

import shlex
from copy import deepcopy
from enum import Enum
from typing import Callable, Optional, TypeVar
from uuid import UUID

from PySide6.QtCore import QSignalBlocker, QTimer, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from snxlinux.core.i18n import t
from snxlinux.core.models import (
    AuthMethod,
    GatewayInspectionResult,
    IKEVersion,
    IPsecTransportType,
    TransportMode,
    VPNProfile,
)


E = TypeVar("E", bound=Enum)


def _coerce_enum(enum_cls: type[E], raw: object, default: E) -> E:
    if isinstance(raw, enum_cls):
        return raw
    if raw is None:
        return default
    try:
        return enum_cls(str(raw))
    except ValueError:
        return default


def _parse_extra_args(text: str) -> list[str]:
    stripped = text.strip()
    if not stripped:
        return []
    try:
        return shlex.split(stripped)
    except ValueError:
        return stripped.split()


class ProfileEditorWidget(QFrame):
    """Formulário completo do perfil VPN com sincronização e auto-save imediato."""

    def __init__(
        self,
        on_profile_changed: Callable[[VPNProfile, str], None],
        on_detect_gateway: Callable[[UUID], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("EditorCard")
        self._on_profile_changed = on_profile_changed
        self._on_detect_gateway = on_detect_gateway

        self._loading = False
        self._current_profile: Optional[VPNProfile] = None
        self._label_bindings: list[tuple[QLabel, str]] = []
        self._picker_controls: list[tuple[QLineEdit, QPushButton, QPushButton, str, str]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Estado vazio quando nenhum perfil está selecionado
        self._empty_label = QLabel(t("editor.empty"))
        self._empty_label.setObjectName("MutedText")
        self._empty_label.setWordWrap(True)
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setContentsMargins(16, 36, 16, 36)
        root.addWidget(self._empty_label)

        self._form_container = QWidget()
        form_root = QVBoxLayout(self._form_container)
        form_root.setContentsMargins(0, 0, 0, 0)
        form_root.setSpacing(12)

        # Cabeçalho
        header_row = QHBoxLayout()
        self._header_title = QLabel(t("editor.title"))
        self._header_title.setObjectName("SectionHeader")
        header_row.addWidget(self._header_title)
        header_row.addStretch(1)

        self._saved_feedback = QLabel(t("editor.saved"))
        self._saved_feedback.setStyleSheet("color: #4ADE80; font-weight: 700;")
        self._saved_feedback.setVisible(False)
        header_row.addWidget(self._saved_feedback)

        self._save_btn = QPushButton(t("common.save_changes"))
        self._save_btn.setObjectName("PrimaryButton")
        self._save_btn.clicked.connect(self._handle_explicit_save)
        header_row.addWidget(self._save_btn)
        form_root.addLayout(header_row)

        form = QFormLayout()
        form.setSpacing(10)

        # Camada 1 — Essencial (sempre visível para uso rápido)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(t("editor.name_placeholder"))
        self._add_bound_row(form, "editor.name_label", self.name_edit)

        server_row = QHBoxLayout()
        server_row.setSpacing(8)
        self.server_edit = QLineEdit()
        self.server_edit.setPlaceholderText(t("editor.server_placeholder"))
        server_row.addWidget(self.server_edit, 1)

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(443)
        self.port_spin.setFixedWidth(106)
        self._server_port_lbl = QLabel(t("common.port"))
        server_row.addWidget(self._server_port_lbl)
        server_row.addWidget(self.port_spin)

        self.detect_btn = QPushButton(t("editor.detect_btn"))
        self.detect_btn.clicked.connect(self._handle_detect_click)
        server_row.addWidget(self.detect_btn)
        self._add_bound_row(form, "editor.server_label", server_row)

        self._detect_banner = QLabel("")
        self._detect_banner.setObjectName("AlertInfo")
        self._detect_banner.setWordWrap(True)
        self._detect_banner.setVisible(False)
        form.addRow("", self._detect_banner)

        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText(t("editor.username_placeholder"))
        self._add_bound_row(form, "editor.username_label", self.username_edit)

        pass_row = QHBoxLayout()
        pass_row.setSpacing(8)
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText(t("editor.password_placeholder"))
        pass_row.addWidget(self.password_edit, 1)

        self._toggle_pass_btn = QPushButton(t("common.show"))
        self._toggle_pass_btn.setCheckable(True)
        self._toggle_pass_btn.toggled.connect(self._toggle_password_visibility)
        pass_row.addWidget(self._toggle_pass_btn)
        self._add_bound_row(form, "editor.password_label", pass_row)

        self.save_keyring_check = QCheckBox(t("editor.save_keyring"))
        form.addRow("", self.save_keyring_check)

        form_root.addLayout(form)

        # Camada 2 — Intermediário (Conexão, Protocolo e Certificados)
        self._connection_toggle = QPushButton(f"▸ {t('editor.sec_connection')}")
        self._connection_toggle.setObjectName("SectionToggle")
        self._connection_toggle.setCheckable(True)
        self._connection_toggle.toggled.connect(self._toggle_connection_section)
        form_root.addWidget(self._connection_toggle)

        self._connection_box = QWidget()
        self._connection_box.setVisible(False)
        conn_form = QFormLayout(self._connection_box)
        conn_form.setContentsMargins(10, 6, 6, 4)
        conn_form.setSpacing(8)

        self.auth_combo = QComboBox()
        self.auth_combo.addItem(t("common.auto"), AuthMethod.AUTO.value)
        self.auth_combo.addItem(t("editor.auth.password"), AuthMethod.PASSWORD.value)
        self.auth_combo.addItem(t("editor.auth.password_otp"), AuthMethod.PASSWORD_WITH_OTP.value)
        self.auth_combo.addItem(t("editor.auth.certificate"), AuthMethod.CERTIFICATE.value)
        self.auth_combo.addItem(t("editor.auth.saml"), AuthMethod.SAML.value)
        self._add_bound_row(conn_form, "editor.auth_label", self.auth_combo)

        self.login_type_edit = QLineEdit()
        self.login_type_edit.setPlaceholderText(t("editor.login_type_placeholder"))
        self._add_bound_row(conn_form, "editor.login_type_label", self.login_type_edit)

        proto_row = QHBoxLayout()
        proto_row.setSpacing(10)
        self.transport_combo = QComboBox()
        self.transport_combo.addItem(t("common.auto"), TransportMode.AUTO.value)
        self.transport_combo.addItem(t("editor.transport.ssl"), TransportMode.SSL.value)
        self.transport_combo.addItem(t("editor.transport.ipsec"), TransportMode.IPSEC.value)
        proto_row.addWidget(self.transport_combo, 1)

        self._ike_lbl = QLabel(t("editor.ike_label"))
        proto_row.addWidget(self._ike_lbl)
        self.ike_combo = QComboBox()
        self.ike_combo.addItem(t("common.auto"), IKEVersion.AUTO.value)
        self.ike_combo.addItem(t("editor.ike.v2"), IKEVersion.V2.value)
        self.ike_combo.addItem(t("editor.ike.v1"), IKEVersion.V1.value)
        proto_row.addWidget(self.ike_combo, 1)
        self._add_bound_row(conn_form, "editor.protocol_label", proto_row)

        self.ignore_cert_check = QCheckBox(t("editor.ignore_cert"))
        self.ignore_cert_check.setToolTip(t("editor.ignore_cert_tooltip"))
        conn_form.addRow("", self.ignore_cert_check)

        self.cert_path_edit = self._add_file_picker(
            conn_form,
            "editor.cert_label",
            "editor.cert_dialog",
            "editor.cert_filter",
        )
        self.ca_path_edit = self._add_file_picker(
            conn_form,
            "editor.ca_label",
            "editor.ca_dialog",
            "editor.ca_filter",
        )
        self.custom_conf_edit = self._add_file_picker(
            conn_form,
            "editor.conf_label",
            "editor.conf_dialog",
            "editor.conf_filter",
        )

        form_root.addWidget(self._connection_box)

        # Camada 3 — Avançado (Rede, MTU e Reconexão)
        self._advanced_toggle = QPushButton(f"▸ {t('editor.sec_advanced')}")
        self._advanced_toggle.setObjectName("SectionToggle")
        self._advanced_toggle.setCheckable(True)
        self._advanced_toggle.toggled.connect(self._toggle_advanced)
        form_root.addWidget(self._advanced_toggle)

        self._advanced_box = QWidget()
        self._advanced_box.setVisible(False)
        adv_form = QFormLayout(self._advanced_box)
        adv_form.setContentsMargins(10, 6, 6, 4)
        adv_form.setSpacing(8)

        hc_row = QHBoxLayout()
        hc_row.setSpacing(8)
        self.hc_host_edit = QLineEdit()
        self.hc_host_edit.setPlaceholderText(t("editor.hc_placeholder"))
        hc_row.addWidget(self.hc_host_edit, 1)
        self._hc_port_lbl = QLabel(t("common.port"))
        hc_row.addWidget(self._hc_port_lbl)
        self.hc_port_spin = QSpinBox()
        self.hc_port_spin.setRange(1, 65535)
        self.hc_port_spin.setValue(443)
        self.hc_port_spin.setFixedWidth(106)
        hc_row.addWidget(self.hc_port_spin)
        self._add_bound_row(adv_form, "editor.hc_label", hc_row)

        self.ike_persist_check = QCheckBox(t("editor.ike_persist"))
        self.ike_persist_check.setToolTip(t("editor.ike_persist_tooltip"))
        adv_form.addRow("", self.ike_persist_check)

        # Rotas adicionais, MTU e transporte IPsec (conflito Wi-Fi / rede)
        self.routes_edit = QLineEdit()
        self.routes_edit.setPlaceholderText(t("editor.routes_placeholder"))
        self.routes_edit.setToolTip(t("editor.routes_tooltip"))
        self._add_bound_row(adv_form, "editor.routes_label", self.routes_edit)

        mtu_row = QHBoxLayout()
        mtu_row.setSpacing(6)
        self.mtu_edit = QLineEdit()
        self.mtu_edit.setPlaceholderText(t("editor.mtu_auto"))
        self.mtu_edit.setFixedWidth(100)
        mtu_row.addWidget(self.mtu_edit)

        self.mtu_1350_btn = QPushButton("1350")
        self.mtu_1350_btn.setToolTip(t("editor.mtu_1350_tooltip"))
        self.mtu_1350_btn.clicked.connect(lambda: self.mtu_edit.setText("1350"))
        mtu_row.addWidget(self.mtu_1350_btn)

        self.mtu_auto_btn = QPushButton(t("editor.mtu_auto"))
        self.mtu_auto_btn.setToolTip(t("editor.mtu_auto_tooltip"))
        self.mtu_auto_btn.clicked.connect(lambda: self.mtu_edit.clear())
        mtu_row.addWidget(self.mtu_auto_btn)
        mtu_row.addStretch(1)
        self._add_bound_row(adv_form, "editor.mtu_label", mtu_row)

        self.ipsec_transport_combo = QComboBox()
        self.ipsec_transport_combo.addItem(t("common.auto"), IPsecTransportType.AUTO.value)
        self.ipsec_transport_combo.addItem(t("editor.ipsec_transport.udp"), IPsecTransportType.UDP.value)
        self.ipsec_transport_combo.addItem(t("editor.ipsec_transport.tcpt"), IPsecTransportType.TCPT.value)
        self.ipsec_transport_combo.addItem(t("editor.ipsec_transport.kernel"), IPsecTransportType.KERNEL.value)
        self._add_bound_row(adv_form, "editor.ipsec_transport_label", self.ipsec_transport_combo)

        self.set_routing_domains_check = QCheckBox(t("editor.routing_domains"))
        adv_form.addRow("", self.set_routing_domains_check)

        self.default_route_check = QCheckBox(t("editor.default_route"))
        adv_form.addRow("", self.default_route_check)

        self.disable_ipv6_check = QCheckBox(t("editor.disable_ipv6"))
        adv_form.addRow("", self.disable_ipv6_check)

        self.auto_reconnect_check = QCheckBox(t("editor.auto_reconnect"))
        adv_form.addRow("", self.auto_reconnect_check)

        persist_row = QHBoxLayout()
        persist_row.setSpacing(8)
        self.auto_reconnect_persistent_check = QCheckBox(t("editor.persistent_reconnect"))
        persist_row.addWidget(self.auto_reconnect_persistent_check)
        self.auto_reconnect_interval_spin = QSpinBox()
        self.auto_reconnect_interval_spin.setRange(1, 1440)
        self.auto_reconnect_interval_spin.setValue(30)
        self.auto_reconnect_interval_spin.setSuffix(t("editor.minutes_suffix"))
        self.auto_reconnect_interval_spin.setFixedWidth(118)
        persist_row.addWidget(self.auto_reconnect_interval_spin)
        persist_row.addStretch(1)
        adv_form.addRow("", persist_row)

        self.auto_reconnect_check.toggled.connect(self._update_reconnect_controls_enabled)
        self.auto_reconnect_persistent_check.toggled.connect(
            self._update_reconnect_controls_enabled
        )

        self.extra_args_edit = QLineEdit()
        self.extra_args_edit.setPlaceholderText(t("editor.extra_args_placeholder"))
        self._add_bound_row(adv_form, "editor.extra_args_label", self.extra_args_edit)

        form_root.addWidget(self._advanced_box)
        root.addWidget(self._form_container)

        self._connect_auto_save_signals()
        self.load_profile(None, None)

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

    def _add_file_picker(
        self,
        form: QFormLayout,
        label_key: str,
        dialog_title_key: str,
        file_filter_key: str,
    ) -> QLineEdit:
        row = QHBoxLayout()
        row.setSpacing(6)
        edit = QLineEdit()
        edit.setPlaceholderText(t("editor.no_file"))
        row.addWidget(edit, 1)

        browse_btn = QPushButton(t("common.select_file"))
        browse_btn.clicked.connect(
            lambda _checked=False, target=edit, tk=dialog_title_key, fk=file_filter_key: self._pick_file(
                target, t(tk), t(fk)
            )
        )
        row.addWidget(browse_btn)

        clear_btn = QPushButton(t("common.clear"))
        clear_btn.clicked.connect(lambda _checked=False, target=edit: target.clear())
        row.addWidget(clear_btn)

        self._picker_controls.append(
            (edit, browse_btn, clear_btn, dialog_title_key, file_filter_key)
        )
        self._add_bound_row(form, label_key, row)
        return edit

    def retranslate_ui(self) -> None:
        self._empty_label.setText(t("editor.empty"))
        self._header_title.setText(t("editor.title"))
        self._saved_feedback.setText(t("editor.saved"))
        self._save_btn.setText(t("common.save_changes"))
        for lbl, key in self._label_bindings:
            lbl.setText(t(key))
        self._server_port_lbl.setText(t("common.port"))
        self._hc_port_lbl.setText(t("common.port"))
        self._ike_lbl.setText(t("editor.ike_label"))

        self.name_edit.setPlaceholderText(t("editor.name_placeholder"))
        self.server_edit.setPlaceholderText(t("editor.server_placeholder"))
        self.detect_btn.setText(
            t("editor.detect_btn") if self.detect_btn.isEnabled() else t("editor.detecting")
        )
        self.username_edit.setPlaceholderText(t("editor.username_placeholder"))
        self.password_edit.setPlaceholderText(t("editor.password_placeholder"))
        self._toggle_pass_btn.setText(
            t("common.hide") if self._toggle_pass_btn.isChecked() else t("common.show")
        )
        self.save_keyring_check.setText(t("editor.save_keyring"))

        self._toggle_connection_section(self._connection_toggle.isChecked())
        for combo, keys in (
            (
                self.auth_combo,
                (
                    "common.auto",
                    "editor.auth.password",
                    "editor.auth.password_otp",
                    "editor.auth.certificate",
                    "editor.auth.saml",
                ),
            ),
            (
                self.transport_combo,
                ("common.auto", "editor.transport.ssl", "editor.transport.ipsec"),
            ),
            (
                self.ike_combo,
                ("common.auto", "editor.ike.v2", "editor.ike.v1"),
            ),
            (
                self.ipsec_transport_combo,
                (
                    "common.auto",
                    "editor.ipsec_transport.udp",
                    "editor.ipsec_transport.tcpt",
                    "editor.ipsec_transport.kernel",
                ),
            ),
        ):
            for idx, key in enumerate(keys):
                if idx < combo.count():
                    combo.setItemText(idx, t(key))

        self.login_type_edit.setPlaceholderText(t("editor.login_type_placeholder"))
        self.ignore_cert_check.setText(t("editor.ignore_cert"))
        self.ignore_cert_check.setToolTip(t("editor.ignore_cert_tooltip"))
        for edit, browse_btn, clear_btn, _tk, _fk in self._picker_controls:
            edit.setPlaceholderText(t("editor.no_file"))
            browse_btn.setText(t("common.select_file"))
            clear_btn.setText(t("common.clear"))

        self._toggle_advanced(self._advanced_toggle.isChecked())
        self.hc_host_edit.setPlaceholderText(t("editor.hc_placeholder"))
        self.ike_persist_check.setText(t("editor.ike_persist"))
        self.ike_persist_check.setToolTip(t("editor.ike_persist_tooltip"))
        self.routes_edit.setPlaceholderText(t("editor.routes_placeholder"))
        self.routes_edit.setToolTip(t("editor.routes_tooltip"))
        self.mtu_edit.setPlaceholderText(t("editor.mtu_auto"))
        self.mtu_1350_btn.setToolTip(t("editor.mtu_1350_tooltip"))
        self.mtu_auto_btn.setText(t("editor.mtu_auto"))
        self.mtu_auto_btn.setToolTip(t("editor.mtu_auto_tooltip"))
        self.set_routing_domains_check.setText(t("editor.routing_domains"))
        self.default_route_check.setText(t("editor.default_route"))
        self.disable_ipv6_check.setText(t("editor.disable_ipv6"))
        self.auto_reconnect_check.setText(t("editor.auto_reconnect"))
        self.auto_reconnect_persistent_check.setText(t("editor.persistent_reconnect"))
        self.auto_reconnect_interval_spin.setSuffix(t("editor.minutes_suffix"))
        self.extra_args_edit.setPlaceholderText(t("editor.extra_args_placeholder"))

    def _pick_file(self, target: QLineEdit, title: str, file_filter: str) -> None:
        selected, _ = QFileDialog.getOpenFileName(self, title, "", file_filter)
        if selected:
            target.setText(selected)

    def _connect_auto_save_signals(self) -> None:
        for edit in (
            self.name_edit,
            self.server_edit,
            self.username_edit,
            self.login_type_edit,
            self.password_edit,
            self.cert_path_edit,
            self.ca_path_edit,
            self.custom_conf_edit,
            self.hc_host_edit,
            self.routes_edit,
            self.mtu_edit,
            self.extra_args_edit,
        ):
            edit.textChanged.connect(self._emit_auto_save)

        for spin in (self.port_spin, self.hc_port_spin, self.auto_reconnect_interval_spin):
            spin.valueChanged.connect(self._emit_auto_save)

        for combo in (
            self.auth_combo,
            self.transport_combo,
            self.ike_combo,
            self.ipsec_transport_combo,
        ):
            combo.currentIndexChanged.connect(self._emit_auto_save)

        for check in (
            self.save_keyring_check,
            self.ignore_cert_check,
            self.ike_persist_check,
            self.auto_reconnect_check,
            self.auto_reconnect_persistent_check,
            self.set_routing_domains_check,
            self.default_route_check,
            self.disable_ipv6_check,
        ):
            check.toggled.connect(self._emit_auto_save)

    def load_profile(
        self,
        profile: Optional[VPNProfile],
        saved_password: Optional[str],
    ) -> None:
        """Sincroniza todos os campos imediatamente com o perfil selecionado."""
        self._loading = True
        try:
            if profile is None:
                self._current_profile = None
                self._empty_label.setVisible(True)
                self._form_container.setVisible(False)
                return

            self._current_profile = deepcopy(profile)
            self._empty_label.setVisible(False)
            self._form_container.setVisible(True)
            self._detect_banner.setVisible(False)
            self._detect_banner.setText("")

            widgets = [
                self.name_edit,
                self.server_edit,
                self.port_spin,
                self.auth_combo,
                self.transport_combo,
                self.ike_combo,
                self.username_edit,
                self.login_type_edit,
                self.password_edit,
                self.save_keyring_check,
                self.ignore_cert_check,
                self.cert_path_edit,
                self.ca_path_edit,
                self.custom_conf_edit,
                self.hc_host_edit,
                self.hc_port_spin,
                self.ike_persist_check,
                self.auto_reconnect_check,
                self.auto_reconnect_persistent_check,
                self.auto_reconnect_interval_spin,
                self.routes_edit,
                self.mtu_edit,
                self.ipsec_transport_combo,
                self.set_routing_domains_check,
                self.default_route_check,
                self.disable_ipv6_check,
                self.extra_args_edit,
            ]
            blockers = [QSignalBlocker(w) for w in widgets]
            try:
                self.name_edit.setText(profile.name)
                self.server_edit.setText(profile.server_address)
                self.port_spin.setValue(profile.port)

                self._set_combo_value(self.auth_combo, profile.auth_method)
                self._set_combo_value(self.transport_combo, profile.transport)
                self._set_combo_value(self.ike_combo, profile.ike_version)

                self.username_edit.setText(profile.username)
                self.login_type_edit.setText(profile.login_type or "")
                self.password_edit.setText(saved_password or "")

                self.save_keyring_check.setChecked(profile.save_credentials_in_keyring)
                self.ignore_cert_check.setChecked(profile.ignore_server_cert)

                self.cert_path_edit.setText(profile.certificate_path or "")
                self.ca_path_edit.setText(profile.ca_cert_path or "")
                self.custom_conf_edit.setText(profile.custom_config_path or "")

                self.hc_host_edit.setText(profile.health_check_host or "")
                self.hc_port_spin.setValue(profile.health_check_port)
                self.ike_persist_check.setChecked(profile.ike_persist)
                self.auto_reconnect_check.setChecked(profile.auto_reconnect)
                self.auto_reconnect_persistent_check.setChecked(
                    profile.auto_reconnect_persistent
                )
                self.auto_reconnect_interval_spin.setValue(
                    profile.auto_reconnect_interval_minutes
                )
                self._update_reconnect_controls_enabled()
                self.routes_edit.setText(", ".join(profile.additional_routes))
                self.mtu_edit.setText(str(profile.mtu) if profile.mtu is not None else "")
                self._set_combo_value(
                    self.ipsec_transport_combo,
                    profile.ipsec_transport_type,
                )
                self.set_routing_domains_check.setChecked(profile.set_routing_domains)
                self.default_route_check.setChecked(profile.default_route)
                self.disable_ipv6_check.setChecked(profile.disable_ipv6)
                self.extra_args_edit.setText(" ".join(profile.extra_arguments))
            finally:
                del blockers
        finally:
            self._loading = False

    @staticmethod
    def _set_combo_value(combo: QComboBox, value: object) -> None:
        target = value.value if isinstance(value, Enum) else value
        idx = combo.findData(target)
        combo.setCurrentIndex(idx if idx >= 0 else 0)

    def current_password(self) -> str:
        return self.password_edit.text()

    def build_profile_snapshot(self) -> Optional[VPNProfile]:
        """Constrói um `VPNProfile` atualizado com os valores exatos na tela."""
        if self._current_profile is None:
            return None

        profile = deepcopy(self._current_profile)
        profile.name = self.name_edit.text().strip() or "Perfil VPN"
        profile.server_address = self.server_edit.text().strip()
        profile.port = int(self.port_spin.value())
        profile.auth_method = _coerce_enum(
            AuthMethod, self.auth_combo.currentData(), AuthMethod.AUTO
        )
        profile.transport = _coerce_enum(
            TransportMode, self.transport_combo.currentData(), TransportMode.AUTO
        )
        profile.ike_version = _coerce_enum(
            IKEVersion, self.ike_combo.currentData(), IKEVersion.AUTO
        )
        profile.username = self.username_edit.text().strip()
        profile.login_type = self.login_type_edit.text().strip() or None
        profile.save_credentials_in_keyring = self.save_keyring_check.isChecked()
        profile.ignore_server_cert = self.ignore_cert_check.isChecked()
        profile.certificate_path = self.cert_path_edit.text().strip() or None
        profile.ca_cert_path = self.ca_path_edit.text().strip() or None
        profile.custom_config_path = self.custom_conf_edit.text().strip() or None
        profile.health_check_host = self.hc_host_edit.text().strip() or None
        profile.health_check_port = int(self.hc_port_spin.value())
        profile.ike_persist = self.ike_persist_check.isChecked()
        profile.auto_reconnect = self.auto_reconnect_check.isChecked()
        profile.auto_reconnect_persistent = self.auto_reconnect_persistent_check.isChecked()
        profile.auto_reconnect_interval_minutes = int(
            self.auto_reconnect_interval_spin.value()
        )
        raw_routes = self.routes_edit.text().replace(";", ",")
        profile.additional_routes = [
            part.strip() for part in raw_routes.split(",") if part.strip()
        ]
        mtu_raw = self.mtu_edit.text().strip()
        if not mtu_raw:
            profile.mtu = None
        else:
            try:
                parsed_mtu = int(mtu_raw)
                profile.mtu = parsed_mtu if 576 <= parsed_mtu <= 9000 else profile.mtu
            except ValueError:
                pass
        profile.ipsec_transport_type = _coerce_enum(
            IPsecTransportType,
            self.ipsec_transport_combo.currentData(),
            IPsecTransportType.AUTO,
        )
        profile.set_routing_domains = self.set_routing_domains_check.isChecked()
        profile.default_route = self.default_route_check.isChecked()
        profile.disable_ipv6 = self.disable_ipv6_check.isChecked()
        profile.extra_arguments = _parse_extra_args(self.extra_args_edit.text())
        self._current_profile = deepcopy(profile)
        return profile

    def show_gateway_result(
        self,
        profile_id: UUID,
        result: GatewayInspectionResult,
    ) -> None:
        self.detect_btn.setEnabled(True)
        self.detect_btn.setText(t("editor.detect_btn"))

        if self._current_profile is None or self._current_profile.id != profile_id:
            return

        self._detect_banner.setVisible(True)
        if not result.success:
            err_msg = result.error.message if result.error else t("editor.detect_fail")
            self._detect_banner.setObjectName("AlertError")
            self._detect_banner.style().unpolish(self._detect_banner)
            self._detect_banner.style().polish(self._detect_banner)
            self._detect_banner.setText(err_msg)
            return

        methods_txt = (
            ", ".join(result.detected_methods)
            if result.detected_methods
            else t("editor.detect_unspecified")
        )
        login_txt = (
            ", ".join(result.login_types)
            if result.login_types
            else t("editor.login_type_placeholder")
        )
        self._detect_banner.setObjectName("AlertInfo")
        self._detect_banner.style().unpolish(self._detect_banner)
        self._detect_banner.style().polish(self._detect_banner)
        self._detect_banner.setText(
            t("editor.detect_result", methods=methods_txt, login_types=login_txt)
        )

        if result.suggested_login_type and not self.login_type_edit.text().strip():
            blocker = QSignalBlocker(self.login_type_edit)
            self.login_type_edit.setText(result.suggested_login_type)
            del blocker
            self._emit_auto_save()

    def _emit_auto_save(self, *_args: object) -> None:
        if self._loading or self._current_profile is None:
            return
        updated = self.build_profile_snapshot()
        if updated is not None:
            self._on_profile_changed(updated, self.password_edit.text())

    def _handle_explicit_save(self) -> None:
        if self._current_profile is None:
            return
        updated = self.build_profile_snapshot()
        if updated is not None:
            self._on_profile_changed(updated, self.password_edit.text())
            self._saved_feedback.setVisible(True)
            QTimer.singleShot(2500, lambda: self._saved_feedback.setVisible(False))

    def _handle_detect_click(self) -> None:
        if self._current_profile is None:
            return
        self._emit_auto_save()
        self.detect_btn.setEnabled(False)
        self.detect_btn.setText(t("editor.detecting"))
        self._on_detect_gateway(self._current_profile.id)

    def _toggle_password_visibility(self, visible: bool) -> None:
        self.password_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        )
        self._toggle_pass_btn.setText(t("common.hide") if visible else t("common.show"))

    def _toggle_connection_section(self, expanded: bool) -> None:
        self._connection_box.setVisible(expanded)
        arrow = "▾" if expanded else "▸"
        self._connection_toggle.setText(f"{arrow} {t('editor.sec_connection')}")

    def _toggle_advanced(self, expanded: bool) -> None:
        self._advanced_box.setVisible(expanded)
        arrow = "▾" if expanded else "▸"
        self._advanced_toggle.setText(f"{arrow} {t('editor.sec_advanced')}")

    def _update_reconnect_controls_enabled(self) -> None:
        auto_on = self.auto_reconnect_check.isChecked()
        self.auto_reconnect_persistent_check.setEnabled(auto_on)
        self.auto_reconnect_interval_spin.setEnabled(
            auto_on and self.auto_reconnect_persistent_check.isChecked()
        )

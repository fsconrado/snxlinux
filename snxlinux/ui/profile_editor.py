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

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Estado vazio quando nenhum perfil está selecionado
        self._empty_label = QLabel(
            "Nenhum perfil selecionado. Clique em \"+ Novo Perfil\" para começar."
        )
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
        header_title = QLabel("Configuração do Perfil")
        header_title.setObjectName("SectionHeader")
        header_row.addWidget(header_title)
        header_row.addStretch(1)

        self._saved_feedback = QLabel("Perfil salvo!")
        self._saved_feedback.setStyleSheet("color: #4ADE80; font-weight: 700;")
        self._saved_feedback.setVisible(False)
        header_row.addWidget(self._saved_feedback)

        self._save_btn = QPushButton("Salvar Alterações")
        self._save_btn.setObjectName("PrimaryButton")
        self._save_btn.clicked.connect(self._handle_explicit_save)
        header_row.addWidget(self._save_btn)
        form_root.addLayout(header_row)

        form = QFormLayout()
        form.setSpacing(10)

        # Camada 1 — Essencial (sempre visível para uso rápido)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Ex: VPN Corporativa")
        form.addRow("Nome do Perfil:", self.name_edit)

        server_row = QHBoxLayout()
        server_row.setSpacing(8)
        self.server_edit = QLineEdit()
        self.server_edit.setPlaceholderText("vpn.empresa.com.br")
        server_row.addWidget(self.server_edit, 1)

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(443)
        self.port_spin.setFixedWidth(106)
        server_row.addWidget(QLabel("Porta:"))
        server_row.addWidget(self.port_spin)

        self.detect_btn = QPushButton("Detectar Servidor")
        self.detect_btn.clicked.connect(self._handle_detect_click)
        server_row.addWidget(self.detect_btn)
        form.addRow("Servidor:", server_row)

        self._detect_banner = QLabel("")
        self._detect_banner.setObjectName("AlertInfo")
        self._detect_banner.setWordWrap(True)
        self._detect_banner.setVisible(False)
        form.addRow("", self._detect_banner)

        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("usuario.corporativo")
        form.addRow("Usuário:", self.username_edit)

        pass_row = QHBoxLayout()
        pass_row.setSpacing(8)
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Senha armazenada no Keyring")
        pass_row.addWidget(self.password_edit, 1)

        self._toggle_pass_btn = QPushButton("Mostrar")
        self._toggle_pass_btn.setCheckable(True)
        self._toggle_pass_btn.toggled.connect(self._toggle_password_visibility)
        pass_row.addWidget(self._toggle_pass_btn)
        form.addRow("Senha:", pass_row)

        self.save_keyring_check = QCheckBox(
            "Salvar senha com segurança no Keyring do Linux"
        )
        form.addRow("", self.save_keyring_check)

        form_root.addLayout(form)

        # Camada 2 — Intermediário (Conexão, Protocolo e Certificados)
        self._connection_toggle = QPushButton("▸ Conexão e Certificados")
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
        self.auth_combo.addItem("Automático", AuthMethod.AUTO.value)
        self.auth_combo.addItem("Usuário e Senha", AuthMethod.PASSWORD.value)
        self.auth_combo.addItem("Usuário, Senha + Token/OTP", AuthMethod.PASSWORD_WITH_OTP.value)
        self.auth_combo.addItem("Certificado (.p12/.pfx)", AuthMethod.CERTIFICATE.value)
        self.auth_combo.addItem("SAML / SSO", AuthMethod.SAML.value)
        conn_form.addRow("Autenticação:", self.auth_combo)

        self.login_type_edit = QLineEdit()
        self.login_type_edit.setPlaceholderText("vpn (padrão)")
        conn_form.addRow("Login Type:", self.login_type_edit)

        proto_row = QHBoxLayout()
        proto_row.setSpacing(10)
        self.transport_combo = QComboBox()
        self.transport_combo.addItem("Automático", TransportMode.AUTO.value)
        self.transport_combo.addItem("SSL / SNX", TransportMode.SSL.value)
        self.transport_combo.addItem("IPsec", TransportMode.IPSEC.value)
        proto_row.addWidget(self.transport_combo, 1)

        proto_row.addWidget(QLabel("Versão IKE:"))
        self.ike_combo = QComboBox()
        self.ike_combo.addItem("Automático", IKEVersion.AUTO.value)
        self.ike_combo.addItem("IKEv2 (Recomendado)", IKEVersion.V2.value)
        self.ike_combo.addItem("IKEv1", IKEVersion.V1.value)
        proto_row.addWidget(self.ike_combo, 1)
        conn_form.addRow("Protocolo:", proto_row)

        self.ignore_cert_check = QCheckBox(
            "Ignorar validação do certificado SSL do servidor"
        )
        self.ignore_cert_check.setToolTip(
            "Útil quando o gateway VPN corporativo usa certificado autoassinado "
            "ou emitido por uma Autoridade Certificadora (CA) institucional não instalada no sistema."
        )
        conn_form.addRow("", self.ignore_cert_check)

        self.cert_path_edit = self._add_file_picker(
            conn_form,
            "Certificado (.p12/.pfx):",
            "Selecionar Certificado Cliente",
            "Certificados PKCS#12 (*.p12 *.pfx);;Todos os arquivos (*)",
        )
        self.ca_path_edit = self._add_file_picker(
            conn_form,
            "CA Customizado:",
            "Selecionar Certificado CA",
            "Certificados CA (*.pem *.crt *.der);;Todos os arquivos (*)",
        )
        self.custom_conf_edit = self._add_file_picker(
            conn_form,
            "Arquivo .conf Customizado:",
            "Selecionar Arquivo de Configuração snx-rs",
            "Arquivos de Configuração (*.conf);;Todos os arquivos (*)",
        )

        form_root.addWidget(self._connection_box)

        # Camada 3 — Avançado (Rede, MTU e Reconexão)
        self._advanced_toggle = QPushButton("▸ Avançado (Rede, MTU e Reconexão)")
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
        self.hc_host_edit.setPlaceholderText("Ex: intranet.corp.local ou 10.0.0.10")
        hc_row.addWidget(self.hc_host_edit, 1)
        hc_row.addWidget(QLabel("Porta:"))
        self.hc_port_spin = QSpinBox()
        self.hc_port_spin.setRange(1, 65535)
        self.hc_port_spin.setValue(443)
        self.hc_port_spin.setFixedWidth(106)
        hc_row.addWidget(self.hc_port_spin)
        adv_form.addRow("Health-Check TCP:", hc_row)

        self.ike_persist_check = QCheckBox("Manter sessão IKE persistente (ike-persist=true)")
        self.ike_persist_check.setToolTip(
            "Desativado por padrão para evitar loops de IKE SA expired e quedas por timeout."
        )
        adv_form.addRow("", self.ike_persist_check)

        # Rotas adicionais, MTU e transporte IPsec (conflito Wi-Fi / rede)
        self.routes_edit = QLineEdit()
        self.routes_edit.setPlaceholderText("ex: 10.0.0.10/32, 192.168.10.0/24")
        self.routes_edit.setToolTip(
            "CIDRs separados por vírgula. IPs sem máscara são normalizados para /32 automaticamente "
            "(útil quando a faixa da empresa conflita com o Wi-Fi local)."
        )
        adv_form.addRow("Rotas adicionais:", self.routes_edit)

        mtu_row = QHBoxLayout()
        mtu_row.setSpacing(6)
        self.mtu_edit = QLineEdit()
        self.mtu_edit.setPlaceholderText("Auto")
        self.mtu_edit.setFixedWidth(100)
        mtu_row.addWidget(self.mtu_edit)

        self.mtu_1350_btn = QPushButton("1350")
        self.mtu_1350_btn.setToolTip("Define MTU recomendado de 1350 bytes")
        self.mtu_1350_btn.clicked.connect(lambda: self.mtu_edit.setText("1350"))
        mtu_row.addWidget(self.mtu_1350_btn)

        self.mtu_auto_btn = QPushButton("Auto")
        self.mtu_auto_btn.setToolTip("Usa MTU padrão do sistema")
        self.mtu_auto_btn.clicked.connect(lambda: self.mtu_edit.clear())
        mtu_row.addWidget(self.mtu_auto_btn)
        mtu_row.addStretch(1)
        adv_form.addRow("MTU do Túnel:", mtu_row)

        self.ipsec_transport_combo = QComboBox()
        self.ipsec_transport_combo.addItem("Automático", IPsecTransportType.AUTO.value)
        self.ipsec_transport_combo.addItem("UDP", IPsecTransportType.UDP.value)
        self.ipsec_transport_combo.addItem("TCP (tcpt)", IPsecTransportType.TCPT.value)
        self.ipsec_transport_combo.addItem("Kernel", IPsecTransportType.KERNEL.value)
        adv_form.addRow("Transporte IPsec:", self.ipsec_transport_combo)

        self.set_routing_domains_check = QCheckBox(
            "Aplicar domínios de roteamento DNS (set-routing-domains)"
        )
        adv_form.addRow("", self.set_routing_domains_check)

        self.default_route_check = QCheckBox(
            "Direcionar todo o tráfego pela VPN (default-route)"
        )
        adv_form.addRow("", self.default_route_check)

        self.disable_ipv6_check = QCheckBox(
            "Desabilitar IPv6 no túnel (disable-ipv6)"
        )
        adv_form.addRow("", self.disable_ipv6_check)

        self.auto_reconnect_check = QCheckBox("Reconectar automaticamente em caso de queda (até 3x)")
        adv_form.addRow("", self.auto_reconnect_check)

        persist_row = QHBoxLayout()
        persist_row.setSpacing(8)
        self.auto_reconnect_persistent_check = QCheckBox(
            "Continuar tentando periodicamente após 3 falhas a cada:"
        )
        persist_row.addWidget(self.auto_reconnect_persistent_check)
        self.auto_reconnect_interval_spin = QSpinBox()
        self.auto_reconnect_interval_spin.setRange(1, 1440)
        self.auto_reconnect_interval_spin.setValue(30)
        self.auto_reconnect_interval_spin.setSuffix(" min")
        self.auto_reconnect_interval_spin.setFixedWidth(118)
        persist_row.addWidget(self.auto_reconnect_interval_spin)
        persist_row.addStretch(1)
        adv_form.addRow("", persist_row)

        self.auto_reconnect_check.toggled.connect(self._update_reconnect_controls_enabled)
        self.auto_reconnect_persistent_check.toggled.connect(
            self._update_reconnect_controls_enabled
        )

        self.extra_args_edit = QLineEdit()
        self.extra_args_edit.setPlaceholderText("Ex: --timeout 30")
        adv_form.addRow("Argumentos extras:", self.extra_args_edit)

        form_root.addWidget(self._advanced_box)
        root.addWidget(self._form_container)

        self._connect_auto_save_signals()
        self.load_profile(None, None)

    def _add_file_picker(
        self,
        form: QFormLayout,
        label: str,
        dialog_title: str,
        file_filter: str,
    ) -> QLineEdit:
        row = QHBoxLayout()
        row.setSpacing(6)
        edit = QLineEdit()
        edit.setPlaceholderText("Nenhum arquivo selecionado")
        row.addWidget(edit, 1)

        browse_btn = QPushButton("Selecionar...")
        browse_btn.clicked.connect(
            lambda _checked=False, target=edit, t=dialog_title, f=file_filter: self._pick_file(
                target, t, f
            )
        )
        row.addWidget(browse_btn)

        clear_btn = QPushButton("Limpar")
        clear_btn.clicked.connect(lambda _checked=False, target=edit: target.clear())
        row.addWidget(clear_btn)

        form.addRow(label, row)
        return edit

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
        self.detect_btn.setText("Detectar Servidor")

        if self._current_profile is None or self._current_profile.id != profile_id:
            return

        self._detect_banner.setVisible(True)
        if not result.success:
            err_msg = result.error.message if result.error else "Falha ao detectar servidor."
            self._detect_banner.setObjectName("AlertError")
            self._detect_banner.style().unpolish(self._detect_banner)
            self._detect_banner.style().polish(self._detect_banner)
            self._detect_banner.setText(err_msg)
            return

        methods_txt = ", ".join(result.detected_methods) if result.detected_methods else "Não especificados"
        login_txt = ", ".join(result.login_types) if result.login_types else "vpn (padrão)"
        self._detect_banner.setObjectName("AlertInfo")
        self._detect_banner.style().unpolish(self._detect_banner)
        self._detect_banner.style().polish(self._detect_banner)
        self._detect_banner.setText(
            f"Métodos detectados: {methods_txt}  |  Login Types: {login_txt}"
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
        self.detect_btn.setText("Detectando...")
        self._on_detect_gateway(self._current_profile.id)

    def _toggle_password_visibility(self, visible: bool) -> None:
        self.password_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        )
        self._toggle_pass_btn.setText("Ocultar" if visible else "Mostrar")

    def _toggle_connection_section(self, expanded: bool) -> None:
        self._connection_box.setVisible(expanded)
        self._connection_toggle.setText(
            "▾ Conexão e Certificados" if expanded else "▸ Conexão e Certificados"
        )

    def _toggle_advanced(self, expanded: bool) -> None:
        self._advanced_box.setVisible(expanded)
        self._advanced_toggle.setText(
            "▾ Avançado (Rede, MTU e Reconexão)"
            if expanded
            else "▸ Avançado (Rede, MTU e Reconexão)"
        )

    def _update_reconnect_controls_enabled(self) -> None:
        auto_on = self.auto_reconnect_check.isChecked()
        self.auto_reconnect_persistent_check.setEnabled(auto_on)
        self.auto_reconnect_interval_spin.setEnabled(
            auto_on and self.auto_reconnect_persistent_check.isChecked()
        )

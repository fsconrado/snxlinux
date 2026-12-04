"""Janela principal do SNXLinux com modo compacto expansível, sidebar, editor e logs."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from PySide6.QtCore import QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from snxlinux import APP_NAME, __version__
from snxlinux.core.backend import SnxRsBackend
from snxlinux.core.models import (
    AppSettings,
    ConnectionState,
    ConnectionStatus,
    GatewayInspectionResult,
    LogEntry,
    SystemDiagnostics,
    VPNProfile,
)
from snxlinux.core.vpn_store import VPNStore
from snxlinux.ui.async_bridge import AsyncLoopRunner, QtStoreBridge
from snxlinux.ui.diagnostics_banner import DiagnosticsBanner
from snxlinux.ui.log_panel import LogPanelWidget
from snxlinux.ui.mfa_dialog import MFAPromptDialog
from snxlinux.ui.profile_editor import ProfileEditorWidget
from snxlinux.ui.settings_dialog import SettingsDialog
from snxlinux.ui.status_card import StatusCardWidget


class MainWindow(QMainWindow):
    """Janela principal do gerenciador de VPN SNXLinux."""

    _gateway_result_signal = Signal(object, object)
    _diag_test_result_signal = Signal(object, object)
    _email_test_result_signal = Signal(object, bool, str)

    def __init__(
        self,
        store: VPNStore,
        bridge: QtStoreBridge,
        loop_runner: AsyncLoopRunner,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self._bridge = bridge
        self._loop_runner = loop_runner
        self._allow_quit = False
        self._loaded_profile_id: Optional[UUID] = None
        self._mfa_dialog: Optional[MFAPromptDialog] = None
        self._is_compact = False

        self.setWindowTitle(f"{APP_NAME} — Gerenciador VPN Check Point")

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ==================== SIDEBAR ESQUERDA ====================
        self._sidebar = QWidget()
        self._sidebar.setObjectName("Sidebar")
        self._sidebar.setFixedWidth(250)
        side_layout = QVBoxLayout(self._sidebar)
        side_layout.setContentsMargins(14, 16, 14, 14)
        side_layout.setSpacing(10)

        title = QLabel(APP_NAME)
        title.setObjectName("AppTitle")
        side_layout.addWidget(title)

        subtitle = QLabel(f"Check Point • snx-rs  v{__version__}")
        subtitle.setObjectName("AppSubtitle")
        side_layout.addWidget(subtitle)

        self._new_profile_btn = QPushButton("+ Novo Perfil")
        self._new_profile_btn.setObjectName("PrimaryButton")
        self._new_profile_btn.clicked.connect(self._create_new_profile)
        side_layout.addWidget(self._new_profile_btn)

        self._profile_list = QListWidget()
        self._profile_list.setObjectName("ProfileList")
        self._profile_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._profile_list.currentItemChanged.connect(self._on_sidebar_selection_changed)
        self._profile_list.customContextMenuRequested.connect(self._open_profile_context_menu)
        side_layout.addWidget(self._profile_list, 1)

        side_actions = QHBoxLayout()
        side_actions.setSpacing(8)
        self._settings_btn = QPushButton("Configurações")
        self._settings_btn.clicked.connect(self.open_settings_dialog)
        side_actions.addWidget(self._settings_btn, 1)
        side_layout.addLayout(side_actions)

        root.addWidget(self._sidebar)

        # ==================== PAINEL PRINCIPAL DIREITO ====================
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(16, 14, 16, 14)
        right_layout.setSpacing(10)

        # Barra do Modo Compacto (visível apenas quando recolhido)
        self._compact_bar = QWidget()
        compact_layout = QHBoxLayout(self._compact_bar)
        compact_layout.setContentsMargins(0, 0, 0, 0)
        compact_layout.setSpacing(8)

        compact_title = QLabel(APP_NAME)
        compact_title.setObjectName("AppTitle")
        compact_layout.addWidget(compact_title)

        self._compact_profile_combo = QComboBox()
        self._compact_profile_combo.setMinimumWidth(160)
        self._compact_profile_combo.currentIndexChanged.connect(
            self._on_compact_profile_changed
        )
        compact_layout.addWidget(self._compact_profile_combo, 1)

        self._expand_btn = QPushButton("Expandir Configurações ▾")
        self._expand_btn.setObjectName("PrimaryButton")
        self._expand_btn.clicked.connect(lambda: self.set_compact_mode(False))
        compact_layout.addWidget(self._expand_btn)

        self._compact_logs_btn = QPushButton("Logs")
        self._compact_logs_btn.clicked.connect(self.focus_logs)
        compact_layout.addWidget(self._compact_logs_btn)

        self._compact_settings_btn = QPushButton("⚙")
        self._compact_settings_btn.setToolTip("Configurações")
        self._compact_settings_btn.setFixedWidth(38)
        self._compact_settings_btn.clicked.connect(lambda: self.open_settings_dialog(0))
        compact_layout.addWidget(self._compact_settings_btn)

        self._compact_about_btn = QPushButton("i")
        self._compact_about_btn.setToolTip("Sobre o SNXLinux")
        self._compact_about_btn.setFixedWidth(34)
        self._compact_about_btn.clicked.connect(lambda: self.open_settings_dialog(2))
        compact_layout.addWidget(self._compact_about_btn)

        right_layout.addWidget(self._compact_bar)

        # Barra do Modo Expandido (botão para recolher ao modo compacto)
        self._expanded_bar = QWidget()
        expanded_layout = QHBoxLayout(self._expanded_bar)
        expanded_layout.setContentsMargins(0, 0, 0, 0)
        expanded_layout.setSpacing(8)

        expanded_label = QLabel("Gerenciamento de Perfis & Logs")
        expanded_label.setStyleSheet("color: #94A3B8; font-size: 12px; font-weight: 600;")
        expanded_layout.addWidget(expanded_label)
        expanded_layout.addStretch(1)

        self._expanded_about_btn = QPushButton("i")
        self._expanded_about_btn.setToolTip("Sobre o SNXLinux")
        self._expanded_about_btn.setFixedWidth(34)
        self._expanded_about_btn.clicked.connect(lambda: self.open_settings_dialog(2))
        expanded_layout.addWidget(self._expanded_about_btn)

        self._collapse_btn = QPushButton("Modo Compacto ▴")
        self._collapse_btn.clicked.connect(lambda: self.set_compact_mode(True))
        expanded_layout.addWidget(self._collapse_btn)

        right_layout.addWidget(self._expanded_bar)

        self._diagnostics_banner = DiagnosticsBanner(on_recheck=self._recheck_diagnostics)
        right_layout.addWidget(self._diagnostics_banner)

        self._mock_banner = QFrame()
        self._mock_banner.setObjectName("MockBanner")
        mock_layout = QHBoxLayout(self._mock_banner)
        mock_layout.setContentsMargins(12, 7, 12, 7)
        mock_lbl = QLabel(
            "Modo Simulação (MockVPNBackend) ativo — conexões e túnel estão simulados."
        )
        mock_lbl.setStyleSheet("color: #7DD3FC; font-weight: 600; font-size: 12px;")
        mock_layout.addWidget(mock_lbl)
        right_layout.addWidget(self._mock_banner)

        self._status_card = StatusCardWidget(
            on_connect_clicked=self._handle_connect_clicked,
            on_disconnect_clicked=self._handle_disconnect_clicked,
        )
        right_layout.addWidget(self._status_card)

        self._splitter = QSplitter(Qt.Orientation.Vertical)
        self._splitter.setChildrenCollapsible(False)

        self._editor = ProfileEditorWidget(
            on_profile_changed=self._handle_profile_edited,
            on_detect_gateway=self._handle_detect_gateway,
        )
        editor_scroll = QScrollArea()
        editor_scroll.setWidgetResizable(True)
        editor_scroll.setWidget(self._editor)
        self._splitter.addWidget(editor_scroll)

        self._log_panel = LogPanelWidget(on_clear_requested=self._store.clear_logs)
        self._splitter.addWidget(self._log_panel)
        self._splitter.setSizes([430, 190])

        right_layout.addWidget(self._splitter, 1)
        root.addWidget(right_panel, 1)

        # Sinais internos para marshaling de callbacks assíncronos -> UI thread
        self._gateway_result_signal.connect(self._on_gateway_result_ready)
        self._diag_test_result_signal.connect(self._on_diag_test_result_ready)
        self._email_test_result_signal.connect(self._on_email_test_result_ready)

        # Conecta ponte Store -> UI
        self._bridge.state_changed.connect(self._on_state_changed)
        self._bridge.profiles_changed.connect(self._on_profiles_changed)
        self._bridge.log_added.connect(self._on_log_added)
        self._bridge.logs_cleared.connect(self._on_logs_cleared)
        self._bridge.settings_changed.connect(self._on_settings_changed)
        self._bridge.diagnostics_changed.connect(self._on_diagnostics_changed)

        # Estado inicial
        self._log_panel.set_entries(self._store.logs)
        self._refresh_mock_banner()
        self._on_profiles_changed(self._store.profiles)
        self._on_state_changed(self._store.state)
        self._on_diagnostics_changed(self._store.diagnostics)

        initial_compact = self._store.settings.compact_mode and bool(self._store.profiles)
        self.set_compact_mode(initial_compact, persist=False)

    @property
    def is_compact_mode(self) -> bool:
        return self._is_compact

    def set_compact_mode(self, compact: bool, persist: bool = True) -> None:
        """Alterna entre visualização compacta e visualização completa com editor/logs."""
        self._is_compact = compact
        if compact:
            self._sidebar.setVisible(False)
            self._splitter.setVisible(False)
            self._expanded_bar.setVisible(False)
            self._compact_bar.setVisible(True)
            self.setMinimumSize(500, 230)
            self.resize(600, 295)
        else:
            self._compact_bar.setVisible(False)
            self._expanded_bar.setVisible(True)
            self._sidebar.setVisible(True)
            self._splitter.setVisible(True)
            self.setMinimumSize(860, 620)
            self.resize(1080, 780)

        if persist:
            self._store.set_compact_mode(compact)

    def allow_quit(self) -> None:
        self._allow_quit = True

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._allow_quit:
            event.accept()
            return
        event.ignore()
        self.hide()

    def show_and_focus(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()

    def toggle_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.show_and_focus()

    def focus_logs(self) -> None:
        if self._is_compact:
            self.set_compact_mode(False)
        self.show_and_focus()
        sizes = self._splitter.sizes()
        if len(sizes) == 2 and sizes[1] < 160:
            total = max(400, sum(sizes))
            self._splitter.setSizes([int(total * 0.55), int(total * 0.45)])

    def open_settings_dialog(self, initial_tab: int = 0) -> None:
        dialog = SettingsDialog(
            settings=self._store.settings,
            on_test_snxctl=self._test_snxctl_async,
            saved_smtp_password=self._store.get_smtp_password(),
            on_test_email=self._test_email_async,
            initial_tab=initial_tab,
            parent=self,
        )
        if dialog.exec():
            new_settings = dialog.result_settings()
            smtp_pwd = dialog.smtp_password()
            self._loop_runner.submit(
                self._store.save_settings(new_settings, smtp_password=smtp_pwd)
            )

    def connect_profile_by_id(self, profile_id: UUID) -> None:
        self._store.select_profile(profile_id)
        password_override = (
            self._editor.current_password()
            if self._loaded_profile_id == profile_id
            else None
        )
        self._loop_runner.submit(
            self._store.connect(profile_id, password_override=password_override)
        )

    def disconnect_vpn(self) -> None:
        self._loop_runner.submit(self._store.disconnect())

    # ==================== HANDLERS DA SIDEBAR & EDITOR ====================

    def _create_new_profile(self) -> None:
        if self._is_compact:
            self.set_compact_mode(False)
        idx = len(self._store.profiles) + 1
        self._store.create_profile(name=f"Perfil VPN {idx}", server_address="")

    def _on_compact_profile_changed(self, _index: int) -> None:
        raw_id = self._compact_profile_combo.currentData()
        if not raw_id:
            return
        pid = UUID(str(raw_id))
        if self._store.selected_profile_id != pid:
            self._store.select_profile(pid)

    def _on_sidebar_selection_changed(
        self,
        current: Optional[QListWidgetItem],
        _previous: Optional[QListWidgetItem],
    ) -> None:
        if current is None:
            return
        raw_id = current.data(Qt.ItemDataRole.UserRole)
        if not raw_id:
            return
        pid = UUID(str(raw_id))
        if self._store.selected_profile_id != pid:
            self._store.select_profile(pid)
        else:
            self._sync_editor_to_selected()

    def _open_profile_context_menu(self, pos: QPoint) -> None:
        item = self._profile_list.itemAt(pos)
        if item is None:
            return
        pid = UUID(str(item.data(Qt.ItemDataRole.UserRole)))

        menu = QMenu(self)
        connect_act = QAction("Conectar", menu)
        connect_act.triggered.connect(lambda: self.connect_profile_by_id(pid))
        menu.addAction(connect_act)

        dup_act = QAction("Duplicar", menu)
        dup_act.triggered.connect(lambda: self._store.duplicate_profile(pid))
        menu.addAction(dup_act)

        menu.addSeparator()
        del_act = QAction("Excluir", menu)
        del_act.triggered.connect(lambda: self._confirm_delete_profile(pid))
        menu.addAction(del_act)

        menu.exec(self._profile_list.viewport().mapToGlobal(pos))

    def _confirm_delete_profile(self, profile_id: UUID) -> None:
        profile = self._store.get_profile(profile_id)
        if profile is None:
            return
        reply = QMessageBox.question(
            self,
            "Excluir Perfil",
            f"Deseja excluir o perfil \"{profile.name}\" e remover sua senha salva do Keyring?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._loop_runner.submit(self._store.delete_profile(profile_id))

    def _handle_profile_edited(self, profile: VPNProfile, password: str) -> None:
        self._store.update_profile(profile, password=password)

    def _handle_detect_gateway(self, profile_id: UUID) -> None:
        future = self._loop_runner.submit(self._store.inspect_gateway(profile_id))
        future.add_done_callback(
            lambda f: self._dispatch_gateway_result(profile_id, f)
        )

    def _dispatch_gateway_result(self, profile_id: UUID, future: object) -> None:
        try:
            result = future.result()  # type: ignore[attr-defined]
        except Exception as exc:
            result = GatewayInspectionResult(success=False, raw_output=str(exc))
        self._gateway_result_signal.emit(profile_id, result)

    def _on_gateway_result_ready(
        self,
        profile_id: UUID,
        result: GatewayInspectionResult,
    ) -> None:
        self._editor.show_gateway_result(profile_id, result)

    def _handle_connect_clicked(self) -> None:
        snapshot = self._editor.build_profile_snapshot()
        selected = self._store.get_profile(self._store.selected_profile_id)
        target = snapshot or selected

        if target is None:
            if self._is_compact:
                self.set_compact_mode(False)
            return

        if snapshot is not None:
            pwd = self._editor.current_password()
            self._store.update_profile(snapshot, password=pwd)
        else:
            pwd = None

        if not target.server_address.strip():
            if self._is_compact:
                self.set_compact_mode(False)
            self._editor.server_edit.setFocus()

        self._loop_runner.submit(
            self._store.connect(target.id, password_override=pwd)
        )

    def _handle_disconnect_clicked(self) -> None:
        self.disconnect_vpn()

    # ==================== HANDLERS DE DIAGNÓSTICO E CONFIG ====================

    def _recheck_diagnostics(self) -> None:
        self._loop_runner.submit(self._store.run_diagnostics())

    def _test_snxctl_async(
        self,
        custom_path: Optional[str],
        callback: object,
    ) -> None:
        probe_backend = SnxRsBackend(
            log_sanitizer=self._store.log_sanitizer,
            config_generator=self._store.config_generator,
            network_inspector=self._store.network_inspector,
            custom_snxctl_path=custom_path,
        )
        future = self._loop_runner.submit(probe_backend.diagnose())
        future.add_done_callback(
            lambda f: self._diag_test_result_signal.emit(callback, f.result())
        )

    def _on_diag_test_result_ready(
        self,
        callback: object,
        diag: SystemDiagnostics,
    ) -> None:
        if callable(callback):
            callback(diag)

    def _test_email_async(
        self,
        settings: AppSettings,
        smtp_password: Optional[str],
        callback: object,
    ) -> None:
        future = self._loop_runner.submit(
            self._store.send_test_email(settings, smtp_password)
        )

        def on_done(fut: object) -> None:
            try:
                fut.result()  # type: ignore[attr-defined]
                self._email_test_result_signal.emit(
                    callback, True, "E-mail de teste enviado com sucesso!"
                )
            except Exception as exc:
                self._email_test_result_signal.emit(
                    callback, False, f"Erro ao enviar: {exc}"
                )

        future.add_done_callback(on_done)

    def _on_email_test_result_ready(
        self,
        callback: object,
        ok: bool,
        message: str,
    ) -> None:
        if callable(callback):
            callback(ok, message)

    # ==================== SINCRONIZAÇÃO STORE -> UI ====================

    def _on_profiles_changed(self, profiles: list[VPNProfile]) -> None:
        selected_id = self._store.selected_profile_id
        if selected_id is None and profiles:
            selected_id = profiles[0].id
            self._store.selected_profile_id = selected_id

        self._rebuild_sidebar_list(profiles, selected_id)
        self._rebuild_compact_combo(profiles, selected_id)
        self._sync_editor_to_selected()
        self._status_card.update_view(
            self._store.state,
            self._store.get_profile(selected_id),
        )

    def _rebuild_sidebar_list(
        self,
        profiles: list[VPNProfile],
        selected_id: Optional[UUID],
    ) -> None:
        blocker = QSignalBlocker(self._profile_list)
        try:
            self._profile_list.clear()
            active_id = (
                self._store.state.session.profile_id
                if self._store.state.session and self._store.state.is_active_tunnel
                else None
            )
            for profile in profiles:
                if active_id == profile.id:
                    label = f"● {profile.name}"
                else:
                    label = f"  {profile.name}"

                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, str(profile.id))
                if active_id == profile.id:
                    item.setForeground(Qt.GlobalColor.green)
                self._profile_list.addItem(item)
                if profile.id == selected_id:
                    self._profile_list.setCurrentItem(item)
        finally:
            del blocker

    def _rebuild_compact_combo(
        self,
        profiles: list[VPNProfile],
        selected_id: Optional[UUID],
    ) -> None:
        blocker = QSignalBlocker(self._compact_profile_combo)
        try:
            self._compact_profile_combo.clear()
            if not profiles:
                self._compact_profile_combo.addItem("Nenhum perfil salvo", None)
                self._compact_profile_combo.setEnabled(False)
                return

            self._compact_profile_combo.setEnabled(True)
            active_id = (
                self._store.state.session.profile_id
                if self._store.state.session and self._store.state.is_active_tunnel
                else None
            )
            selected_idx = 0
            for idx, profile in enumerate(profiles):
                label = f"● {profile.name}" if active_id == profile.id else profile.name
                self._compact_profile_combo.addItem(label, str(profile.id))
                if profile.id == selected_id:
                    selected_idx = idx
            self._compact_profile_combo.setCurrentIndex(selected_idx)
        finally:
            del blocker

    def _sync_editor_to_selected(self) -> None:
        selected_id = self._store.selected_profile_id
        if selected_id == self._loaded_profile_id and selected_id is not None:
            return

        profile = self._store.get_profile(selected_id)
        if profile is None:
            self._loaded_profile_id = None
            self._editor.load_profile(None, None)
            return

        saved_pwd = (
            self._store.get_saved_password(profile.id)
            if profile.save_credentials_in_keyring
            else None
        )
        self._loaded_profile_id = profile.id
        self._editor.load_profile(profile, saved_pwd)

    def _on_state_changed(self, state: ConnectionState) -> None:
        selected = self._store.get_profile(self._store.selected_profile_id)
        self._status_card.update_view(state, selected)
        self._rebuild_sidebar_list(self._store.profiles, self._store.selected_profile_id)
        self._rebuild_compact_combo(self._store.profiles, self._store.selected_profile_id)

        if state.status == ConnectionStatus.AWAITING_MFA:
            self._open_mfa_dialog(state.mfa_prompt or "")
        elif self._mfa_dialog is not None:
            self._mfa_dialog.close()
            self._mfa_dialog = None

    def _open_mfa_dialog(self, prompt_text: str) -> None:
        if self._mfa_dialog is not None:
            return
        dialog = MFAPromptDialog(prompt_text=prompt_text, parent=self)
        self._mfa_dialog = dialog

        def on_finished(result_code: int) -> None:
            self._mfa_dialog = None
            if result_code == MFAPromptDialog.DialogCode.Accepted:
                self._store.submit_mfa(dialog.code())
            else:
                self._store.cancel_mfa()

        dialog.finished.connect(on_finished)
        dialog.open()

    def _on_log_added(self, entry: LogEntry) -> None:
        self._log_panel.append_entry(entry)

    def _on_logs_cleared(self) -> None:
        self._log_panel.clear_entries()

    def _on_settings_changed(self, _settings: AppSettings) -> None:
        self._refresh_mock_banner()
        self._diagnostics_banner.update_diagnostics(
            self._store.diagnostics,
            self._store.effective_mock_mode,
        )

    def _on_diagnostics_changed(self, diagnostics: SystemDiagnostics) -> None:
        self._diagnostics_banner.update_diagnostics(
            diagnostics,
            self._store.effective_mock_mode,
        )

    def _refresh_mock_banner(self) -> None:
        self._mock_banner.setVisible(self._store.effective_mock_mode)

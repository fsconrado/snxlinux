"""Janela principal do SNXLinux com múltiplos modos de interface minimalista e clássico."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from PySide6.QtCore import QPoint, QSignalBlocker, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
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
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from snxlinux import APP_NAME, __version__
from snxlinux.core.backend import SnxRsBackend
from snxlinux.core.i18n import get_language, set_language, t
from snxlinux.core.models import (
    AppSettings,
    ConnectionState,
    ConnectionStatus,
    GatewayInspectionResult,
    LogEntry,
    SystemDiagnostics,
    UILayoutMode,
    UITheme,
    VPNProfile,
)
from snxlinux.core.security_monitor import SecurityCheckReport, TrustedReferenceSources
from snxlinux.core.vpn_store import VPNStore
from snxlinux.ui.async_bridge import AsyncLoopRunner, QtStoreBridge
from snxlinux.ui.diagnostics_banner import DiagnosticsBanner
from snxlinux.ui.log_panel import LogPanelWidget
from snxlinux.ui.mfa_dialog import MFAPromptDialog
from snxlinux.ui.minimal_views import (
    ClampedContentWidget,
    CompactTabsView,
    HeroRingView,
    ProfileCardsView,
    SecurityShortcutButton,
)
from snxlinux.ui.profile_editor import ProfileEditorWidget
from snxlinux.ui.settings_dialog import SettingsDialog
from snxlinux.ui.status_card import StatusCardWidget
from snxlinux.ui.theme import stylesheet_for_theme


class _AdaptiveStackedWidget(QStackedWidget):
    """QStackedWidget que acompanha o sizeHint da página ativa para permitir encolher a janela."""

    def addWidget(self, widget: QWidget) -> int:
        idx = super().addWidget(widget)
        self._sync_policies()
        return idx

    def setCurrentIndex(self, index: int) -> None:
        super().setCurrentIndex(index)
        self._sync_policies()
        self.updateGeometry()

    def setCurrentWidget(self, widget: QWidget) -> None:
        super().setCurrentWidget(widget)
        self._sync_policies()
        self.updateGeometry()

    def _sync_policies(self) -> None:
        cur = self.currentWidget()
        for idx in range(self.count()):
            page = self.widget(idx)
            if page is None:
                continue
            if page is cur:
                page.setSizePolicy(
                    QSizePolicy.Policy.Expanding,
                    QSizePolicy.Policy.Expanding,
                )
            else:
                page.setSizePolicy(
                    QSizePolicy.Policy.Ignored,
                    QSizePolicy.Policy.Ignored,
                )
            page.updateGeometry()

    def sizeHint(self) -> QSize:
        cur = self.currentWidget()
        return cur.sizeHint() if cur is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        cur = self.currentWidget()
        return cur.minimumSizeHint() if cur is not None else super().minimumSizeHint()


class MainWindow(QMainWindow):
    """Janela principal do gerenciador de VPN SNXLinux com troca dinâmica de layout e tema."""

    _gateway_result_signal = Signal(object, object)
    _diag_test_result_signal = Signal(object, object)
    _email_test_result_signal = Signal(object, bool, str)
    _security_action_result_signal = Signal(bool, str)
    _snx_install_result_signal = Signal(bool, str, str)
    ui_language_changed = Signal(str)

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
        self._settings_dialog: Optional[SettingsDialog] = None
        self._is_compact = False
        self._current_layout: UILayoutMode = store.settings.ui_layout
        self._current_theme: Optional[UITheme] = None
        self._current_language: str = store.settings.language
        self._active_subview_mode: Optional[str] = None
        self._panel_mount_target = "classic"

        set_language(self._current_language)
        self.setWindowTitle(t("app.window_title"))

        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        # Banners globais (aparecem em qualquer layout quando necessários)
        self._banners_container = QWidget()
        banners_outer = QVBoxLayout(self._banners_container)
        banners_outer.setContentsMargins(0, 0, 0, 0)
        banners_outer.setSpacing(0)

        banners_inner = QWidget()
        banners_layout = QVBoxLayout(banners_inner)
        banners_layout.setContentsMargins(12, 10, 12, 6)
        banners_layout.setSpacing(6)

        self._diagnostics_banner = DiagnosticsBanner(
            on_recheck=self._recheck_diagnostics,
            on_install_snx=self._install_snx_rs_guided,
            on_start_service=self._start_snx_rs_service,
        )
        banners_layout.addWidget(self._diagnostics_banner)

        self._mock_banner = QFrame()
        self._mock_banner.setObjectName("MockBanner")
        mock_layout = QHBoxLayout(self._mock_banner)
        mock_layout.setContentsMargins(12, 7, 12, 7)
        self._mock_lbl = QLabel(t("banner.mock_active"))
        self._mock_lbl.setObjectName("MockBannerText")
        mock_layout.addWidget(self._mock_lbl)
        banners_layout.addWidget(self._mock_banner)

        banners_outer.addWidget(ClampedContentWidget(banners_inner, max_width=920))
        self._banners_container.setVisible(False)
        central_layout.addWidget(self._banners_container)

        # Pilha adaptativa contendo as 4 interfaces + subview auxiliar (editor/logs para A e B)
        self._root_stack = _AdaptiveStackedWidget()
        central_layout.addWidget(self._root_stack, 1)

        # Painéis compartilhados de editor e logs (movidos sob demanda entre layouts)
        self._editor = ProfileEditorWidget(
            on_profile_changed=self._handle_profile_edited,
            on_detect_gateway=self._handle_detect_gateway,
        )
        self._editor_scroll = QScrollArea()
        self._editor_scroll.setWidgetResizable(True)
        self._editor_scroll.setWidget(self._editor)

        self._log_panel = LogPanelWidget(on_clear_requested=self._store.clear_logs)

        self._classic_page = self._build_classic_page()
        self._cards_view = ProfileCardsView(
            on_select_profile=self._select_profile_by_id,
            on_toggle_profile=self._handle_card_toggle,
            on_edit_profile=lambda pid: self._open_subview("editor", pid),
            on_duplicate_profile=lambda pid: self._store.duplicate_profile(pid),
            on_delete_profile=self._confirm_delete_profile,
            on_new_profile=self._create_new_profile,
            on_open_logs=lambda: self._open_subview("logs"),
            on_open_settings=lambda: self.open_settings_dialog(SettingsDialog.TAB_GENERAL),
            on_open_about=lambda: self.open_settings_dialog(SettingsDialog.TAB_ABOUT),
            on_open_appearance=self.open_appearance_menu,
            on_reconnect_profile=self.reconnect_profile_by_id,
            on_open_security=lambda: self.open_settings_dialog(SettingsDialog.TAB_SECURITY),
        )
        self._hero_view = HeroRingView(
            on_profile_changed=self._select_profile_by_id,
            on_toggle_connect=self._toggle_selected_connection,
            on_new_profile=self._create_new_profile,
            on_edit_profile=lambda: self._open_subview(
                "editor", self._store.selected_profile_id
            ),
            on_open_logs=lambda: self._open_subview("logs"),
            on_open_settings=lambda: self.open_settings_dialog(SettingsDialog.TAB_GENERAL),
            on_open_about=lambda: self.open_settings_dialog(SettingsDialog.TAB_ABOUT),
            on_open_appearance=self.open_appearance_menu,
            on_reconnect=self.reconnect_vpn,
            on_open_security=lambda: self.open_settings_dialog(SettingsDialog.TAB_SECURITY),
        )
        self._compact_tabs_view = CompactTabsView(
            on_profile_changed=self._select_profile_by_id,
            on_toggle_connect=self._toggle_selected_connection,
            on_new_profile=self._create_new_profile,
            on_duplicate_profile=self._duplicate_selected_profile,
            on_delete_profile=self._delete_selected_profile,
            on_open_settings=lambda: self.open_settings_dialog(SettingsDialog.TAB_GENERAL),
            on_open_about=lambda: self.open_settings_dialog(SettingsDialog.TAB_ABOUT),
            on_drawer_toggled=self._on_compact_drawer_toggled,
            on_open_appearance=self.open_appearance_menu,
            on_reconnect=self.reconnect_vpn,
            on_open_security=lambda: self.open_settings_dialog(SettingsDialog.TAB_SECURITY),
        )
        self._subview_page = self._build_subview_page()

        self._root_stack.addWidget(self._classic_page)
        self._root_stack.addWidget(self._cards_view)
        self._root_stack.addWidget(self._hero_view)
        self._root_stack.addWidget(self._compact_tabs_view)
        self._root_stack.addWidget(self._subview_page)

        # Sinais internos para marshaling de callbacks assíncronos -> UI thread
        self._gateway_result_signal.connect(self._on_gateway_result_ready)
        self._diag_test_result_signal.connect(self._on_diag_test_result_ready)
        self._email_test_result_signal.connect(self._on_email_test_result_ready)
        self._security_action_result_signal.connect(self._on_security_action_result_ready)
        self._snx_install_result_signal.connect(self._on_snx_install_result_ready)

        # Conecta ponte Store -> UI
        self._bridge.state_changed.connect(self._on_state_changed)
        self._bridge.profiles_changed.connect(self._on_profiles_changed)
        self._bridge.log_added.connect(self._on_log_added)
        self._bridge.logs_cleared.connect(self._on_logs_cleared)
        self._bridge.settings_changed.connect(self._on_settings_changed)
        self._bridge.diagnostics_changed.connect(self._on_diagnostics_changed)
        self._bridge.security_changed.connect(self._on_security_changed)

        # Estado inicial
        self._log_panel.set_entries(self._store.logs)
        self._refresh_mock_banner()
        self._on_profiles_changed(self._store.profiles)
        self._on_state_changed(self._store.state)
        self._on_diagnostics_changed(self._store.diagnostics)

        initial_compact = self._store.settings.compact_mode and bool(self._store.profiles)
        self.set_compact_mode(initial_compact, persist=False)
        self.apply_ui_preferences(self._store.settings, force=True)
        self._refresh_security_indicators()

    def _build_classic_page(self) -> QWidget:
        page = QWidget()
        root = QHBoxLayout(page)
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

        self._sidebar_subtitle = QLabel(t("app.subtitle", version=__version__))
        self._sidebar_subtitle.setObjectName("AppSubtitle")
        side_layout.addWidget(self._sidebar_subtitle)

        self._new_profile_btn = QPushButton(t("common.new_profile"))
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
        self._settings_btn = QPushButton(t("nav.settings"))
        self._settings_btn.clicked.connect(lambda: self.open_settings_dialog(SettingsDialog.TAB_GENERAL))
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

        self._expand_btn = QPushButton(t("classic.expand_btn"))
        self._expand_btn.setObjectName("PrimaryButton")
        self._expand_btn.clicked.connect(lambda: self.set_compact_mode(False))
        compact_layout.addWidget(self._expand_btn)

        self._compact_visual_btn = QPushButton(t("ui.visual_btn"))
        self._compact_visual_btn.setObjectName("CompactChipButton")
        self._compact_visual_btn.setToolTip(t("ui.visual_tooltip"))
        self._compact_visual_btn.clicked.connect(
            lambda: self.open_appearance_menu(self._compact_visual_btn)
        )
        compact_layout.addWidget(self._compact_visual_btn)

        self._compact_security_btn = SecurityShortcutButton()
        self._compact_security_btn.clicked.connect(
            lambda: self.open_settings_dialog(SettingsDialog.TAB_SECURITY)
        )
        compact_layout.addWidget(self._compact_security_btn)

        self._compact_logs_btn = QPushButton(t("nav.logs"))
        self._compact_logs_btn.clicked.connect(self.focus_logs)
        compact_layout.addWidget(self._compact_logs_btn)

        self._compact_settings_btn = QPushButton("⚙")
        self._compact_settings_btn.setToolTip(t("nav.settings"))
        self._compact_settings_btn.setFixedWidth(38)
        self._compact_settings_btn.clicked.connect(
            lambda: self.open_settings_dialog(SettingsDialog.TAB_GENERAL)
        )
        compact_layout.addWidget(self._compact_settings_btn)

        self._compact_about_btn = QPushButton("i")
        self._compact_about_btn.setToolTip(t("nav.about_app", app=APP_NAME))
        self._compact_about_btn.setFixedWidth(34)
        self._compact_about_btn.clicked.connect(
            lambda: self.open_settings_dialog(SettingsDialog.TAB_ABOUT)
        )
        compact_layout.addWidget(self._compact_about_btn)

        right_layout.addWidget(self._compact_bar)

        # Barra do Modo Expandido (botão para recolher ao modo compacto)
        self._expanded_bar = QWidget()
        expanded_layout = QHBoxLayout(self._expanded_bar)
        expanded_layout.setContentsMargins(0, 0, 0, 0)
        expanded_layout.setSpacing(8)

        self._expanded_label = QLabel(t("classic.manage_header"))
        self._expanded_label.setObjectName("FieldLabel")
        expanded_layout.addWidget(self._expanded_label)
        expanded_layout.addStretch(1)

        self._expanded_visual_btn = QPushButton(t("ui.visual_btn"))
        self._expanded_visual_btn.setObjectName("CompactChipButton")
        self._expanded_visual_btn.setToolTip(t("ui.visual_tooltip"))
        self._expanded_visual_btn.clicked.connect(
            lambda: self.open_appearance_menu(self._expanded_visual_btn)
        )
        expanded_layout.addWidget(self._expanded_visual_btn)

        self._expanded_security_btn = SecurityShortcutButton()
        self._expanded_security_btn.clicked.connect(
            lambda: self.open_settings_dialog(SettingsDialog.TAB_SECURITY)
        )
        expanded_layout.addWidget(self._expanded_security_btn)

        self._expanded_about_btn = QPushButton("i")
        self._expanded_about_btn.setToolTip(t("nav.about_app", app=APP_NAME))
        self._expanded_about_btn.setFixedWidth(34)
        self._expanded_about_btn.clicked.connect(
            lambda: self.open_settings_dialog(SettingsDialog.TAB_ABOUT)
        )
        expanded_layout.addWidget(self._expanded_about_btn)

        self._collapse_btn = QPushButton(t("classic.collapse_btn"))
        self._collapse_btn.clicked.connect(lambda: self.set_compact_mode(True))
        expanded_layout.addWidget(self._collapse_btn)

        right_layout.addWidget(self._expanded_bar)

        self._status_card = StatusCardWidget(
            on_connect_clicked=self._handle_connect_clicked,
            on_disconnect_clicked=self._handle_disconnect_clicked,
            on_reconnect_clicked=self.reconnect_vpn,
        )
        right_layout.addWidget(self._status_card)

        self._splitter = QSplitter(Qt.Orientation.Vertical)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.addWidget(self._editor_scroll)
        self._splitter.addWidget(self._log_panel)
        self._splitter.setSizes([430, 190])

        right_layout.addWidget(self._splitter, 1)
        self._classic_right_clamped = ClampedContentWidget(right_panel, max_width=1440)
        root.addWidget(self._classic_right_clamped, 1)
        return page

    def _build_subview_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("SubViewPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("MinimalHeader")
        h_outer = QVBoxLayout(header)
        h_outer.setContentsMargins(0, 0, 0, 0)
        h_outer.setSpacing(0)

        header_inner = QWidget()
        h_layout = QHBoxLayout(header_inner)
        h_layout.setContentsMargins(14, 10, 14, 10)
        h_layout.setSpacing(8)

        self._subview_back_btn = QPushButton(t("common.back"))
        self._subview_back_btn.clicked.connect(self._close_subview)
        h_layout.addWidget(self._subview_back_btn)

        self._subview_title = QLabel(t("classic.subview_editor"))
        self._subview_title.setObjectName("SectionHeader")
        h_layout.addWidget(self._subview_title)
        h_layout.addStretch(1)

        self._subview_profile_actions = QWidget()
        pa_layout = QHBoxLayout(self._subview_profile_actions)
        pa_layout.setContentsMargins(0, 0, 0, 0)
        pa_layout.setSpacing(6)

        self._subview_new_btn = QPushButton(t("common.new"))
        self._subview_new_btn.setObjectName("PrimaryButton")
        self._subview_new_btn.clicked.connect(self._create_new_profile)
        pa_layout.addWidget(self._subview_new_btn)

        self._subview_dup_btn = QPushButton(t("common.duplicate"))
        self._subview_dup_btn.clicked.connect(self._duplicate_selected_profile)
        pa_layout.addWidget(self._subview_dup_btn)

        self._subview_del_btn = QPushButton(t("common.delete"))
        self._subview_del_btn.setObjectName("DangerButton")
        self._subview_del_btn.clicked.connect(self._delete_selected_profile)
        pa_layout.addWidget(self._subview_del_btn)

        h_layout.addWidget(self._subview_profile_actions)
        h_outer.addWidget(ClampedContentWidget(header_inner, max_width=840))
        layout.addWidget(header)

        content_wrap = QWidget()
        self._subview_content_layout = QVBoxLayout(content_wrap)
        self._subview_content_layout.setContentsMargins(14, 12, 14, 12)
        self._subview_content_layout.setSpacing(8)
        layout.addWidget(ClampedContentWidget(content_wrap, max_width=840), 1)

        return page

    # ==================== PROPRIEDADES & TROCA DINÂMICA DE UI ====================

    @property
    def is_compact_mode(self) -> bool:
        return self._is_compact

    @property
    def current_ui_layout(self) -> UILayoutMode:
        return self._current_layout

    def apply_ui_preferences(self, settings: AppSettings, force: bool = False) -> None:
        """Aplica tema visual, idioma e layout de interface imediatamente sem reiniciar."""
        theme = settings.ui_theme
        if force or self._current_theme != theme:
            self._current_theme = theme
            app = QApplication.instance()
            if isinstance(app, QApplication):
                app.setStyleSheet(stylesheet_for_theme(theme))
            is_dark = theme != UITheme.LIGHT
            self._cards_view.set_dark_mode(is_dark)
            self._hero_view.set_dark_mode(is_dark)
            self._compact_tabs_view.set_dark_mode(is_dark)
            self._compact_security_btn.set_dark_mode(is_dark)
            self._expanded_security_btn.set_dark_mode(is_dark)

        if force or self._current_language != settings.language:
            self._current_language = settings.language
            set_language(settings.language)
            self.retranslate_ui()

        if force or self._current_layout != settings.ui_layout:
            self.set_ui_layout(settings.ui_layout)

        self._refresh_security_indicators()

    def retranslate_ui(self) -> None:
        """Retraduz toda a interface visível ao vivo após troca de idioma."""
        self.setWindowTitle(t("app.window_title"))
        self._mock_lbl.setText(t("banner.mock_active"))

        self._sidebar_subtitle.setText(t("app.subtitle", version=__version__))
        self._new_profile_btn.setText(t("common.new_profile"))
        self._settings_btn.setText(t("nav.settings"))

        self._expand_btn.setText(t("classic.expand_btn"))
        self._compact_visual_btn.setText(t("ui.visual_btn"))
        self._compact_visual_btn.setToolTip(t("ui.visual_tooltip"))
        self._compact_security_btn.retranslate_ui()
        self._compact_logs_btn.setText(t("nav.logs"))
        self._compact_settings_btn.setToolTip(t("nav.settings"))
        self._compact_about_btn.setToolTip(t("nav.about_app", app=APP_NAME))

        self._expanded_label.setText(t("classic.manage_header"))
        self._expanded_visual_btn.setText(t("ui.visual_btn"))
        self._expanded_visual_btn.setToolTip(t("ui.visual_tooltip"))
        self._expanded_security_btn.retranslate_ui()
        self._expanded_about_btn.setToolTip(t("nav.about_app", app=APP_NAME))
        self._collapse_btn.setText(t("classic.collapse_btn"))

        self._subview_back_btn.setText(t("common.back"))
        self._subview_new_btn.setText(t("common.new"))
        self._subview_dup_btn.setText(t("common.duplicate"))
        self._subview_del_btn.setText(t("common.delete"))
        if self._active_subview_mode == "editor":
            self._subview_title.setText(t("classic.subview_editor"))
        elif self._active_subview_mode == "logs":
            self._subview_title.setText(t("classic.subview_logs"))
        else:
            self._subview_title.setText(t("classic.subview_editor"))

        self._editor.retranslate_ui()
        self._log_panel.retranslate_ui()
        self._status_card.retranslate_ui()
        self._diagnostics_banner.retranslate_ui()
        self._cards_view.retranslate_ui()
        self._hero_view.retranslate_ui()
        self._compact_tabs_view.retranslate_ui()

        self._rebuild_compact_combo(self._store.profiles, self._store.selected_profile_id)
        self._refresh_all_status_views()
        self._refresh_security_indicators()
        self.ui_language_changed.emit(get_language())

    def set_ui_layout(self, layout: UILayoutMode) -> None:
        """Alterna dinamicamente entre Alternativas A, B, C e Clássico."""
        self._current_layout = layout
        self._active_subview_mode = None

        if layout == UILayoutMode.CLASSIC:
            self._mount_shared_panels("classic")
            self._root_stack.setCurrentWidget(self._classic_page)
        elif layout == UILayoutMode.CARDS:
            self._mount_shared_panels("classic")
            self._root_stack.setCurrentWidget(self._cards_view)
        elif layout == UILayoutMode.HERO_RING:
            self._mount_shared_panels("classic")
            self._root_stack.setCurrentWidget(self._hero_view)
        elif layout == UILayoutMode.COMPACT_BAR:
            self._mount_shared_panels("compact_tabs")
            self._root_stack.setCurrentWidget(self._compact_tabs_view)

        self._apply_window_geometry()

    def _mount_shared_panels(self, target: str) -> None:
        """Move editor/logs com segurança entre layouts mantendo o mesmo pai raiz."""
        self._panel_mount_target = target
        if target == "classic":
            if self._splitter.indexOf(self._editor_scroll) == -1:
                self._splitter.insertWidget(0, self._editor_scroll)
            if self._splitter.indexOf(self._log_panel) == -1:
                self._splitter.addWidget(self._log_panel)
            self._editor_scroll.setVisible(True)
            self._log_panel.setVisible(True)
            self._splitter.setSizes([430, 190])
        elif target == "compact_tabs":
            ed_slot = self._compact_tabs_view.editor_slot_layout
            if ed_slot.indexOf(self._editor_scroll) == -1:
                ed_slot.addWidget(self._editor_scroll)
            lg_slot = self._compact_tabs_view.logs_slot_layout
            if lg_slot.indexOf(self._log_panel) == -1:
                lg_slot.addWidget(self._log_panel)
            self._editor_scroll.setVisible(True)
            self._log_panel.setVisible(True)
        elif target == "subview_editor":
            if self._splitter.indexOf(self._log_panel) == -1:
                self._splitter.addWidget(self._log_panel)
            if self._subview_content_layout.indexOf(self._editor_scroll) == -1:
                self._subview_content_layout.addWidget(self._editor_scroll)
            self._editor_scroll.setVisible(True)
        elif target == "subview_logs":
            if self._splitter.indexOf(self._editor_scroll) == -1:
                self._splitter.insertWidget(0, self._editor_scroll)
            if self._subview_content_layout.indexOf(self._log_panel) == -1:
                self._subview_content_layout.addWidget(self._log_panel)
            self._log_panel.setVisible(True)

    def _open_subview(self, mode: str, profile_id: Optional[UUID] = None) -> None:
        if mode == "editor":
            if profile_id is not None and self._store.selected_profile_id != profile_id:
                self._store.select_profile(profile_id)
            else:
                self._sync_editor_to_selected()
            self._mount_shared_panels("subview_editor")
            self._subview_title.setText(t("classic.subview_editor"))
            self._subview_profile_actions.setVisible(True)
            has_sel = self._store.selected_profile_id is not None
            self._subview_dup_btn.setEnabled(has_sel)
            self._subview_del_btn.setEnabled(has_sel)
        else:
            self._mount_shared_panels("subview_logs")
            self._subview_title.setText(t("classic.subview_logs"))
            self._subview_profile_actions.setVisible(False)

        self._active_subview_mode = mode
        self._root_stack.setCurrentWidget(self._subview_page)
        self._apply_window_geometry()

    def _close_subview(self) -> None:
        self._active_subview_mode = None
        if self._current_layout == UILayoutMode.HERO_RING:
            self._mount_shared_panels("classic")
            self._root_stack.setCurrentWidget(self._hero_view)
        elif self._current_layout == UILayoutMode.COMPACT_BAR:
            self._mount_shared_panels("compact_tabs")
            self._root_stack.setCurrentWidget(self._compact_tabs_view)
        elif self._current_layout == UILayoutMode.CLASSIC:
            self._mount_shared_panels("classic")
            self._root_stack.setCurrentWidget(self._classic_page)
        else:
            self._mount_shared_panels("classic")
            self._root_stack.setCurrentWidget(self._cards_view)
        self._apply_window_geometry()

    def _on_compact_drawer_toggled(self, expanded: bool) -> None:
        if self._current_layout == UILayoutMode.COMPACT_BAR:
            if expanded and self._panel_mount_target != "compact_tabs":
                self._mount_shared_panels("compact_tabs")
            self._apply_window_geometry()

    def _build_appearance_menu(self) -> QMenu:
        """Constrói menu rápido direto na janela para troca de interface e tema."""
        menu = QMenu(self)

        header_layout = QAction(t("ui.layout_header"), menu)
        header_layout.setEnabled(False)
        menu.addAction(header_layout)

        layout_group = QActionGroup(menu)
        layout_group.setExclusive(True)
        for mode, key in (
            (UILayoutMode.HERO_RING, "ui.layout.hero_ring"),
            (UILayoutMode.CARDS, "ui.layout.cards"),
            (UILayoutMode.COMPACT_BAR, "ui.layout.compact_bar"),
            (UILayoutMode.CLASSIC, "ui.layout.classic"),
        ):
            act = QAction(t(key), menu)
            act.setCheckable(True)
            act.setChecked(self._store.settings.ui_layout == mode)
            act.triggered.connect(lambda _c=False, m=mode: self._store.set_ui_layout(m))
            layout_group.addAction(act)
            menu.addAction(act)

        menu.addSeparator()

        header_theme = QAction(t("ui.theme_header"), menu)
        header_theme.setEnabled(False)
        menu.addAction(header_theme)

        theme_group = QActionGroup(menu)
        theme_group.setExclusive(True)
        for th, key in (
            (UITheme.DARK, "ui.theme.dark"),
            (UITheme.LIGHT, "ui.theme.light"),
        ):
            act = QAction(t(key), menu)
            act.setCheckable(True)
            act.setChecked(self._store.settings.ui_theme == th)
            act.triggered.connect(lambda _c=False, t=th: self._store.set_ui_theme(t))
            theme_group.addAction(act)
            menu.addAction(act)

        return menu

    def open_appearance_menu(self, anchor: Optional[QWidget] = None) -> None:
        menu = self._build_appearance_menu()
        if anchor is not None:
            pos = anchor.mapToGlobal(QPoint(0, anchor.height() + 4))
        else:
            pos = self.mapToGlobal(self.rect().center())
        menu.exec(pos)

    def _resize_if_not_maximized(self, width: int, height: int) -> None:
        if not self.isMaximized():
            self.resize(width, height)

    def _apply_window_geometry(self) -> None:
        extra_h = 0
        if not self._diagnostics_banner.isHidden():
            extra_h += 68
        if not self._mock_banner.isHidden():
            extra_h += 42

        if self._active_subview_mode is not None:
            self.setMinimumSize(560, 480)
            self._resize_if_not_maximized(680, 640)
            return

        layout = self._current_layout
        if layout == UILayoutMode.CARDS:
            self.setMinimumSize(390, 440)
            self._resize_if_not_maximized(430, 540 + extra_h)
        elif layout == UILayoutMode.HERO_RING:
            self.setMinimumSize(370, 440)
            self._resize_if_not_maximized(410, 505 + extra_h)
        elif layout == UILayoutMode.COMPACT_BAR:
            if self._compact_tabs_view.is_drawer_expanded:
                self.setMinimumSize(600, 500)
                self._resize_if_not_maximized(740, 620 + extra_h)
            else:
                base_h = 168 + extra_h
                self.setMinimumSize(490, max(145, base_h - 14))
                self._resize_if_not_maximized(545, base_h)
        else:
            if self._is_compact:
                self.setMinimumSize(520, 230)
                self._resize_if_not_maximized(620, 295 + extra_h)
            else:
                self.setMinimumSize(860, 620)
                self._resize_if_not_maximized(1080, 780)

    def set_compact_mode(self, compact: bool, persist: bool = True) -> None:
        """Alterna o modo compacto/expandido do layout clássico e gaveta C quando ativa."""
        self._is_compact = compact
        if compact:
            self._sidebar.setVisible(False)
            self._splitter.setVisible(False)
            self._expanded_bar.setVisible(False)
            self._compact_bar.setVisible(True)
            self._classic_right_clamped.set_max_width(720)
        else:
            self._compact_bar.setVisible(False)
            self._expanded_bar.setVisible(True)
            self._sidebar.setVisible(True)
            self._splitter.setVisible(True)
            self._classic_right_clamped.set_max_width(1440)

        if self._current_layout == UILayoutMode.COMPACT_BAR:
            self._compact_tabs_view.set_drawer_expanded(not compact, notify=False)
            self._apply_window_geometry()
        elif self._current_layout == UILayoutMode.CLASSIC and self._active_subview_mode is None:
            self._apply_window_geometry()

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
        if self._current_layout == UILayoutMode.CLASSIC:
            if self._is_compact:
                self.set_compact_mode(False)
            sizes = self._splitter.sizes()
            if len(sizes) == 2 and sizes[1] < 160:
                total = max(400, sum(sizes))
                self._splitter.setSizes([int(total * 0.55), int(total * 0.45)])
        elif self._current_layout == UILayoutMode.COMPACT_BAR:
            self._compact_tabs_view.set_drawer_expanded(True, 1)
        else:
            self._open_subview("logs")
        self.show_and_focus()

    def _preview_language_change(self, lang_code: str) -> None:
        set_language(lang_code)
        self._current_language = lang_code
        self.retranslate_ui()

    def _toggle_security_monitor_live(self, enabled: bool, interval_hours: int) -> None:
        self._store.settings.security_monitor_enabled = enabled
        self._store.settings.security_check_interval_hours = interval_hours
        self._store.settings_repo.save(self._store.settings)
        if enabled:
            self._loop_runner.loop.call_soon_threadsafe(
                self._store.start_security_scheduler
            )
        else:
            self._loop_runner.loop.call_soon_threadsafe(
                self._store.stop_security_scheduler
            )
        self._refresh_security_indicators()

    def _trigger_security_check(self) -> None:
        self._loop_runner.submit(self._store.check_security_now())

    def _trigger_update_component(
        self,
        component: str,
        download_url: str,
        target_version: str,
    ) -> None:
        future = self._loop_runner.submit(
            self._store.update_managed_component(component, download_url, target_version)
        )

        def on_done(fut: object) -> None:
            try:
                fut.result()  # type: ignore[attr-defined]
                self._security_action_result_signal.emit(
                    True, t("settings.security.action_success")
                )
            except Exception as exc:
                self._security_action_result_signal.emit(
                    False, t("settings.security.action_failed", error=exc)
                )

        future.add_done_callback(on_done)

    def _trigger_rollback_component(self, component: str) -> None:
        future = self._loop_runner.submit(self._store.rollback_managed_component(component))

        def on_done(fut: object) -> None:
            try:
                fut.result()  # type: ignore[attr-defined]
                self._security_action_result_signal.emit(
                    True, t("settings.security.action_success")
                )
            except Exception as exc:
                self._security_action_result_signal.emit(
                    False, t("settings.security.action_failed", error=exc)
                )

        future.add_done_callback(on_done)

    def _trigger_delete_old_backup(self, component: str) -> None:
        future = self._loop_runner.submit(self._store.delete_old_component_backup(component))

        def on_done(fut: object) -> None:
            try:
                fut.result()  # type: ignore[attr-defined]
                self._security_action_result_signal.emit(
                    True, t("settings.security.action_success")
                )
            except Exception as exc:
                self._security_action_result_signal.emit(
                    False, t("settings.security.action_failed", error=exc)
                )

        future.add_done_callback(on_done)

    def _on_security_action_result_ready(self, ok: bool, message: str) -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.show_security_action_feedback(ok, message)

    def _install_snx_rs_guided(self) -> None:
        releases_url = TrustedReferenceSources.github_repo_releases_url(
            TrustedReferenceSources.SNX_RS_OWNER,
            TrustedReferenceSources.SNX_RS_REPO,
        )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(t("diag.install_confirm_title"))
        box.setText(t("diag.install_confirm_body", url=releases_url))
        auto_btn = box.addButton(
            t("diag.install_auto_btn"), QMessageBox.ButtonRole.AcceptRole
        )
        site_btn = box.addButton(
            t("diag.install_open_site_btn"), QMessageBox.ButtonRole.ActionRole
        )
        box.addButton(t("common.cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()

        clicked = box.clickedButton()
        if clicked == site_btn:
            QDesktopServices.openUrl(
                QUrl(TrustedReferenceSources.validate_url(releases_url))
            )
            return
        if clicked != auto_btn:
            return

        self._diagnostics_banner.set_busy(True)
        future = self._loop_runner.submit(self._store.install_snx_rs())

        def on_done(fut: object) -> None:
            try:
                installed, detail = fut.result()  # type: ignore[attr-defined]
                self._snx_install_result_signal.emit(bool(installed), str(detail), "install")
            except Exception as exc:
                self._snx_install_result_signal.emit(False, str(exc), "install")

        future.add_done_callback(on_done)

    def _start_snx_rs_service(self) -> None:
        self._diagnostics_banner.set_busy(True)
        future = self._loop_runner.submit(self._store.start_snx_rs_service())

        def on_done(fut: object) -> None:
            try:
                fut.result()  # type: ignore[attr-defined]
                self._snx_install_result_signal.emit(True, "", "start")
            except Exception as exc:
                self._snx_install_result_signal.emit(False, str(exc), "start")

        future.add_done_callback(on_done)

    def _on_snx_install_result_ready(self, ok: bool, detail: str, kind: str) -> None:
        self._diagnostics_banner.set_busy(False)
        if kind == "install":
            if ok:
                QMessageBox.information(
                    self,
                    t("diag.install_confirm_title"),
                    t("diag.install_success", version=detail),
                )
            elif detail.startswith("https://"):
                QDesktopServices.openUrl(
                    QUrl(TrustedReferenceSources.validate_url(detail))
                )
                QMessageBox.information(
                    self,
                    t("diag.install_confirm_title"),
                    t("diag.install_fallback", url=detail),
                )
            else:
                QMessageBox.warning(
                    self,
                    t("diag.install_confirm_title"),
                    t("diag.install_failed", error=detail),
                )
        elif kind == "start" and not ok:
            QMessageBox.warning(
                self,
                t("diag.stopped_title"),
                t("diag.start_service_failed", error=detail),
            )

    def open_settings_dialog(self, initial_tab: int = 0) -> None:
        dialog = SettingsDialog(
            settings=self._store.settings,
            on_test_snxctl=self._test_snxctl_async,
            saved_smtp_password=self._store.get_smtp_password(),
            on_test_email=self._test_email_async,
            initial_tab=initial_tab,
            parent=self,
            on_language_changed=self._preview_language_change,
            security_report=self._store.security_report,
            on_check_security=self._trigger_security_check,
            on_toggle_security_monitor=self._toggle_security_monitor_live,
            on_ignore_security_alert=self._store.ignore_security_alert,
            on_restore_ignored_alerts=self._store.restore_ignored_security_alerts,
            on_update_component=self._trigger_update_component,
            on_rollback_component=self._trigger_rollback_component,
            on_delete_old_backup=self._trigger_delete_old_backup,
        )
        self._settings_dialog = dialog
        try:
            if dialog.exec():
                new_settings = dialog.result_settings()
                smtp_pwd = dialog.smtp_password()
                self._loop_runner.submit(
                    self._store.save_settings(new_settings, smtp_password=smtp_pwd)
                )
        finally:
            self._settings_dialog = None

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

    def reconnect_vpn(self) -> None:
        active_id = self._store.active_profile_id or self._store.selected_profile_id
        password_override = (
            self._editor.current_password()
            if active_id is not None and self._loaded_profile_id == active_id
            else None
        )
        self._loop_runner.submit(
            self._store.reconnect(password_override=password_override)
        )

    def reconnect_profile_by_id(self, profile_id: UUID) -> None:
        self._store.select_profile(profile_id)
        password_override = (
            self._editor.current_password()
            if self._loaded_profile_id == profile_id
            else None
        )
        self._loop_runner.submit(
            self._store.reconnect(profile_id, password_override=password_override)
        )

    # ==================== HANDLERS DE PERFIS, CONEXÃO & EDITOR ====================

    def _select_profile_by_id(self, profile_id: UUID) -> None:
        if self._store.selected_profile_id != profile_id:
            self._store.select_profile(profile_id)
        else:
            self._sync_editor_to_selected()

    def _handle_card_toggle(self, profile_id: UUID) -> None:
        active_id = self._store.active_profile_id
        if active_id == profile_id and (
            self._store.state.is_active_tunnel or self._store.state.is_busy
        ):
            self.disconnect_vpn()
            return
        self.connect_profile_by_id(profile_id)

    def _toggle_selected_connection(self) -> None:
        if self._store.state.is_active_tunnel or self._store.state.is_busy:
            self.disconnect_vpn()
            return
        selected_id = self._store.selected_profile_id
        if selected_id is not None:
            self.connect_profile_by_id(selected_id)

    def _create_new_profile(self) -> None:
        idx = len(self._store.profiles) + 1
        profile = self._store.create_profile(name=f"Perfil VPN {idx}", server_address="")
        if self._current_layout == UILayoutMode.CLASSIC:
            if self._is_compact:
                self.set_compact_mode(False)
        elif self._current_layout == UILayoutMode.COMPACT_BAR:
            self._compact_tabs_view.set_drawer_expanded(True, 0)
        else:
            self._open_subview("editor", profile.id)

    def _duplicate_selected_profile(self) -> None:
        pid = self._store.selected_profile_id
        if pid is not None:
            self._store.duplicate_profile(pid)

    def _delete_selected_profile(self) -> None:
        pid = self._store.selected_profile_id
        if pid is not None:
            self._confirm_delete_profile(pid)

    def _on_compact_profile_changed(self, _index: int) -> None:
        raw_id = self._compact_profile_combo.currentData()
        if not raw_id:
            return
        self._select_profile_by_id(UUID(str(raw_id)))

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
        self._select_profile_by_id(UUID(str(raw_id)))

    def _open_profile_context_menu(self, pos: QPoint) -> None:
        item = self._profile_list.itemAt(pos)
        if item is None:
            return
        pid = UUID(str(item.data(Qt.ItemDataRole.UserRole)))

        menu = QMenu(self)
        connect_act = QAction(t("action.connect"), menu)
        connect_act.triggered.connect(lambda: self.connect_profile_by_id(pid))
        menu.addAction(connect_act)

        if self._store.active_profile_id == pid and self._store.state.is_active_tunnel:
            reconnect_act = QAction(t("action.reconnect"), menu)
            reconnect_act.triggered.connect(lambda: self.reconnect_profile_by_id(pid))
            menu.addAction(reconnect_act)

        dup_act = QAction(t("common.duplicate"), menu)
        dup_act.triggered.connect(lambda: self._store.duplicate_profile(pid))
        menu.addAction(dup_act)

        menu.addSeparator()
        del_act = QAction(t("common.delete"), menu)
        del_act.triggered.connect(lambda: self._confirm_delete_profile(pid))
        menu.addAction(del_act)

        menu.exec(self._profile_list.viewport().mapToGlobal(pos))

    def _confirm_delete_profile(self, profile_id: UUID) -> None:
        profile = self._store.get_profile(profile_id)
        if profile is None:
            return
        reply = QMessageBox.question(
            self,
            t("classic.confirm_delete_title"),
            t("classic.confirm_delete_msg", name=profile.name),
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
        self._refresh_all_status_views()

        has_sel = selected_id is not None
        self._subview_dup_btn.setEnabled(has_sel)
        self._subview_del_btn.setEnabled(has_sel)

    def _refresh_all_status_views(self) -> None:
        profiles = self._store.profiles
        selected_id = self._store.selected_profile_id
        selected = self._store.get_profile(selected_id)
        active_id = self._store.active_profile_id
        state = self._store.state

        self._status_card.update_view(state, selected)
        self._cards_view.update_view(
            profiles=profiles,
            selected_id=selected_id,
            active_id=active_id,
            state=state,
            diagnostics=self._store.diagnostics,
            mock_mode=self._store.effective_mock_mode,
        )
        self._hero_view.update_view(
            profiles=profiles,
            selected_id=selected_id,
            selected_profile=selected,
            active_id=active_id,
            state=state,
        )
        self._compact_tabs_view.update_view(
            profiles=profiles,
            selected_id=selected_id,
            selected_profile=selected,
            active_id=active_id,
            state=state,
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
                self._compact_profile_combo.addItem(t("classic.no_profile_saved"), None)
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
        self._rebuild_sidebar_list(self._store.profiles, self._store.selected_profile_id)
        self._rebuild_compact_combo(self._store.profiles, self._store.selected_profile_id)
        self._refresh_all_status_views()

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

    def _on_settings_changed(self, settings: AppSettings) -> None:
        self._refresh_mock_banner()
        self._diagnostics_banner.update_diagnostics(
            self._store.diagnostics,
            self._store.effective_mock_mode,
        )
        self._update_banners_visibility()
        self.apply_ui_preferences(settings)
        self._refresh_all_status_views()

    def _on_diagnostics_changed(self, diagnostics: SystemDiagnostics) -> None:
        self._diagnostics_banner.update_diagnostics(
            diagnostics,
            self._store.effective_mock_mode,
        )
        self._update_banners_visibility()
        self._refresh_all_status_views()

    def _on_security_changed(self, report: SecurityCheckReport) -> None:
        self._refresh_security_indicators()
        if self._settings_dialog is not None:
            self._settings_dialog.refresh_security_report(
                report,
                self._store.settings.ignored_security_alerts,
            )

    def _refresh_security_indicators(self) -> None:
        enabled = self._store.settings.security_monitor_enabled
        alert_count = (
            len(
                self._store.security_report.visible_alerts(
                    self._store.settings.ignored_security_alerts
                )
            )
            if enabled
            else 0
        )
        self._cards_view.set_security_status(enabled, alert_count)
        self._hero_view.set_security_status(enabled, alert_count)
        self._compact_tabs_view.set_security_status(enabled, alert_count)
        self._compact_security_btn.set_security_status(enabled, alert_count)
        self._expanded_security_btn.set_security_status(enabled, alert_count)

    def _refresh_mock_banner(self) -> None:
        self._mock_banner.setVisible(self._store.effective_mock_mode)
        self._update_banners_visibility()

    def _update_banners_visibility(self) -> None:
        any_visible = (
            not self._diagnostics_banner.isHidden() or not self._mock_banner.isHidden()
        )
        self._banners_container.setVisible(any_visible)

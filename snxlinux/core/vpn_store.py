"""Store central da aplicação SNXLinux: perfis, máquina de estados, monitor e logs."""

from __future__ import annotations

import asyncio
import os
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional
from uuid import UUID, uuid4

from snxlinux.core.backend import MockVPNBackend, SnxRsBackend, VPNBackendProtocol
from snxlinux.core.config_generator import SnxConfigGenerator
from snxlinux.core.connection_monitor import ConnectionMonitor
from snxlinux.core.credential_store import CredentialStoreProtocol, KeyringCredentialStore
from snxlinux.core.email_notifier import EmailNotifier
from snxlinux.core.i18n import normalize_language, set_language as apply_active_language
from snxlinux.core.log_sanitizer import LogSanitizer
from snxlinux.core.models import (
    ActiveSessionInfo,
    AppSettings,
    ConnectionState,
    ConnectionStatus,
    GatewayInspectionResult,
    LogEntry,
    LogLevel,
    SystemDiagnostics,
    UILayoutMode,
    UITheme,
    VPNAppError,
    VPNProfile,
)
from snxlinux.core.network_inspector import NetworkInterfaceInspector, tcp_health_check
from snxlinux.core.profile_repository import ProfileRepository, SettingsRepository
from snxlinux.core.security_monitor import (
    SecurityBackupInfo,
    SecurityCheckReport,
    SecurityMonitorService,
    SecurityUpdateManager,
)

_UNSET = object()


def sync_autostart_entry(
    enabled: bool,
    autostart_dir: Optional[Path] = None,
    exec_cmd: Optional[str] = None,
) -> Path:
    """Cria ou remove `~/.config/autostart/snxlinux.desktop` conforme configuração."""
    target_dir = autostart_dir or (Path.home() / ".config" / "autostart")
    desktop_file = target_dir / "snxlinux.desktop"

    if not enabled:
        if desktop_file.exists():
            desktop_file.unlink()
        return desktop_file

    target_dir.mkdir(parents=True, exist_ok=True)
    command = exec_cmd or f"{sys.executable} -m snxlinux"
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=SNXLinux\n"
        "Comment=Gerenciador de VPN Check Point (snx-rs)\n"
        f"Exec={command}\n"
        "Icon=snxlinux\n"
        "Terminal=false\n"
        "Categories=Network;Security;\n"
        "X-GNOME-Autostart-enabled=true\n"
    )
    desktop_file.write_text(content, encoding="utf-8")
    return desktop_file


class VPNStore:
    """Orquestrador central de estado, perfis, credenciais e reconexão."""

    MAX_LOGS = 2000

    def __init__(
        self,
        profile_repo: Optional[ProfileRepository] = None,
        settings_repo: Optional[SettingsRepository] = None,
        credential_store: Optional[CredentialStoreProtocol] = None,
        log_sanitizer: Optional[LogSanitizer] = None,
        backend: Optional[VPNBackendProtocol] = None,
        network_inspector: Optional[NetworkInterfaceInspector] = None,
        tcp_checker: Callable[[str, int, float], Awaitable[Optional[float]]] = tcp_health_check,
        config_generator: Optional[SnxConfigGenerator] = None,
        autostart_dir: Optional[Path] = None,
        email_notifier: Optional[EmailNotifier] = None,
        security_monitor: Optional[SecurityMonitorService] = None,
        security_update_manager: Optional[SecurityUpdateManager] = None,
    ) -> None:
        self.profile_repo = profile_repo or ProfileRepository()
        self.settings_repo = settings_repo or SettingsRepository()
        self.credential_store: CredentialStoreProtocol = (
            credential_store or KeyringCredentialStore()
        )
        self.log_sanitizer = log_sanitizer or LogSanitizer()
        self.network_inspector = network_inspector or NetworkInterfaceInspector()
        self.config_generator = config_generator or SnxConfigGenerator()
        self.email_notifier = email_notifier or EmailNotifier()
        self._autostart_dir = autostart_dir

        self.settings: AppSettings = self.settings_repo.load()
        apply_active_language(self.settings.language)
        self._env_mock_forced = os.environ.get("SNXLINUX_MOCK") == "1"

        self.security_update_manager = security_update_manager or (
            security_monitor.update_manager
            if security_monitor is not None
            else SecurityUpdateManager()
        )
        self.security_monitor = security_monitor or SecurityMonitorService(
            update_manager=self.security_update_manager
        )
        self.security_report: SecurityCheckReport = SecurityCheckReport()
        self._security_task: Optional[asyncio.Task[None]] = None
        self._security_wakeup_event = asyncio.Event()

        self._real_backend = SnxRsBackend(
            log_sanitizer=self.log_sanitizer,
            config_generator=self.config_generator,
            network_inspector=self.network_inspector,
            custom_snxctl_path=self.settings.custom_snxctl_path,
        )
        self._mock_backend = MockVPNBackend(log_sanitizer=self.log_sanitizer)
        self._custom_backend = backend

        self.profiles: list[VPNProfile] = self.profile_repo.load_all()
        self.selected_profile_id: Optional[UUID] = (
            self.profiles[0].id if self.profiles else None
        )
        self.state: ConnectionState = ConnectionState.disconnected()
        self.diagnostics: SystemDiagnostics = SystemDiagnostics(
            snxctl_found=False,
            daemon_running=False,
        )
        self.logs: list[LogEntry] = []

        self._active_profile_id: Optional[UUID] = None
        self._active_password_override: Optional[str] = None
        self._mfa_future: Optional[asyncio.Future[Optional[str]]] = None
        self._manual_disconnect = False
        self._manual_reconnecting: bool = False
        self._manual_reconnect_delay: float = 0.5
        self._reconnecting_task: Optional[asyncio.Task[None]] = None
        self._reconnect_wakeup_event = asyncio.Event()
        self._reconnect_retry_delay: float = 1.5
        self._persistent_reconnect_interval_override: Optional[float] = None
        self._last_notified_session_ip: Optional[tuple[UUID, str]] = None
        self._email_tasks: set[asyncio.Task[None]] = set()
        self._listeners: list[Callable[[str, Any], None]] = []

        self.monitor = ConnectionMonitor(
            backend=self.backend,
            network_inspector=self.network_inspector,
            interval_seconds=self.settings.monitor_interval_seconds,
            tcp_checker=tcp_checker,
            on_healthy=self._handle_monitor_healthy,
            on_degraded=self._handle_monitor_degraded,
            on_dropped=self._handle_monitor_dropped,
        )

    @property
    def effective_mock_mode(self) -> bool:
        return self._env_mock_forced or self.settings.mock_mode

    @property
    def backend(self) -> VPNBackendProtocol:
        if self._custom_backend is not None:
            return self._custom_backend
        return self._mock_backend if self.effective_mock_mode else self._real_backend

    @property
    def active_profile_id(self) -> Optional[UUID]:
        """ID do perfil atualmente conectado ou em transição, se houver."""
        if self.state.session is not None and self.state.is_active_tunnel:
            return self.state.session.profile_id
        if self.state.is_busy:
            return self._active_profile_id
        return None

    def add_listener(self, callback: Callable[[str, Any], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[str, Any], None]) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _emit(self, event: str, payload: Any = None) -> None:
        for listener in list(self._listeners):
            listener(event, payload)

    def _set_state(self, new_state: ConnectionState) -> None:
        self.state = new_state
        self._emit("state_changed", new_state)

    def append_log(self, level: LogLevel, source: str, message: str) -> LogEntry:
        """Sanitiza e registra uma entrada de log no buffer da aplicação."""
        sanitized = self.log_sanitizer.sanitize(message)
        entry = LogEntry(
            timestamp=datetime.now(timezone.utc),
            level=level,
            source=source,
            message=sanitized,
        )
        self.logs.append(entry)
        if len(self.logs) > self.MAX_LOGS:
            del self.logs[: len(self.logs) - self.MAX_LOGS]
        self._emit("log_added", entry)
        return entry

    def clear_logs(self) -> None:
        self.logs.clear()
        self._emit("logs_cleared", None)

    def get_profile(self, profile_id: Optional[UUID]) -> Optional[VPNProfile]:
        if profile_id is None:
            return None
        for profile in self.profiles:
            if profile.id == profile_id:
                return profile
        return None

    def select_profile(self, profile_id: Optional[UUID]) -> None:
        self.selected_profile_id = profile_id
        self._emit("profiles_changed", list(self.profiles))

    def get_saved_password(self, profile_id: UUID) -> Optional[str]:
        password = self.credential_store.get_password(profile_id)
        if password:
            self.log_sanitizer.register_secret(password)
        return password

    def create_profile(
        self,
        name: str = "Novo Perfil",
        server_address: str = "",
    ) -> VPNProfile:
        profile = VPNProfile(name=name, server_address=server_address)
        self.profiles.append(profile)
        self.profile_repo.save_all(self.profiles)
        self.selected_profile_id = profile.id
        self.append_log(LogLevel.INFO, "Perfis", f"Perfil criado: {profile.name}")
        self._emit("profiles_changed", list(self.profiles))
        return profile

    def update_profile(
        self,
        profile: VPNProfile,
        password: Any = _UNSET,
    ) -> VPNProfile:
        updated = deepcopy(profile)
        found = False
        for idx, existing in enumerate(self.profiles):
            if existing.id == updated.id:
                self.profiles[idx] = updated
                found = True
                break
        if not found:
            self.profiles.append(updated)

        self.profile_repo.save_all(self.profiles)

        if not updated.save_credentials_in_keyring:
            self.credential_store.delete_password(updated.id)
        elif password is not _UNSET:
            if password:
                self.log_sanitizer.register_secret(str(password))
                try:
                    self.credential_store.set_password(updated.id, str(password))
                except RuntimeError as exc:
                    self.append_log(LogLevel.WARNING, "Keyring", str(exc))
            else:
                self.credential_store.delete_password(updated.id)

        if (
            self._active_profile_id == updated.id
            and self.state.session is not None
        ):
            self.monitor.update_context(updated, self.state.session)

        self._emit("profiles_changed", list(self.profiles))
        return updated

    def duplicate_profile(self, profile_id: UUID) -> VPNProfile:
        original = self.get_profile(profile_id)
        if original is None:
            raise KeyError(f"Perfil {profile_id} não encontrado")

        clone = deepcopy(original)
        clone.id = uuid4()
        clone.name = f"{original.name} (Cópia)"
        clone.created_at = datetime.now(timezone.utc)
        clone.last_connected_at = None

        self.profiles.append(clone)
        self.profile_repo.save_all(self.profiles)

        if original.save_credentials_in_keyring:
            secret = self.credential_store.get_password(original.id)
            if secret:
                self.credential_store.set_password(clone.id, secret)

        self.selected_profile_id = clone.id
        self.append_log(LogLevel.INFO, "Perfis", f"Perfil duplicado: {clone.name}")
        self._emit("profiles_changed", list(self.profiles))
        return clone

    async def delete_profile(self, profile_id: UUID) -> None:
        if self._active_profile_id == profile_id and (
            self.state.is_active_tunnel or self.state.is_busy
        ):
            await self.disconnect()

        target = self.get_profile(profile_id)
        self.profiles = [p for p in self.profiles if p.id != profile_id]
        self.profile_repo.save_all(self.profiles)

        self.credential_store.delete_password(profile_id)
        self.config_generator.delete_for(profile_id)

        if self.selected_profile_id == profile_id:
            self.selected_profile_id = self.profiles[0].id if self.profiles else None

        if target:
            self.append_log(LogLevel.INFO, "Perfis", f"Perfil excluído: {target.name}")
        self._emit("profiles_changed", list(self.profiles))

    def get_smtp_password(self) -> Optional[str]:
        password = self.credential_store.get_smtp_password()
        if password:
            self.log_sanitizer.register_secret(password)
        return password

    async def save_settings(
        self,
        new_settings: AppSettings,
        smtp_password: Any = _UNSET,
    ) -> SystemDiagnostics:
        self.settings = deepcopy(new_settings)
        apply_active_language(self.settings.language)
        self.settings_repo.save(self.settings)

        if smtp_password is not _UNSET:
            if smtp_password:
                self.log_sanitizer.register_secret(str(smtp_password))
                try:
                    self.credential_store.set_smtp_password(str(smtp_password))
                except RuntimeError as exc:
                    self.append_log(LogLevel.WARNING, "Keyring", str(exc))
            else:
                self.credential_store.delete_smtp_password()

        self._real_backend.set_custom_snxctl_path(self.settings.custom_snxctl_path)
        self.monitor.set_backend(self.backend)
        self.monitor.set_interval(self.settings.monitor_interval_seconds)

        try:
            sync_autostart_entry(self.settings.autostart, autostart_dir=self._autostart_dir)
        except OSError as exc:
            self.append_log(
                LogLevel.WARNING,
                "Sistema",
                f"Não foi possível atualizar autostart: {exc}",
            )

        if self.settings.security_monitor_enabled:
            self.start_security_scheduler()
        else:
            self.stop_security_scheduler()

        self._emit("settings_changed", self.settings)
        return await self.run_diagnostics()

    async def send_test_email(
        self,
        settings: AppSettings,
        smtp_password: Optional[str],
    ) -> None:
        if smtp_password:
            self.log_sanitizer.register_secret(smtp_password)
        await self.email_notifier.send_test_email(settings, smtp_password)

    def set_compact_mode(self, enabled: bool) -> None:
        """Atualiza e persiste a preferência de modo compacto."""
        if self.settings.compact_mode == enabled:
            return
        self.settings.compact_mode = enabled
        self.settings_repo.save(self.settings)
        self._emit("settings_changed", self.settings)

    def set_ui_layout(self, layout: UILayoutMode) -> None:
        """Atualiza e persiste o estilo de interface selecionado."""
        target = layout if isinstance(layout, UILayoutMode) else UILayoutMode(str(layout))
        if self.settings.ui_layout == target:
            return
        self.settings.ui_layout = target
        self.settings_repo.save(self.settings)
        self._emit("settings_changed", self.settings)

    def set_ui_theme(self, theme: UITheme) -> None:
        """Atualiza e persiste o tema visual selecionado."""
        target = theme if isinstance(theme, UITheme) else UITheme(str(theme))
        if self.settings.ui_theme == target:
            return
        self.settings.ui_theme = target
        self.settings_repo.save(self.settings)
        self._emit("settings_changed", self.settings)

    def set_language(self, language: str) -> None:
        """Atualiza e persiste o idioma ativo com efeito imediato na interface."""
        normalized = normalize_language(language) or "en"
        apply_active_language(normalized)
        if self.settings.language != normalized:
            self.settings.language = normalized
            self.settings_repo.save(self.settings)
        self._emit("settings_changed", self.settings)

    def start_security_scheduler(self) -> None:
        """Inicia agendamento em 2º plano apenas quando habilitado pelo usuário (opt-in)."""
        if not self.settings.security_monitor_enabled:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._security_task is not None and not self._security_task.done():
            self._security_wakeup_event.set()
            return
        self._security_task = asyncio.create_task(
            self._security_scheduler_loop(),
            name="snxlinux-security-monitor",
        )

    def stop_security_scheduler(self) -> None:
        """Interrompe o agendamento de segurança sem afetar a VPN."""
        if self._security_task is not None and not self._security_task.done():
            self._security_task.cancel()
        self._security_task = None

    async def _security_scheduler_loop(self) -> None:
        try:
            while self.settings.security_monitor_enabled:
                try:
                    await self.check_security_now()
                except Exception:
                    pass
                interval_sec = float(
                    max(12, int(self.settings.security_check_interval_hours)) * 3600
                )
                self._security_wakeup_event.clear()
                try:
                    await asyncio.wait_for(
                        self._security_wakeup_event.wait(),
                        timeout=interval_sec,
                    )
                except asyncio.TimeoutError:
                    pass
        except asyncio.CancelledError:
            return

    async def check_security_now(self) -> SecurityCheckReport:
        """Executa verificação isolada de segurança/atualizações nas fontes oficiais."""
        try:
            report = await self.security_monitor.check_all(
                diagnostics=self.diagnostics,
                custom_snxctl_path=self.settings.custom_snxctl_path,
            )
        except Exception as exc:
            report = SecurityCheckReport(
                checked_at=datetime.now(timezone.utc),
                error_message=str(exc),
            )
        self.security_report = report
        self._emit("security_changed", report)
        return report

    def ignore_security_alert(self, alert_id: str) -> None:
        """Persiste um alerta como ignorado sem removê-lo do mecanismo de restauração."""
        clean_id = (alert_id or "").strip()
        if not clean_id:
            return
        if clean_id not in self.settings.ignored_security_alerts:
            self.settings.ignored_security_alerts.append(clean_id)
            self.settings_repo.save(self.settings)
        self._emit("settings_changed", self.settings)
        self._emit("security_changed", self.security_report)

    def restore_ignored_security_alerts(self) -> None:
        """Restaura todos os alertas previamente ignorados."""
        if self.settings.ignored_security_alerts:
            self.settings.ignored_security_alerts.clear()
            self.settings_repo.save(self.settings)
        self._emit("settings_changed", self.settings)
        self._emit("security_changed", self.security_report)

    def _refresh_backup_in_report(self, component: str) -> None:
        info = self.security_update_manager.get_backup_info(component)
        for comp in self.security_report.components:
            if comp.component == component:
                comp.backup_info = info
        self._emit("security_changed", self.security_report)

    async def update_managed_component(
        self,
        component: str,
        download_url: str,
        target_version: str,
    ) -> SecurityBackupInfo:
        """Atualiza um componente na whitelist (`snx-rs`) salvando backup da versão anterior."""
        installed_ver: Optional[str] = None
        for comp in self.security_report.components:
            if comp.component == component:
                installed_ver = comp.installed_version
                break
        if installed_ver is None:
            installed_ver = self.security_monitor.detect_installed_snx_rs_version(
                diagnostics=self.diagnostics,
                custom_snxctl_path=self.settings.custom_snxctl_path,
            )
        info = await asyncio.to_thread(
            self.security_update_manager.update_component,
            component,
            download_url,
            target_version,
            installed_ver,
        )
        self.append_log(
            LogLevel.INFO,
            "Segurança",
            f"Componente {component} atualizado para {target_version} (backup anterior: {info.version}).",
        )
        try:
            await self.run_diagnostics()
        except Exception:
            pass
        await self.check_security_now()
        return info

    async def rollback_managed_component(self, component: str) -> SecurityBackupInfo:
        """Reverte um componente da whitelist (`snx-rs`) para o backup salvo."""
        info = await asyncio.to_thread(
            self.security_update_manager.rollback_component,
            component,
        )
        self.append_log(
            LogLevel.INFO,
            "Segurança",
            f"Componente {component} revertido para a versão salva {info.version}.",
        )
        try:
            await self.run_diagnostics()
        except Exception:
            pass
        await self.check_security_now()
        return info

    async def delete_old_component_backup(self, component: str) -> bool:
        """Apaga definitivamente apenas o backup controlado de `component` (`snx-rs`)."""
        deleted = await asyncio.to_thread(
            self.security_update_manager.delete_old_backup,
            component,
        )
        self._refresh_backup_in_report(component)
        if deleted:
            self.append_log(
                LogLevel.INFO,
                "Segurança",
                f"Backup antigo de {component} removido do armazenamento local.",
            )
        return deleted

    async def run_diagnostics(self) -> SystemDiagnostics:
        self.diagnostics = await self.backend.diagnose()
        self._emit("diagnostics_changed", self.diagnostics)
        return self.diagnostics

    async def install_snx_rs(self) -> tuple[bool, str]:
        """Instala o pacote oficial do `snx-rs` (quando suportado) e reexecuta o diagnóstico."""
        installed, detail = await self.security_monitor.install_latest_snx_rs()
        if installed:
            self.append_log(
                LogLevel.INFO,
                "Sistema",
                f"Motor snx-rs ({detail}) instalado e serviço ativado.",
            )
            await self.run_diagnostics()
        return installed, detail

    async def start_snx_rs_service(self) -> None:
        """Habilita e inicia o daemon systemd `snx-rs` e reexecuta o diagnóstico."""
        await self.security_monitor.start_snx_rs_service()
        self.append_log(
            LogLevel.INFO,
            "Sistema",
            "Serviço systemd snx-rs iniciado.",
        )
        await self.run_diagnostics()

    async def inspect_gateway(self, profile_id: UUID) -> GatewayInspectionResult:
        profile = self.get_profile(profile_id)
        if profile is None:
            raise KeyError(f"Perfil {profile_id} não encontrado")

        self.append_log(
            LogLevel.INFO,
            "Gateway",
            f"Detectando configuração do servidor {profile.server_address}...",
        )
        result = await self.backend.inspect_gateway(
            profile,
            lambda level, msg: self.append_log(level, "Gateway", msg),
        )

        if result.success and result.suggested_login_type and not (profile.login_type or "").strip():
            profile.login_type = result.suggested_login_type
            self.update_profile(profile)
            self.append_log(
                LogLevel.INFO,
                "Gateway",
                f"Login Type preenchido automaticamente: {result.suggested_login_type}",
            )
        elif not result.success and result.error:
            self.append_log(LogLevel.ERROR, "Gateway", result.error.message)

        return result

    async def connect(
        self,
        profile_id: UUID,
        password_override: Optional[str] = None,
    ) -> None:
        if self.state.is_active_tunnel or self.state.is_busy:
            await self.disconnect()

        profile = self.get_profile(profile_id)
        if profile is None:
            err = VPNAppError(
                code="profile_not_found",
                title="Perfil não encontrado",
                message="O perfil selecionado não existe mais.",
            )
            self._set_state(ConnectionState.failed(err))
            return

        if not profile.server_address.strip():
            err = VPNAppError(
                code="invalid_server",
                title="Servidor não informado",
                message="Informe o endereço do servidor VPN antes de conectar.",
            )
            self._set_state(ConnectionState.failed(err))
            return

        self._manual_disconnect = False
        self._last_notified_session_ip = None
        self._active_profile_id = profile.id
        self.selected_profile_id = profile.id

        password = password_override
        if password is None and profile.save_credentials_in_keyring:
            password = self.get_saved_password(profile.id)
        self._active_password_override = password
        if password:
            self.log_sanitizer.register_secret(password)

        self._set_state(ConnectionState.connecting(f"Conectando a {profile.server_address}..."))
        self.append_log(
            LogLevel.INFO,
            "VPN",
            f"Conectando perfil '{profile.name}' ({profile.server_address})...",
        )

        try:
            session = await self._execute_backend_connect(profile, password)
        except VPNAppError as err:
            self.append_log(LogLevel.ERROR, "VPN", f"{err.title}: {err.message}")
            self._set_state(ConnectionState.failed(err))
            self._notify("SNXLinux — Erro de Conexão", err.message)
            return
        except Exception as exc:
            err = VPNAppError(
                code="unexpected_error",
                title="Erro inesperado ao conectar",
                message=str(exc),
            )
            self.append_log(LogLevel.ERROR, "VPN", str(exc))
            self._set_state(ConnectionState.failed(err))
            return

        profile.last_connected_at = datetime.now(timezone.utc)
        try:
            self.update_profile(profile)
        except Exception as exc:
            self.append_log(
                LogLevel.WARNING,
                "Perfis",
                f"Não foi possível atualizar data da última conexão: {exc}",
            )
        self._set_state(ConnectionState.connected(session))
        self.monitor.start(profile, session)
        self._maybe_notify_ip_email(session)
        self._notify(
            "SNXLinux — VPN Conectada",
            f"{profile.name} conectado (IP: {session.assigned_ip or 'obtendo...'})",
        )

    async def _execute_backend_connect(
        self,
        profile: VPNProfile,
        password: Optional[str],
    ) -> ActiveSessionInfo:
        loop = asyncio.get_running_loop()

        def on_log(level: LogLevel, msg: str) -> None:
            self.append_log(level, "snxctl", msg)

        def on_status(status_msg: str) -> None:
            if self.state.status in (
                ConnectionStatus.CONNECTING,
                ConnectionStatus.RECONNECTING,
            ):
                if self.state.status == ConnectionStatus.CONNECTING:
                    self._set_state(ConnectionState.connecting(status_msg))

        async def on_mfa_required(prompt: str) -> Optional[str]:
            sanitized_prompt = self.log_sanitizer.sanitize(prompt)
            self._mfa_future = loop.create_future()
            self._set_state(ConnectionState.awaiting_mfa(sanitized_prompt))
            try:
                return await self._mfa_future
            finally:
                self._mfa_future = None

        return await self.backend.connect(
            profile=profile,
            password=password,
            on_log=on_log,
            on_status=on_status,
            on_mfa_required=on_mfa_required,
        )

    def submit_mfa(self, code: str) -> None:
        """Recebe código MFA/OTP do usuário, registra no LogSanitizer e envia ao backend."""
        clean = code.strip()
        if clean:
            self.log_sanitizer.register_secret(clean)
        if self._mfa_future is not None and not self._mfa_future.done():
            self._mfa_future.set_result(clean)

    def cancel_mfa(self) -> None:
        """Cancela a entrada de código MFA pendente."""
        if self._mfa_future is not None and not self._mfa_future.done():
            self._mfa_future.set_result(None)

    async def disconnect(self) -> None:
        """Desconecta a sessão atual e interrompe monitor/reconexão."""
        self._manual_disconnect = True
        self.monitor.stop()

        if self._reconnecting_task is not None and not self._reconnecting_task.done():
            self._reconnecting_task.cancel()
            try:
                await self._reconnecting_task
            except asyncio.CancelledError:
                pass
            self._reconnecting_task = None

        if self._mfa_future is not None and not self._mfa_future.done():
            self._mfa_future.set_result(None)

        self.backend.cancel_pending()

        was_active = self.state.is_active_tunnel or self.state.is_busy
        if was_active:
            self._set_state(ConnectionState.disconnecting())
            try:
                await self.backend.disconnect(
                    lambda level, msg: self.append_log(level, "snxctl", msg)
                )
            except VPNAppError as err:
                self.append_log(LogLevel.WARNING, "VPN", err.message)

        self._active_profile_id = None
        self._active_password_override = None
        self._last_notified_session_ip = None
        self._set_state(ConnectionState.disconnected())
        if was_active:
            self._notify("SNXLinux — VPN Desconectada", "O túnel VPN foi encerrado.")

    async def reconnect(
        self,
        profile: Optional[VPNProfile | UUID] = None,
        password_override: Optional[str] = None,
    ) -> None:
        """Desconecta uma sessão ativa e inicia uma nova conexão limpa ao perfil alvo."""
        if self.state.is_busy or self._manual_reconnecting:
            return

        if isinstance(profile, VPNProfile):
            target_profile = self.get_profile(profile.id) or profile
        elif isinstance(profile, UUID):
            target_profile = self.get_profile(profile)
        else:
            candidate_id = (
                self.state.session.profile_id
                if self.state.session is not None
                else None
            ) or self._active_profile_id or self.selected_profile_id
            target_profile = self.get_profile(candidate_id)

        if target_profile is None:
            return

        effective_password = password_override
        if effective_password is None and self._active_profile_id == target_profile.id:
            effective_password = self._active_password_override

        self._manual_reconnecting = True
        try:
            self.append_log(
                LogLevel.INFO,
                "VPN",
                f"Reconectando manualmente a {target_profile.name}...",
            )
            if self.state.is_active_tunnel:
                await self.disconnect()
                if self.state.status != ConnectionStatus.DISCONNECTED:
                    self.append_log(
                        LogLevel.WARNING,
                        "VPN",
                        "Não foi possível confirmar a desconexão antes de reconectar.",
                    )
                    return
                if self._manual_reconnect_delay > 0:
                    await asyncio.sleep(self._manual_reconnect_delay)

            self._reconnect_wakeup_event.clear()
            await self.connect(target_profile.id, password_override=effective_password)
        finally:
            self._manual_reconnecting = False

    async def _handle_monitor_healthy(self, session: ActiveSessionInfo) -> None:
        if self._manual_disconnect:
            return
        if self.state.status in (ConnectionStatus.CONNECTED, ConnectionStatus.DEGRADED):
            was_degraded = self.state.status == ConnectionStatus.DEGRADED
            self._set_state(ConnectionState.connected(session))
            self._maybe_notify_ip_email(session)
            if was_degraded:
                self.append_log(
                    LogLevel.INFO,
                    "Monitor",
                    f"Conectividade interna restabelecida ({session.latency_ms} ms).",
                )

    async def _handle_monitor_degraded(
        self,
        session: ActiveSessionInfo,
        reason: str,
    ) -> None:
        if self._manual_disconnect:
            return
        if self.state.status != ConnectionStatus.DEGRADED:
            self.append_log(LogLevel.WARNING, "Monitor", reason)
            self._notify("SNXLinux — Túnel Degradado", reason)
        self._set_state(ConnectionState.degraded(session, reason))

    async def _handle_monitor_dropped(self, reason: str) -> None:
        if self._manual_disconnect:
            return
        self.monitor.stop()
        self._last_notified_session_ip = None
        self.append_log(LogLevel.WARNING, "Monitor", f"Queda detectada: {reason}")

        profile = self.get_profile(self._active_profile_id)
        if profile is None or not profile.auto_reconnect:
            self._active_profile_id = None
            self._set_state(ConnectionState.disconnected())
            self._notify("SNXLinux — Conexão Perdida", reason)
            return

        self._notify(
            "SNXLinux — Conexão Perdida",
            f"Tentando reconectar automaticamente ao perfil {profile.name}...",
        )
        self._reconnecting_task = asyncio.create_task(
            self._auto_reconnect_loop(profile),
            name="snxlinux-auto-reconnect",
        )

    async def _auto_reconnect_loop(self, profile: VPNProfile) -> None:
        password = self._active_password_override
        if password is None and profile.save_credentials_in_keyring:
            password = self.get_saved_password(profile.id)

        max_attempts = 3
        try:
            for attempt in range(1, max_attempts + 1):
                if self._manual_disconnect:
                    return
                self._set_state(ConnectionState.reconnecting(attempt, max_attempts))
                self.append_log(
                    LogLevel.INFO,
                    "Reconexão",
                    f"Tentativa de reconexão {attempt}/{max_attempts} para {profile.name}...",
                )
                try:
                    session = await self._execute_backend_connect(profile, password)
                    profile.last_connected_at = datetime.now(timezone.utc)
                    try:
                        self.update_profile(profile)
                    except Exception as exc:
                        self.append_log(
                            LogLevel.WARNING,
                            "Perfis",
                            f"Não foi possível atualizar data da última conexão: {exc}",
                        )
                    self._set_state(ConnectionState.connected(session))
                    self.monitor.start(profile, session)
                    self._maybe_notify_ip_email(session)
                    self._notify(
                        "SNXLinux — Reconectado",
                        f"Sessão {profile.name} restabelecida.",
                    )
                    return
                except VPNAppError as err:
                    self.append_log(
                        LogLevel.WARNING,
                        "Reconexão",
                        f"Tentativa {attempt}/{max_attempts} falhou: {err.message}",
                    )
                    if attempt < max_attempts:
                        await asyncio.sleep(self._reconnect_retry_delay)

            if profile.auto_reconnect_persistent and not self._manual_disconnect:
                interval_min = max(1, int(profile.auto_reconnect_interval_minutes))
                wait_seconds = (
                    self._persistent_reconnect_interval_override
                    if self._persistent_reconnect_interval_override is not None
                    else float(interval_min * 60)
                )
                self.append_log(
                    LogLevel.INFO,
                    "Reconexão",
                    f"3 tentativas iniciais falharam. Modo persistente ativo: "
                    f"tentando novamente a cada {interval_min} min.",
                )
                self._notify(
                    "SNXLinux — Reconexão Persistente",
                    f"Tentará reconectar {profile.name} a cada {interval_min} min.",
                )

                attempt = max_attempts
                while not self._manual_disconnect:
                    self._set_state(
                        ConnectionState.reconnecting(
                            attempt,
                            max_attempts=0,
                            status_message=(
                                f"Aguardando próxima reconexão ({interval_min} min)..."
                            ),
                        )
                    )
                    self._reconnect_wakeup_event.clear()
                    try:
                        await asyncio.wait_for(
                            self._reconnect_wakeup_event.wait(),
                            timeout=wait_seconds,
                        )
                    except asyncio.TimeoutError:
                        pass

                    if self._manual_disconnect:
                        return

                    attempt += 1
                    self._set_state(
                        ConnectionState.reconnecting(
                            attempt,
                            max_attempts=0,
                            status_message=f"Reconectando (tentativa {attempt})...",
                        )
                    )
                    self.append_log(
                        LogLevel.INFO,
                        "Reconexão",
                        f"Tentativa persistente #{attempt} para {profile.name}...",
                    )
                    try:
                        session = await self._execute_backend_connect(profile, password)
                        profile.last_connected_at = datetime.now(timezone.utc)
                        try:
                            self.update_profile(profile)
                        except Exception as exc:
                            self.append_log(
                                LogLevel.WARNING,
                                "Perfis",
                                f"Não foi possível atualizar data da última conexão: {exc}",
                            )
                        self._set_state(ConnectionState.connected(session))
                        self.monitor.start(profile, session)
                        self._maybe_notify_ip_email(session)
                        self._notify(
                            "SNXLinux — Reconectado",
                            f"Sessão {profile.name} restabelecida.",
                        )
                        return
                    except VPNAppError as err:
                        self.append_log(
                            LogLevel.WARNING,
                            "Reconexão",
                            f"Tentativa persistente #{attempt} falhou: {err.message}",
                        )
                return

            self._active_profile_id = None
            self._set_state(ConnectionState.disconnected())
            self._notify(
                "SNXLinux — Desconectado",
                f"Não foi possível reconectar após {max_attempts} tentativas.",
            )
        except asyncio.CancelledError:
            return

    def handle_system_wake(self) -> None:
        """Acionado ao retornar da suspensão; agenda checagem imediata do túnel."""
        self.append_log(LogLevel.INFO, "Sistema", "Sistema retomado da suspensão; verificando túnel.")
        if self.state.is_active_tunnel:
            self.monitor.trigger_immediate_check()
        elif self.state.status == ConnectionStatus.RECONNECTING:
            self._reconnect_wakeup_event.set()

    def handle_network_changed(self, nm_state: int) -> None:
        """Acionado pelo NetworkManager quando há troca de interface/rede."""
        self.append_log(LogLevel.DEBUG, "Rede", f"Alteração de rede detectada (NetworkManager={nm_state}).")
        if self.state.is_active_tunnel:
            self.monitor.trigger_immediate_check()
        elif self.state.status == ConnectionStatus.RECONNECTING:
            self._reconnect_wakeup_event.set()

    def _maybe_notify_ip_email(self, session: ActiveSessionInfo) -> None:
        if not self.settings.email_notify_on_ip:
            return
        if not session.assigned_ip:
            return
        key = (session.profile_id, session.assigned_ip)
        if self._last_notified_session_ip == key:
            return
        self._last_notified_session_ip = key
        task = asyncio.create_task(
            self._send_ip_email_safe(session),
            name="snxlinux-email-notify",
        )
        self._email_tasks.add(task)
        task.add_done_callback(self._email_tasks.discard)

    async def _send_ip_email_safe(self, session: ActiveSessionInfo) -> None:
        smtp_pwd = self.get_smtp_password()
        try:
            await self.email_notifier.send_ip_assigned_email(
                self.settings,
                smtp_pwd,
                session,
            )
            self.append_log(
                LogLevel.INFO,
                "E-mail",
                f"E-mail com IP {session.assigned_ip} enviado para {self.settings.email_recipient}.",
            )
        except Exception as exc:
            self.append_log(
                LogLevel.WARNING,
                "E-mail",
                f"Falha ao enviar e-mail com IP: {exc}",
            )

    def _notify(self, title: str, message: str) -> None:
        if self.settings.desktop_notifications:
            self._emit("notification_requested", (title, message))

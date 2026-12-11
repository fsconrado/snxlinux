"""Modelos de dados, enums e estados da aplicação SNXLinux."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import UUID, uuid4

from snxlinux.core.i18n import detect_system_language, normalize_language


class AuthMethod(str, Enum):
    """Método de autenticação do perfil VPN."""

    AUTO = "auto"
    PASSWORD = "password"
    CERTIFICATE = "certificate"
    PASSWORD_WITH_OTP = "password_with_otp"
    SAML = "saml"


class TransportMode(str, Enum):
    """Modo de transporte do túnel VPN."""

    AUTO = "auto"
    SSL = "ssl"
    IPSEC = "ipsec"


class IKEVersion(str, Enum):
    """Versão do protocolo IKE para túneis IPsec."""

    AUTO = "auto"
    V2 = "2"
    V1 = "1"


class IPsecTransportType(str, Enum):
    """Tipo de transporte IPsec para snx-rs."""

    AUTO = "auto"
    UDP = "udp"
    TCPT = "tcpt"
    KERNEL = "kernel"


class LogLevel(str, Enum):
    """Níveis de log exibidos no painel de diagnóstico."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class ConnectionStatus(str, Enum):
    """Estados da máquina de estados da conexão VPN."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    AWAITING_MFA = "awaiting_mfa"
    CONNECTED = "connected"
    DEGRADED = "degraded"
    RECONNECTING = "reconnecting"
    DISCONNECTING = "disconnecting"
    ERROR = "error"


class UILayoutMode(str, Enum):
    """Modos de interface disponíveis para a janela principal."""

    CARDS = "cards"
    HERO_RING = "hero_ring"
    COMPACT_BAR = "compact_bar"
    CLASSIC = "classic"


def _parse_ui_layout(value: Any) -> UILayoutMode:
    if isinstance(value, UILayoutMode):
        return value
    if str(value) == "openvpn_cards":
        return UILayoutMode.CARDS
    return _parse_enum(UILayoutMode, value, UILayoutMode.HERO_RING)


class UITheme(str, Enum):
    """Tema visual da interface do SNXLinux."""

    DARK = "dark"
    LIGHT = "light"


def _parse_enum(enum_cls: type[Enum], value: Any, default: Enum) -> Any:
    if isinstance(value, enum_cls):
        return value
    if value is None:
        return default
    try:
        return enum_cls(str(value))
    except ValueError:
        return default


def _parse_uuid(value: Any) -> UUID:
    if isinstance(value, UUID):
        return value
    if value:
        try:
            return UUID(str(value))
        except (ValueError, TypeError):
            pass
    return uuid4()


def _parse_datetime(value: Any, default: Optional[datetime] = None) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return default


def _opt_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _parse_int(value: Any, default: int, min_val: int = 1, max_val: int = 65535) -> int:
    try:
        parsed = int(value)
        if min_val <= parsed <= max_val:
            return parsed
    except (TypeError, ValueError):
        pass
    return default


@dataclass
class VPNProfile:
    """Perfil de configuração de VPN Check Point (sem senhas armazenadas)."""

    name: str
    server_address: str = ""
    id: UUID = field(default_factory=uuid4)
    port: int = 443
    username: str = ""
    login_type: Optional[str] = None
    auth_method: AuthMethod = AuthMethod.AUTO
    transport: TransportMode = TransportMode.AUTO
    ike_version: IKEVersion = IKEVersion.AUTO
    certificate_path: Optional[str] = None
    ca_cert_path: Optional[str] = None
    ignore_server_cert: bool = False
    custom_config_path: Optional[str] = None
    health_check_host: Optional[str] = None
    health_check_port: int = 443
    save_credentials_in_keyring: bool = True
    ike_persist: bool = False
    auto_reconnect: bool = True
    auto_reconnect_persistent: bool = False
    auto_reconnect_interval_minutes: int = 30
    additional_routes: list[str] = field(default_factory=list)
    mtu: Optional[int] = 1350
    ipsec_transport_type: IPsecTransportType = IPsecTransportType.AUTO
    set_routing_domains: bool = True
    default_route: bool = False
    disable_ipv6: bool = False
    extra_arguments: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_connected_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        self.auth_method = _parse_enum(AuthMethod, self.auth_method, AuthMethod.AUTO)
        self.transport = _parse_enum(TransportMode, self.transport, TransportMode.AUTO)
        self.ike_version = _parse_enum(IKEVersion, self.ike_version, IKEVersion.AUTO)
        self.ipsec_transport_type = _parse_enum(
            IPsecTransportType,
            self.ipsec_transport_type,
            IPsecTransportType.AUTO,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serializa o perfil para dicionário JSON seguro (nunca inclui senhas)."""
        auth_val = self.auth_method.value if isinstance(self.auth_method, Enum) else str(self.auth_method)
        transport_val = self.transport.value if isinstance(self.transport, Enum) else str(self.transport)
        ike_val = self.ike_version.value if isinstance(self.ike_version, Enum) else str(self.ike_version)
        ipsec_tp_val = (
            self.ipsec_transport_type.value
            if isinstance(self.ipsec_transport_type, Enum)
            else str(self.ipsec_transport_type)
        )
        return {
            "id": str(self.id),
            "name": self.name,
            "server_address": self.server_address,
            "port": self.port,
            "username": self.username,
            "login_type": self.login_type,
            "auth_method": auth_val,
            "transport": transport_val,
            "ike_version": ike_val,
            "certificate_path": self.certificate_path,
            "ca_cert_path": self.ca_cert_path,
            "ignore_server_cert": self.ignore_server_cert,
            "custom_config_path": self.custom_config_path,
            "health_check_host": self.health_check_host,
            "health_check_port": self.health_check_port,
            "save_credentials_in_keyring": self.save_credentials_in_keyring,
            "ike_persist": self.ike_persist,
            "auto_reconnect": self.auto_reconnect,
            "auto_reconnect_persistent": self.auto_reconnect_persistent,
            "auto_reconnect_interval_minutes": self.auto_reconnect_interval_minutes,
            "additional_routes": list(self.additional_routes),
            "mtu": self.mtu,
            "ipsec_transport_type": ipsec_tp_val,
            "set_routing_domains": self.set_routing_domains,
            "default_route": self.default_route,
            "disable_ipv6": self.disable_ipv6,
            "extra_arguments": list(self.extra_arguments),
            "created_at": self.created_at.isoformat(),
            "last_connected_at": (
                self.last_connected_at.isoformat() if self.last_connected_at else None
            ),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VPNProfile:
        """Desserializa perfil com retrocompatibilidade usando defaults seguros."""
        raw_extra = data.get("extra_arguments")
        extra_args = (
            [str(item) for item in raw_extra if str(item).strip()]
            if isinstance(raw_extra, list)
            else []
        )
        raw_routes = data.get("additional_routes")
        if isinstance(raw_routes, list):
            routes = [str(item).strip() for item in raw_routes if str(item).strip()]
        elif isinstance(raw_routes, str):
            routes = [
                part.strip()
                for part in raw_routes.replace(";", ",").split(",")
                if part.strip()
            ]
        else:
            routes = []

        if "mtu" not in data:
            mtu_val: Optional[int] = 1350
        elif data.get("mtu") is None or str(data.get("mtu")).strip() == "":
            mtu_val = None
        else:
            mtu_val = _parse_int(data.get("mtu"), default=1350, min_val=576, max_val=9000)

        created_at = _parse_datetime(
            data.get("created_at"),
            default=datetime.now(timezone.utc),
        )
        assert created_at is not None

        return cls(
            id=_parse_uuid(data.get("id")),
            name=str(data.get("name") or "Perfil VPN"),
            server_address=str(data.get("server_address") or ""),
            port=_parse_int(data.get("port"), default=443),
            username=str(data.get("username") or ""),
            login_type=_opt_str(data.get("login_type")),
            auth_method=_parse_enum(AuthMethod, data.get("auth_method"), AuthMethod.AUTO),
            transport=_parse_enum(TransportMode, data.get("transport"), TransportMode.AUTO),
            ike_version=_parse_enum(IKEVersion, data.get("ike_version"), IKEVersion.AUTO),
            certificate_path=_opt_str(data.get("certificate_path")),
            ca_cert_path=_opt_str(data.get("ca_cert_path")),
            ignore_server_cert=bool(data.get("ignore_server_cert", False)),
            custom_config_path=_opt_str(data.get("custom_config_path")),
            health_check_host=_opt_str(data.get("health_check_host")),
            health_check_port=_parse_int(data.get("health_check_port"), default=443),
            save_credentials_in_keyring=bool(data.get("save_credentials_in_keyring", True)),
            ike_persist=bool(data.get("ike_persist", False)),
            auto_reconnect=bool(data.get("auto_reconnect", True)),
            auto_reconnect_persistent=bool(data.get("auto_reconnect_persistent", False)),
            auto_reconnect_interval_minutes=_parse_int(
                data.get("auto_reconnect_interval_minutes"),
                default=30,
                min_val=1,
                max_val=1440,
            ),
            additional_routes=routes,
            mtu=mtu_val,
            ipsec_transport_type=_parse_enum(
                IPsecTransportType,
                data.get("ipsec_transport_type"),
                IPsecTransportType.AUTO,
            ),
            set_routing_domains=bool(data.get("set_routing_domains", True)),
            default_route=bool(data.get("default_route", False)),
            disable_ipv6=bool(data.get("disable_ipv6", False)),
            extra_arguments=extra_args,
            created_at=created_at,
            last_connected_at=_parse_datetime(data.get("last_connected_at"), default=None),
        )


@dataclass
class ActiveSessionInfo:
    """Telemetria de uma sessão VPN ativa."""

    profile_id: UUID
    profile_name: str
    gateway_address: str
    assigned_ip: Optional[str] = None
    interface_name: Optional[str] = None
    connected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_health_check_at: Optional[datetime] = None
    latency_ms: Optional[float] = None


@dataclass
class VPNAppError(Exception):
    """Erro estruturado da aplicação VPN com classificação e sugestão."""

    code: str
    title: str
    message: str
    suggestion: Optional[str] = None
    raw_details: Optional[str] = None

    def __post_init__(self) -> None:
        super().__init__(f"{self.title}: {self.message}")


@dataclass(frozen=True)
class ConnectionState:
    """Representação imutável do estado atual da máquina de estados VPN."""

    status: ConnectionStatus
    status_message: str = ""
    mfa_prompt: Optional[str] = None
    session: Optional[ActiveSessionInfo] = None
    degraded_reason: Optional[str] = None
    reconnect_attempt: int = 0
    max_reconnect_attempts: int = 3
    error: Optional[VPNAppError] = None

    @classmethod
    def disconnected(cls) -> ConnectionState:
        return cls(
            status=ConnectionStatus.DISCONNECTED,
            status_message="Desconectado",
        )

    @classmethod
    def connecting(cls, status_message: str = "Conectando ao gateway...") -> ConnectionState:
        return cls(
            status=ConnectionStatus.CONNECTING,
            status_message=status_message,
        )

    @classmethod
    def awaiting_mfa(cls, prompt: str) -> ConnectionState:
        return cls(
            status=ConnectionStatus.AWAITING_MFA,
            status_message="Aguardando código MFA/Token",
            mfa_prompt=prompt,
        )

    @classmethod
    def connected(cls, session: ActiveSessionInfo) -> ConnectionState:
        return cls(
            status=ConnectionStatus.CONNECTED,
            status_message="Conectado",
            session=session,
        )

    @classmethod
    def degraded(cls, session: ActiveSessionInfo, reason: str) -> ConnectionState:
        return cls(
            status=ConnectionStatus.DEGRADED,
            status_message=reason,
            session=session,
            degraded_reason=reason,
        )

    @classmethod
    def reconnecting(
        cls,
        attempt: int,
        max_attempts: int = 3,
        status_message: Optional[str] = None,
    ) -> ConnectionState:
        default_msg = (
            f"Reconectando ({attempt}/{max_attempts})..."
            if max_attempts > 0
            else f"Reconectando (tentativa {attempt})..."
        )
        return cls(
            status=ConnectionStatus.RECONNECTING,
            status_message=status_message or default_msg,
            reconnect_attempt=attempt,
            max_reconnect_attempts=max_attempts,
        )

    @classmethod
    def disconnecting(cls) -> ConnectionState:
        return cls(
            status=ConnectionStatus.DISCONNECTING,
            status_message="Desconectando...",
        )

    @classmethod
    def failed(cls, error: VPNAppError) -> ConnectionState:
        return cls(
            status=ConnectionStatus.ERROR,
            status_message=error.title,
            error=error,
        )

    @property
    def is_active_tunnel(self) -> bool:
        return self.status in (ConnectionStatus.CONNECTED, ConnectionStatus.DEGRADED)

    @property
    def is_busy(self) -> bool:
        return self.status in (
            ConnectionStatus.CONNECTING,
            ConnectionStatus.AWAITING_MFA,
            ConnectionStatus.RECONNECTING,
            ConnectionStatus.DISCONNECTING,
        )


def _parse_unique_str_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    items: list[str] = []
    for entry in raw:
        val = str(entry).strip()
        if val and val not in seen:
            seen.add(val)
            items.append(val)
    return items


@dataclass
class AppSettings:
    """Configurações globais do aplicativo SNXLinux (sem senhas)."""

    custom_snxctl_path: Optional[str] = None
    mock_mode: bool = False
    monitor_interval_seconds: int = 5
    disconnect_on_quit: bool = True
    desktop_notifications: bool = True
    autostart: bool = False
    compact_mode: bool = True
    ui_layout: UILayoutMode = UILayoutMode.HERO_RING
    ui_theme: UITheme = UITheme.DARK
    language: str = field(default_factory=detect_system_language)
    security_monitor_enabled: bool = False
    security_check_interval_hours: int = 24
    ignored_security_alerts: list[str] = field(default_factory=list)
    email_notify_on_ip: bool = False
    email_recipient: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_use_tls: bool = True
    smtp_username: str = ""

    def __post_init__(self) -> None:
        self.ui_layout = _parse_ui_layout(self.ui_layout)
        self.ui_theme = _parse_enum(UITheme, self.ui_theme, UITheme.DARK)
        self.language = normalize_language(self.language) or detect_system_language()
        if self.security_check_interval_hours not in (12, 24, 168):
            self.security_check_interval_hours = 24
        self.ignored_security_alerts = _parse_unique_str_list(self.ignored_security_alerts)

    def to_dict(self) -> dict[str, Any]:
        layout_val = (
            self.ui_layout.value
            if isinstance(self.ui_layout, Enum)
            else str(self.ui_layout)
        )
        theme_val = (
            self.ui_theme.value
            if isinstance(self.ui_theme, Enum)
            else str(self.ui_theme)
        )
        return {
            "custom_snxctl_path": self.custom_snxctl_path,
            "mock_mode": self.mock_mode,
            "monitor_interval_seconds": self.monitor_interval_seconds,
            "disconnect_on_quit": self.disconnect_on_quit,
            "desktop_notifications": self.desktop_notifications,
            "autostart": self.autostart,
            "compact_mode": self.compact_mode,
            "ui_layout": layout_val,
            "ui_theme": theme_val,
            "language": self.language,
            "security_monitor_enabled": self.security_monitor_enabled,
            "security_check_interval_hours": self.security_check_interval_hours,
            "ignored_security_alerts": list(self.ignored_security_alerts),
            "email_notify_on_ip": self.email_notify_on_ip,
            "email_recipient": self.email_recipient,
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "smtp_use_tls": self.smtp_use_tls,
            "smtp_username": self.smtp_username,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        interval = _parse_int(data.get("monitor_interval_seconds"), default=5, min_val=3, max_val=60)
        if interval not in (3, 5, 10):
            interval = 5
        sec_hours = _parse_int(
            data.get("security_check_interval_hours"),
            default=24,
            min_val=1,
            max_val=8760,
        )
        if sec_hours not in (12, 24, 168):
            sec_hours = 24
        lang = normalize_language(_opt_str(data.get("language"))) or detect_system_language()
        return cls(
            custom_snxctl_path=_opt_str(data.get("custom_snxctl_path")),
            mock_mode=bool(data.get("mock_mode", False)),
            monitor_interval_seconds=interval,
            disconnect_on_quit=bool(data.get("disconnect_on_quit", True)),
            desktop_notifications=bool(data.get("desktop_notifications", True)),
            autostart=bool(data.get("autostart", False)),
            compact_mode=bool(data.get("compact_mode", True)),
            ui_layout=_parse_ui_layout(data.get("ui_layout")),
            ui_theme=_parse_enum(UITheme, data.get("ui_theme"), UITheme.DARK),
            language=lang,
            security_monitor_enabled=bool(data.get("security_monitor_enabled", False)),
            security_check_interval_hours=sec_hours,
            ignored_security_alerts=_parse_unique_str_list(data.get("ignored_security_alerts")),
            email_notify_on_ip=bool(data.get("email_notify_on_ip", False)),
            email_recipient=str(data.get("email_recipient") or ""),
            smtp_host=str(data.get("smtp_host") or ""),
            smtp_port=_parse_int(data.get("smtp_port"), default=587),
            smtp_use_tls=bool(data.get("smtp_use_tls", True)),
            smtp_username=str(data.get("smtp_username") or ""),
        )


@dataclass
class GatewayInspectionResult:
    """Resultado da inspeção de gateway via `snx-rs -m info`."""

    success: bool
    detected_methods: list[str] = field(default_factory=list)
    login_types: list[str] = field(default_factory=list)
    suggested_login_type: Optional[str] = None
    raw_output: str = ""
    error: Optional[VPNAppError] = None


@dataclass
class DaemonStatusResult:
    """Resultado da consulta de status do daemon `snxctl`."""

    is_connected: bool
    assigned_ip: Optional[str] = None
    interface_name: Optional[str] = None
    raw_output: str = ""
    error: Optional[VPNAppError] = None


@dataclass
class SystemDiagnostics:
    """Diagnóstico da disponibilidade do `snxctl` e do serviço `snx-rs`."""

    snxctl_found: bool
    snxctl_path: Optional[str] = None
    snxctl_version: Optional[str] = None
    snx_rs_found: bool = False
    snx_rs_path: Optional[str] = None
    daemon_running: bool = False
    message: Optional[str] = None

    @property
    def is_healthy(self) -> bool:
        return self.snxctl_found and self.daemon_running


@dataclass(frozen=True)
class LogEntry:
    """Entrada de log sanitizada exibida na interface."""

    timestamp: datetime
    level: LogLevel
    source: str
    message: str

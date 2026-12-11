"""Backends VPN: motor real `snx-rs`/`snxctl` (via PTY) e MockVPNBackend."""

from __future__ import annotations

import asyncio
import errno
import os
import pty
import re
import select
import shutil
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Awaitable, Callable, Optional, Protocol

from snxlinux.core.config_generator import SnxConfigGenerator, normalize_server_target
from snxlinux.core.log_sanitizer import LogSanitizer
from snxlinux.core.models import (
    ActiveSessionInfo,
    AuthMethod,
    DaemonStatusResult,
    GatewayInspectionResult,
    LogLevel,
    SystemDiagnostics,
    VPNAppError,
    VPNProfile,
)
from snxlinux.core.network_inspector import NetworkInterfaceInspector

LogCallback = Callable[[LogLevel, str], None]
StatusCallback = Callable[[str], None]
MFACallback = Callable[[str], Awaitable[Optional[str]]]

_MFA_PROMPT_RE = re.compile(
    r"(one-time\s+password|\botp\b|\btoken\b|\bpasscode\b|\bchallenge\b|\b2fa\b|"
    r"two-factor|verification\s*code|c[oó]digo\s+de\s+verifica[cç][aã]o)",
    re.IGNORECASE,
)
_PASSWORD_PROMPT_RE = re.compile(
    r"(password|passphrase|pin\s*:|senha)",
    re.IGNORECASE,
)
_LOGIN_TYPE_RE = re.compile(r"\bvpn_[A-Za-z0-9_-]+\b")
_IPV4_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
_IP_LINE_RE = re.compile(
    r"(?im)(?:endere[çc]o\s+ip|ip\s+address|assigned\s+ip|\bip\b)\s*:\s*"
    r"((?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d))"
)
_IFACE_LINE_RE = re.compile(r"(?im)^\s*interface\s*:\s*([A-Za-z0-9._-]+)")
_IFACE_RE = re.compile(
    r"\b(?:snx-[A-Za-z0-9._-]+|tunsnx[A-Za-z0-9._-]*|utun[A-Za-z0-9._-]*|tun[A-Za-z0-9._-]*|xfrm[A-Za-z0-9._-]*)\b",
    re.IGNORECASE,
)

_FLAG_PARSE_HINTS = (
    "unexpected argument",
    "unrecognized",
    "unknown option",
    "invalid option",
    "found argument '-c'",
    "usage:",
)

_ANSI_STRIP_RE = re.compile(
    r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
)

_STUCK_SESSION_MARKERS = (
    "another connection is already in progress",
    "already connected",
    "already in progress",
    "já está conectado",
    "ja esta conectado",
    "outra conexão já está em andamento",
)

_NOISE_LINE_MARKERS = (
    "disabling all certificate checks",
    "iniciando conexão via pty",
)


def detect_snxctl_binary(custom_path: Optional[str] = None) -> Optional[str]:
    """Localiza o binário executável do `snxctl` no sistema."""
    candidates: list[Path] = []
    if custom_path and custom_path.strip():
        candidates.append(Path(custom_path.strip()).expanduser())
    which_path = shutil.which("snxctl")
    if which_path:
        candidates.append(Path(which_path))
    candidates.extend(
        [
            Path("/usr/local/bin/snxctl"),
            Path("/usr/bin/snxctl"),
            Path.home() / ".cargo" / "bin" / "snxctl",
        ]
    )
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _extract_clean_error_summary(output: str) -> str:
    """Remove ANSI e ruído para exibir a mensagem real de erro de forma legível."""
    cleaned = _ANSI_STRIP_RE.sub("", output).strip()
    if not cleaned:
        return "Erro desconhecido ao executar snxctl."

    useful_lines: list[str] = []
    for line in cleaned.splitlines():
        text = line.strip()
        if not text:
            continue
        lowered = text.lower()
        if any(noise in lowered for noise in _NOISE_LINE_MARKERS):
            continue
        useful_lines.append(text)

    if not useful_lines:
        return cleaned.splitlines()[-1].strip()[:350]

    for idx, line in enumerate(useful_lines):
        if line.lower().startswith(("error:", "erro:", "fatal:")):
            snippet = " ".join(useful_lines[idx : idx + 3])
            return snippet[:350]

    return " ".join(useful_lines[-3:])[:350]


def classify_snx_error(output: str) -> VPNAppError:
    """Classifica erros do `snxctl` / `snx-rs` com diagnóstico amigável em PT-BR."""
    raw = _ANSI_STRIP_RE.sub("", output).strip()
    lowered = raw.lower()

    if any(marker in lowered for marker in _STUCK_SESSION_MARKERS):
        return VPNAppError(
            code="session_stuck",
            title="Sessão presa no daemon snx-rs",
            message=_extract_clean_error_summary(raw),
            suggestion="sudo systemctl restart snx-rs",
            raw_details=raw or None,
        )

    daemon_markers = (
        "sem conexão ao serviço",
        "sem conexao ao serviço",
        "sem conexao ao servico",
        "no such file or directory",
        "daemon is not running",
        "connection refused",
        "socket",
    )
    if any(marker in lowered for marker in daemon_markers):
        return VPNAppError(
            code="daemon_not_running",
            title="Serviço snx-rs não está em execução",
            message=(
                "Não foi possível conectar ao daemon snx-rs. "
                "Execute `sudo systemctl enable --now snx-rs` no terminal e tente novamente."
            ),
            suggestion="sudo systemctl enable --now snx-rs",
            raw_details=raw or None,
        )

    cert_markers = (
        "certificate was not trusted",
        "certificate verify failed",
        "self-signed",
        "self signed",
        "unknown ca",
        "invalid certificate",
    )
    if any(marker in lowered for marker in cert_markers):
        return VPNAppError(
            code="certificate_error",
            title="Certificado SSL do servidor não confiável",
            message=(
                "O certificado apresentado pelo gateway não foi validado pelo sistema."
            ),
            suggestion=(
                'Ative "Ignorar validação do certificado SSL do servidor" ou informe um arquivo CA (.pem/.crt/.der) no perfil.'
            ),
            raw_details=raw or None,
        )

    auth_markers = (
        "authentication failed",
        "invalid credentials",
        "access denied",
        "wrong password",
        "invalid password",
        "falha de autenticação",
        "falha de autenticacao",
        "login failed",
        "unauthorized",
    )
    if any(marker in lowered for marker in auth_markers):
        return VPNAppError(
            code="auth_failed",
            title="Falha de autenticação",
            message="Usuário, senha, certificado ou código OTP rejeitado pelo gateway VPN.",
            suggestion="Confira suas credenciais, método de login e código Token/OTP.",
            raw_details=raw or None,
        )

    summary = _extract_clean_error_summary(raw)
    return VPNAppError(
        code="connection_failed",
        title="Falha na conexão VPN",
        message=summary,
        suggestion="Consulte o painel de logs para detalhes completos da execução.",
        raw_details=raw or None,
    )


def parse_gateway_info(raw_output: str) -> tuple[list[str], list[str], Optional[str]]:
    """Extrai métodos de autenticação e `login_type`s (`vpn_*`) da saída de `snx-rs -m info`."""
    lowered = raw_output.lower()
    methods: list[str] = []

    if any(k in lowered for k in ("password", "username", "user-pass", "userpass", "senha")):
        methods.append("Usuário e Senha")
    if any(k in lowered for k in ("otp", "token", "2fa", "passcode", "challenge", "securid")):
        methods.append("Token / OTP")
    if any(k in lowered for k in ("cert", "pkcs12", "p12", "x509", "smartcard")):
        methods.append("Certificado (.p12)")
    if any(k in lowered for k in ("saml", "sso", "oauth", "oidc", "browser")):
        methods.append("SAML / SSO")

    seen: set[str] = set()
    login_types: list[str] = []
    for match in _LOGIN_TYPE_RE.findall(raw_output):
        if match not in seen:
            seen.add(match)
            login_types.append(match)

    suggested = login_types[0] if login_types else None
    return methods, login_types, suggested


def parse_status_output(output: str, returncode: int) -> DaemonStatusResult:
    """Interpreta a saída do comando `snxctl status`."""
    lowered = output.lower()
    if returncode != 0:
        err = classify_snx_error(output)
        if err.code == "daemon_not_running":
            return DaemonStatusResult(is_connected=False, raw_output=output, error=err)

    disconnected_markers = (
        "not connected",
        "disconnected",
        "desconectado",
        "no active",
        "inactive",
        "tunnel is down",
        "status: down",
    )
    if any(marker in lowered for marker in disconnected_markers):
        return DaemonStatusResult(is_connected=False, raw_output=output)

    connected_markers = (
        "connected",
        "conectado",
        "tunnel is up",
        "status: up",
        "active",
        "established",
        "ip:",
    )
    is_connected = returncode == 0 and any(marker in lowered for marker in connected_markers)

    assigned_ip: Optional[str] = None
    ip_line_match = _IP_LINE_RE.search(output)
    if ip_line_match:
        candidate = ip_line_match.group(1)
        if candidate not in ("0.0.0.0", "127.0.0.1", "255.255.255.255"):
            assigned_ip = candidate
    if not assigned_ip:
        for candidate in _IPV4_RE.findall(output):
            if candidate not in ("0.0.0.0", "127.0.0.1", "255.255.255.255"):
                assigned_ip = candidate
                break

    iface_line_match = _IFACE_LINE_RE.search(output)
    if iface_line_match:
        interface_name: Optional[str] = iface_line_match.group(1)
    else:
        iface_match = _IFACE_RE.search(output)
        interface_name = iface_match.group(0) if iface_match else None

    if assigned_ip and interface_name and returncode == 0:
        is_connected = True

    return DaemonStatusResult(
        is_connected=is_connected,
        assigned_ip=assigned_ip,
        interface_name=interface_name,
        raw_output=output,
    )


class VPNBackendProtocol(Protocol):
    """Contrato comum para backend real (`snx-rs`) e backend simulado (`MockVPNBackend`)."""

    is_mock: bool

    async def connect(
        self,
        profile: VPNProfile,
        password: Optional[str],
        on_log: LogCallback,
        on_status: StatusCallback,
        on_mfa_required: MFACallback,
    ) -> ActiveSessionInfo:
        ...

    async def disconnect(self, on_log: LogCallback) -> None:
        ...

    async def status(self) -> DaemonStatusResult:
        ...

    async def inspect_gateway(
        self,
        profile: VPNProfile,
        on_log: LogCallback,
    ) -> GatewayInspectionResult:
        ...

    async def diagnose(self) -> SystemDiagnostics:
        ...

    def cancel_pending(self) -> None:
        ...


class SnxRsBackend:
    """Backend real controlando `snxctl` + serviço `systemd` `snx-rs` via PTY."""

    is_mock: bool = False

    def __init__(
        self,
        log_sanitizer: LogSanitizer,
        config_generator: Optional[SnxConfigGenerator] = None,
        network_inspector: Optional[NetworkInterfaceInspector] = None,
        custom_snxctl_path: Optional[str] = None,
    ) -> None:
        self._sanitizer = log_sanitizer
        self._config_generator = config_generator or SnxConfigGenerator()
        self._network_inspector = network_inspector or NetworkInterfaceInspector()
        self._custom_snxctl_path = custom_snxctl_path
        self._last_config_path: Optional[Path] = None
        self._active_proc: Optional[subprocess.Popen[bytes]] = None
        self._cancel_event = threading.Event()
        self._stuck_retry_delay: float = 1.0

    def set_custom_snxctl_path(self, path: Optional[str]) -> None:
        self._custom_snxctl_path = path.strip() if path and path.strip() else None

    def resolve_snxctl_path(self) -> Optional[str]:
        return detect_snxctl_binary(self._custom_snxctl_path)

    def resolve_snx_rs_path(self) -> Optional[str]:
        candidates: list[Path] = []
        snxctl = self.resolve_snxctl_path()
        if snxctl:
            candidates.append(Path(snxctl).parent / "snx-rs")
        which_path = shutil.which("snx-rs")
        if which_path:
            candidates.append(Path(which_path))
        candidates.extend(
            [
                Path("/usr/local/bin/snx-rs"),
                Path("/usr/bin/snx-rs"),
                Path("/usr/sbin/snx-rs"),
                Path.home() / ".cargo" / "bin" / "snx-rs",
            ]
        )
        for candidate in candidates:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
        return None

    def cancel_pending(self) -> None:
        """Cancela uma conexão interativa pendente encerrando o processo PTY."""
        self._cancel_event.set()
        proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    async def _run_subcommand_with_config(
        self,
        snxctl_path: str,
        subcommand: str,
    ) -> tuple[int, str]:
        conf = self._last_config_path
        if conf and conf.exists():
            cmd_variants = [
                [snxctl_path, "-c", str(conf), subcommand],
                [snxctl_path, subcommand, "-c", str(conf)],
            ]
        else:
            cmd_variants = [[snxctl_path, subcommand]]

        for idx, cmd in enumerate(cmd_variants):
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            stdout_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=15.0)
            output = self._sanitizer.sanitize(stdout_bytes.decode("utf-8", errors="replace"))
            returncode = proc.returncode if proc.returncode is not None else 1

            if (
                returncode != 0
                and idx == 0
                and len(cmd_variants) > 1
                and any(hint in output.lower() for hint in _FLAG_PARSE_HINTS)
            ):
                continue

            return returncode, output

        return 1, ""

    async def status(self) -> DaemonStatusResult:
        snxctl_path = self.resolve_snxctl_path()
        if not snxctl_path:
            return DaemonStatusResult(
                is_connected=False,
                error=VPNAppError(
                    code="snxctl_missing",
                    title="snxctl não encontrado",
                    message="O binário `snxctl` não foi localizado no sistema.",
                    suggestion="Instale o snx-rs ou configure o caminho do snxctl nas Configurações.",
                ),
            )

        try:
            returncode, output = await self._run_subcommand_with_config(snxctl_path, "status")
        except asyncio.TimeoutError:
            return DaemonStatusResult(
                is_connected=False,
                raw_output="Timeout ao consultar snxctl status",
            )
        except OSError as exc:
            return DaemonStatusResult(
                is_connected=False,
                raw_output=str(exc),
                error=classify_snx_error(str(exc)),
            )

        return parse_status_output(output, returncode)

    async def disconnect(self, on_log: LogCallback) -> None:
        self.cancel_pending()
        snxctl_path = self.resolve_snxctl_path()
        if not snxctl_path:
            on_log(LogLevel.WARNING, "snxctl não encontrado para desconexão; encerrando estado local.")
            return

        on_log(LogLevel.INFO, "Executando snxctl disconnect...")
        try:
            returncode, output = await self._run_subcommand_with_config(snxctl_path, "disconnect")
        except asyncio.TimeoutError as exc:
            raise VPNAppError(
                code="disconnect_timeout",
                title="Tempo esgotado ao desconectar",
                message="O comando `snxctl disconnect` não respondeu em 15 segundos.",
            ) from exc

        for line in output.splitlines():
            cleaned = line.strip()
            if cleaned:
                on_log(LogLevel.INFO if returncode == 0 else LogLevel.WARNING, cleaned)

        if returncode != 0 and output.strip():
            err = classify_snx_error(output)
            if err.code == "daemon_not_running":
                raise err

    async def inspect_gateway(
        self,
        profile: VPNProfile,
        on_log: LogCallback,
    ) -> GatewayInspectionResult:
        snx_rs_path = self.resolve_snx_rs_path()
        if not snx_rs_path:
            err = VPNAppError(
                code="snx_rs_missing",
                title="Binário snx-rs não encontrado",
                message="Não foi possível localizar o executável `snx-rs` para inspecionar o gateway.",
                suggestion="Verifique se o pacote `snx-rs` está instalado no PATH ou no mesmo diretório do `snxctl`.",
            )
            return GatewayInspectionResult(success=False, error=err)

        target = normalize_server_target(profile.server_address, profile.port)
        if not target:
            err = VPNAppError(
                code="invalid_server",
                title="Servidor inválido",
                message="Informe o endereço do servidor antes de detectar os métodos.",
            )
            return GatewayInspectionResult(success=False, error=err)

        # ATENÇÃO: NUNCA passar `-p <port>` pois `-p` no snx-rs significa `--password`!
        cmd: list[str] = [snx_rs_path, "-m", "info", "-s", target]
        if profile.ignore_server_cert:
            cmd.extend(["-X", "true"])
        if profile.ca_cert_path and profile.ca_cert_path.strip():
            cmd.extend(["-k", profile.ca_cert_path.strip()])

        on_log(LogLevel.DEBUG, f"Executando inspeção de gateway: {' '.join(cmd)}")

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            stdout_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=20.0)
        except asyncio.TimeoutError:
            err = VPNAppError(
                code="inspect_timeout",
                title="Timeout na detecção do servidor",
                message=f"O gateway {target} não respondeu em 20 segundos.",
            )
            return GatewayInspectionResult(success=False, error=err)
        except OSError as exc:
            err = classify_snx_error(str(exc))
            return GatewayInspectionResult(success=False, error=err)

        raw_output = self._sanitizer.sanitize(stdout_bytes.decode("utf-8", errors="replace"))
        for line in raw_output.splitlines():
            on_log(LogLevel.DEBUG, f"[snx-rs -m info] {line}")

        returncode = proc.returncode if proc.returncode is not None else 1
        methods, login_types, suggested = parse_gateway_info(raw_output)

        if returncode != 0 and not methods and not login_types:
            return GatewayInspectionResult(
                success=False,
                raw_output=raw_output,
                error=classify_snx_error(raw_output),
            )

        return GatewayInspectionResult(
            success=True,
            detected_methods=methods,
            login_types=login_types,
            suggested_login_type=suggested,
            raw_output=raw_output,
        )

    async def diagnose(self) -> SystemDiagnostics:
        snxctl_path = self.resolve_snxctl_path()
        snx_rs_path = self.resolve_snx_rs_path()
        version: Optional[str] = None
        daemon_running = False
        message: Optional[str] = None

        if snxctl_path:
            try:
                proc = await asyncio.create_subprocess_exec(
                    snxctl_path,
                    "--version",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
                out, _ = await asyncio.wait_for(proc.communicate(), timeout=5.0)
                if proc.returncode == 0:
                    version = out.decode("utf-8", errors="replace").strip().splitlines()[0]
            except Exception:
                pass

            # Verifica serviço systemd `snx-rs` e também confirma com `snxctl status`.
            systemd_active = False
            systemctl = shutil.which("systemctl")
            if systemctl:
                try:
                    proc = await asyncio.create_subprocess_exec(
                        systemctl,
                        "is-active",
                        "snx-rs",
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    out, _ = await asyncio.wait_for(proc.communicate(), timeout=4.0)
                    systemd_active = out.decode("utf-8", errors="replace").strip() == "active"
                except Exception:
                    systemd_active = False

            status_res = await self.status()
            if systemd_active:
                daemon_running = True
            elif status_res.error and status_res.error.code == "daemon_not_running":
                daemon_running = False
                message = status_res.error.message
            else:
                daemon_running = True

            if not daemon_running and not message:
                message = (
                    "O serviço systemd `snx-rs` parece estar parado. "
                    "Execute: sudo systemctl enable --now snx-rs"
                )
        else:
            message = (
                "Binário `snxctl` não encontrado no sistema. Instale o `snx-rs` ou ajuste o caminho nas Configurações."
            )

        return SystemDiagnostics(
            snxctl_found=snxctl_path is not None,
            snxctl_path=snxctl_path,
            snxctl_version=version,
            snx_rs_found=snx_rs_path is not None,
            snx_rs_path=snx_rs_path,
            daemon_running=daemon_running,
            message=message,
        )

    async def connect(
        self,
        profile: VPNProfile,
        password: Optional[str],
        on_log: LogCallback,
        on_status: StatusCallback,
        on_mfa_required: MFACallback,
    ) -> ActiveSessionInfo:
        snxctl_path = self.resolve_snxctl_path()
        if not snxctl_path:
            raise VPNAppError(
                code="snxctl_missing",
                title="snxctl não encontrado",
                message="O binário `snxctl` não está instalado ou não foi encontrado no PATH.",
                suggestion="Instale o snx-rs ou configure o caminho do snxctl em Configurações.",
            )

        if profile.custom_config_path and profile.custom_config_path.strip():
            config_path = Path(profile.custom_config_path.strip()).expanduser()
            if not config_path.is_file():
                raise VPNAppError(
                    code="config_missing",
                    title="Arquivo .conf customizado não encontrado",
                    message=f"O arquivo informado não existe: {config_path}",
                )
        else:
            config_path = self._config_generator.generate(profile)

        self._last_config_path = config_path
        self._cancel_event.clear()

        if password:
            self._sanitizer.register_secret(password)

        cmd = [snxctl_path, "connect", "-c", str(config_path), *profile.extra_arguments]
        on_log(LogLevel.INFO, f"Iniciando conexão via PTY: snxctl connect -c {config_path}")
        on_status(f"Conectando a {normalize_server_target(profile.server_address, profile.port)}...")

        loop = asyncio.get_running_loop()

        def emit_log(level: LogLevel, msg: str) -> None:
            loop.call_soon_threadsafe(on_log, level, self._sanitizer.sanitize(msg))

        def emit_status(msg: str) -> None:
            loop.call_soon_threadsafe(on_status, msg)

        def request_mfa(prompt_text: str) -> Optional[str]:
            fut = asyncio.run_coroutine_threadsafe(on_mfa_required(prompt_text), loop)
            return fut.result()

        returncode, pty_output = await asyncio.to_thread(
            self._run_connect_pty,
            cmd,
            password,
            emit_log,
            emit_status,
            request_mfa,
        )

        sanitized_output = self._sanitizer.sanitize(pty_output)
        if self._cancel_event.is_set():
            raise VPNAppError(
                code="cancelled",
                title="Conexão cancelada",
                message="A tentativa de conexão foi cancelada pelo usuário.",
            )

        if returncode != 0 and any(
            marker in sanitized_output.lower()
            for marker in ("another connection is already in progress", "already connected")
        ):
            on_log(
                LogLevel.WARNING,
                "Sessão presa detectada no daemon; executando snxctl disconnect e tentando novamente...",
            )
            on_status("Limpando sessão presa no daemon...")
            try:
                await self._run_subcommand_with_config(snxctl_path, "disconnect")
            except Exception:
                pass
            await asyncio.sleep(self._stuck_retry_delay)
            if self._cancel_event.is_set():
                raise VPNAppError(
                    code="cancelled",
                    title="Conexão cancelada",
                    message="A tentativa de conexão foi cancelada pelo usuário.",
                )

            on_status(f"Reconectando a {normalize_server_target(profile.server_address, profile.port)}...")
            returncode, pty_output = await asyncio.to_thread(
                self._run_connect_pty,
                cmd,
                password,
                emit_log,
                emit_status,
                request_mfa,
            )
            sanitized_output = self._sanitizer.sanitize(pty_output)
            if self._cancel_event.is_set():
                raise VPNAppError(
                    code="cancelled",
                    title="Conexão cancelada",
                    message="A tentativa de conexão foi cancelada pelo usuário.",
                )

        if returncode != 0:
            raise classify_snx_error(sanitized_output)

        status_res = await self.status()
        parsed_pty = parse_status_output(sanitized_output, returncode)
        tunnel_iface = self._network_inspector.find_active_tunnel(
            status_res.interface_name or parsed_pty.interface_name
        )

        assigned_ip = (
            status_res.assigned_ip
            or parsed_pty.assigned_ip
            or (tunnel_iface.ip_addresses[0] if tunnel_iface and tunnel_iface.ip_addresses else None)
        )
        interface_name = (
            status_res.interface_name
            or parsed_pty.interface_name
            or (tunnel_iface.name if tunnel_iface else None)
        )

        return ActiveSessionInfo(
            profile_id=profile.id,
            profile_name=profile.name,
            gateway_address=normalize_server_target(profile.server_address, profile.port),
            assigned_ip=assigned_ip,
            interface_name=interface_name,
            connected_at=datetime.now(timezone.utc),
        )

    def _run_connect_pty(
        self,
        cmd: list[str],
        password: Optional[str],
        emit_log: LogCallback,
        emit_status: StatusCallback,
        request_mfa: Callable[[str], Optional[str]],
    ) -> tuple[int, str]:
        master_fd, slave_fd = pty.openpty()
        proc: Optional[subprocess.Popen[bytes]] = None
        collected_chunks: list[str] = []
        pending_buffer = ""
        password_sent = False
        auth_aborted_output: Optional[str] = None

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
                start_new_session=True,
            )
            self._active_proc = proc
        finally:
            os.close(slave_fd)

        os.set_blocking(master_fd, False)

        def handle_prompt_buffer() -> bool:
            nonlocal pending_buffer, password_sent, auth_aborted_output
            stripped = pending_buffer.strip()
            if not stripped:
                return True

            if _MFA_PROMPT_RE.search(stripped):
                sanitized_prompt = self._sanitizer.sanitize(stripped)
                emit_log(LogLevel.INFO, sanitized_prompt)
                emit_status("Aguardando código MFA/Token...")
                pending_buffer = ""

                code = request_mfa(sanitized_prompt)
                if code is None or not code.strip():
                    self._cancel_event.set()
                    if proc and proc.poll() is None:
                        proc.terminate()
                    return False

                clean_code = code.strip()
                self._sanitizer.register_secret(clean_code)
                os.write(master_fd, (clean_code + "\r").encode("utf-8"))
                emit_status("Validando código MFA...")
                return True

            if _PASSWORD_PROMPT_RE.search(stripped):
                sanitized_prompt = self._sanitizer.sanitize(stripped)
                emit_log(LogLevel.INFO, sanitized_prompt)
                pending_buffer = ""

                if password_sent:
                    auth_aborted_output = "authentication failed: senha solicitada novamente"
                    if proc and proc.poll() is None:
                        proc.terminate()
                    return False

                if not password:
                    auth_aborted_output = "authentication failed: senha não informada"
                    if proc and proc.poll() is None:
                        proc.terminate()
                    return False

                password_sent = True
                os.write(master_fd, (password + "\r").encode("utf-8"))
                emit_status("Autenticando credenciais...")
                return True

            return True

        try:
            while True:
                if self._cancel_event.is_set():
                    if proc and proc.poll() is None:
                        proc.terminate()
                    break

                ready, _, _ = select.select([master_fd], [], [], 0.15)
                if ready:
                    try:
                        raw_bytes = os.read(master_fd, 4096)
                    except BlockingIOError:
                        continue
                    except OSError as exc:
                        if exc.errno == errno.EIO:
                            break
                        raise

                    if not raw_bytes:
                        break

                    text = raw_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                    collected_chunks.append(text)
                    pending_buffer += text

                    while "\n" in pending_buffer:
                        line, pending_buffer = pending_buffer.split("\n", 1)
                        if line.strip():
                            emit_log(LogLevel.INFO, line)

                    if pending_buffer.rstrip().endswith((":", "?", ">")):
                        if not handle_prompt_buffer():
                            break
                else:
                    if pending_buffer.strip():
                        if not handle_prompt_buffer():
                            break
                    if proc.poll() is not None:
                        # Drena eventual resíduo final após término do processo.
                        try:
                            tail = os.read(master_fd, 4096)
                            if tail:
                                text = tail.decode("utf-8", errors="replace").replace("\r\n", "\n")
                                collected_chunks.append(text)
                                pending_buffer += text
                        except OSError:
                            pass
                        break

            if pending_buffer.strip():
                emit_log(LogLevel.INFO, pending_buffer.strip())

            returncode = proc.wait(timeout=5.0)
        finally:
            self._active_proc = None
            try:
                os.close(master_fd)
            except OSError:
                pass

        full_output = "".join(collected_chunks)
        if auth_aborted_output:
            full_output = f"{full_output}\n{auth_aborted_output}".strip()
            returncode = 1

        return returncode, full_output


class MockVPNBackend:
    """Backend de simulação completo para testes e uso sem `snx-rs` instalado."""

    is_mock: bool = True

    def __init__(
        self,
        log_sanitizer: LogSanitizer,
        connect_delay: float = 0.25,
        simulate_auth_error: bool = False,
        simulate_cert_error: bool = False,
    ) -> None:
        self._sanitizer = log_sanitizer
        self.connect_delay = connect_delay
        self.simulate_auth_error = simulate_auth_error
        self.simulate_cert_error = simulate_cert_error
        self._connected_session: Optional[ActiveSessionInfo] = None
        self._cancelled = False
        self.force_drop_on_status = False

    def cancel_pending(self) -> None:
        self._cancelled = True

    async def connect(
        self,
        profile: VPNProfile,
        password: Optional[str],
        on_log: LogCallback,
        on_status: StatusCallback,
        on_mfa_required: MFACallback,
    ) -> ActiveSessionInfo:
        self._cancelled = False
        target = normalize_server_target(profile.server_address, profile.port) or "vpn.exemplo.local"

        if password:
            self._sanitizer.register_secret(password)

        on_log(LogLevel.INFO, f"[MOCK] Iniciando sessão PTY simulada com {target}...")
        on_status(f"Conectando a {target} (Simulação)...")
        await asyncio.sleep(self.connect_delay)

        if self._cancelled:
            raise VPNAppError(
                code="cancelled",
                title="Conexão cancelada",
                message="A conexão simulada foi cancelada.",
            )

        if (
            self.simulate_cert_error or "badcert" in target.lower()
        ) and not profile.ignore_server_cert:
            err_msg = "certificate was not trusted by system trust store"
            on_log(LogLevel.ERROR, f"[MOCK] {err_msg}")
            raise classify_snx_error(err_msg)

        if self.simulate_auth_error or (password or "").strip().lower() in (
            "wrong",
            "erro",
            "invalid",
        ):
            err_msg = "authentication failed: invalid credentials"
            on_log(LogLevel.ERROR, f"[MOCK] {err_msg}")
            raise classify_snx_error(err_msg)

        needs_mfa = (
            profile.auth_method == AuthMethod.PASSWORD_WITH_OTP
            or "mfa" in profile.username.lower()
            or "otp" in profile.username.lower()
        )
        if needs_mfa:
            on_log(LogLevel.INFO, "[MOCK] Servidor solicitou Token / One-Time Password.")
            on_status("Aguardando código MFA/Token...")
            code = await on_mfa_required("Digite o código Token / OTP (simulação):")
            if code is None or not code.strip():
                raise VPNAppError(
                    code="cancelled",
                    title="Conexão cancelada",
                    message="Desafio MFA cancelado pelo usuário.",
                )
            clean_code = code.strip()
            self._sanitizer.register_secret(clean_code)
            on_log(LogLevel.INFO, f"[MOCK] Enviando código OTP {clean_code} ao PTY...")
            await asyncio.sleep(self.connect_delay)
            if clean_code in ("000000", "invalid"):
                raise classify_snx_error("authentication failed: invalid token")

        session = ActiveSessionInfo(
            profile_id=profile.id,
            profile_name=profile.name,
            gateway_address=target,
            assigned_ip="10.240.12.42",
            interface_name="tunsnx0",
            connected_at=datetime.now(timezone.utc),
        )
        self._connected_session = session
        self.force_drop_on_status = False
        on_log(
            LogLevel.INFO,
            f"[MOCK] Túnel estabelecido: interface={session.interface_name} ip={session.assigned_ip}",
        )
        return session

    async def disconnect(self, on_log: LogCallback) -> None:
        self._cancelled = True
        on_log(LogLevel.INFO, "[MOCK] Encerrando túnel VPN simulado...")
        await asyncio.sleep(min(self.connect_delay, 0.05))
        self._connected_session = None
        on_log(LogLevel.INFO, "[MOCK] Túnel desconectado.")

    async def status(self) -> DaemonStatusResult:
        if self._connected_session is None or self.force_drop_on_status:
            self._connected_session = None
            return DaemonStatusResult(is_connected=False, raw_output="[MOCK] Status: Disconnected")
        return DaemonStatusResult(
            is_connected=True,
            assigned_ip=self._connected_session.assigned_ip,
            interface_name=self._connected_session.interface_name,
            raw_output=(
                f"[MOCK] Status: Connected ({self._connected_session.interface_name} "
                f"- {self._connected_session.assigned_ip})"
            ),
        )

    async def inspect_gateway(
        self,
        profile: VPNProfile,
        on_log: LogCallback,
    ) -> GatewayInspectionResult:
        target = normalize_server_target(profile.server_address, profile.port) or "vpn.exemplo.local"
        raw = (
            f"[MOCK] Gateway: {target}\n"
            "Auth Methods: Username/Password, One-Time Password (OTP)\n"
            "Available Login Types: vpn_corp_users, vpn_contractors"
        )
        for line in raw.splitlines():
            on_log(LogLevel.DEBUG, f"[snx-rs -m info] {line}")

        methods, login_types, suggested = parse_gateway_info(raw)
        return GatewayInspectionResult(
            success=True,
            detected_methods=methods,
            login_types=login_types,
            suggested_login_type=suggested,
            raw_output=raw,
        )

    async def diagnose(self) -> SystemDiagnostics:
        return SystemDiagnostics(
            snxctl_found=True,
            snxctl_path="mock://snxctl",
            snxctl_version="snxctl 6.7.0 (Simulação)",
            snx_rs_found=True,
            snx_rs_path="mock://snx-rs",
            daemon_running=True,
            message="Modo Simulação ativo.",
        )

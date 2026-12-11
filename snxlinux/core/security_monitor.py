"""Monitoramento opt-in de segurança/atualizações e gerenciador seguro de snx-rs."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Optional

from snxlinux import __version__ as SNXLINUX_VERSION
from snxlinux.core.backend import detect_snxctl_binary
from snxlinux.core.models import SystemDiagnostics

_SEMVER_RE = re.compile(r"v?(\d+(?:\.\d+){1,3})")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_FULL_CHANGELOG_RE = re.compile(r"(?im)^.*full changelog.*$")

DEFAULT_BACKUP_ROOT = Path.home() / ".local" / "share" / "snxlinux" / "backups"
ALLOWED_MANAGED_COMPONENTS: frozenset[str] = frozenset({"snx-rs"})


class UpdatePolicy(str, Enum):
    """Política de ação por tipo de componente monitorado."""

    REPORT_TO_DEVELOPER = "report_to_developer"
    MANAGED_EXTERNAL_UPDATE = "managed_external_update"


class AlertSeverity(str, Enum):
    """Severidade normalizada de alertas de vulnerabilidade ou atualização."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UPDATE = "update"


class AlertKind(str, Enum):
    """Classificação do alerta detectado."""

    VULNERABILITY = "vulnerability"
    UPDATE = "update"


class TrustedReferenceSources:
    """Whitelist estrita de URLs oficiais (apenas HTTPS e domínios confiáveis)."""

    ALLOWED_DOMAINS: frozenset[str] = frozenset(
        {
            "api.github.com",
            "github.com",
            "api.osv.dev",
            "osv.dev",
        }
    )
    ALLOWED_DOWNLOAD_REDIRECT_DOMAINS: frozenset[str] = frozenset(
        {
            "github.com",
            "objects.githubusercontent.com",
            "release-assets.githubusercontent.com",
        }
    )
    SNX_RS_OWNER = "ancwrd1"
    SNX_RS_REPO = "snx-rs"
    SNXLINUX_OWNER = "fsconrado"
    SNXLINUX_REPO = "snxlinux"

    @classmethod
    def is_trusted_url(
        cls,
        url: str,
        *,
        allow_download_redirects: bool = False,
    ) -> bool:
        """Retorna True somente para HTTPS sem credenciais embutidas nos domínios permitidos."""
        raw = (url or "").strip()
        if not raw:
            return False
        try:
            parsed = urllib.parse.urlparse(raw)
        except ValueError:
            return False
        if parsed.scheme.lower() != "https":
            return False
        if parsed.username or parsed.password:
            return False
        host = (parsed.hostname or "").rstrip(".").lower()
        if not host:
            return False
        allowed = (
            cls.ALLOWED_DOWNLOAD_REDIRECT_DOMAINS
            if allow_download_redirects
            else cls.ALLOWED_DOMAINS
        )
        return host in allowed

    @classmethod
    def validate_url(
        cls,
        url: str,
        *,
        allow_download_redirects: bool = False,
    ) -> str:
        """Valida estritamente uma URL oficial; lança ValueError se não confiável."""
        cleaned = (url or "").strip()
        if not cls.is_trusted_url(
            cleaned,
            allow_download_redirects=allow_download_redirects,
        ):
            raise ValueError(
                f"URL rejeitada pela whitelist de fontes confiáveis (apenas HTTPS oficial): {cleaned}"
            )
        return cleaned

    @classmethod
    def github_latest_release_url(cls, owner: str, repo: str) -> str:
        return cls.validate_url(
            f"https://api.github.com/repos/{owner}/{repo}/releases/latest"
        )

    @classmethod
    def github_advisories_url(cls, owner: str, repo: str) -> str:
        return cls.validate_url(
            f"https://api.github.com/repos/{owner}/{repo}/security-advisories"
        )

    @classmethod
    def github_repo_releases_url(cls, owner: str, repo: str) -> str:
        return cls.validate_url(f"https://github.com/{owner}/{repo}/releases")

    @classmethod
    def osv_query_url(cls) -> str:
        return cls.validate_url("https://api.osv.dev/v1/query")

    @classmethod
    def github_new_issue_url(
        cls,
        owner: str,
        repo: str,
        title: str,
        body: str,
    ) -> str:
        query = urllib.parse.urlencode({"title": title, "body": body})
        return cls.validate_url(f"https://github.com/{owner}/{repo}/issues/new?{query}")

    @classmethod
    def source_label_for(cls, component: str) -> str:
        if component == "snx-rs":
            return (
                f"GitHub Oficial ({cls.SNX_RS_OWNER}/{cls.SNX_RS_REPO}) "
                "• OSV.dev (Google)"
            )
        return f"GitHub Oficial ({cls.SNXLINUX_OWNER}/{cls.SNXLINUX_REPO})"


def extract_version(raw: Optional[str]) -> Optional[str]:
    """Extrai a primeira versão numérica (`X.Y` / `X.Y.Z`) de uma string."""
    if not raw:
        return None
    match = _SEMVER_RE.search(str(raw).strip())
    if not match:
        return None
    return match.group(1)


def parse_version(raw: Optional[str]) -> Optional[tuple[int, ...]]:
    """Converte string de versão em tupla numérica comparável."""
    extracted = extract_version(raw)
    if extracted is None:
        return None
    try:
        return tuple(int(part) for part in extracted.split("."))
    except ValueError:
        return None


def compare_versions(v1: str, v2: str) -> int:
    """Compara versões numéricas: retorna `-1`, `0` ou `1`."""
    t1 = parse_version(v1)
    t2 = parse_version(v2)
    if t1 is None or t2 is None:
        raise ValueError(f"Versão inválida para comparação: {v1!r} vs {v2!r}")
    max_len = max(len(t1), len(t2))
    p1 = t1 + (0,) * (max_len - len(t1))
    p2 = t2 + (0,) * (max_len - len(t2))
    if p1 < p2:
        return -1
    if p1 > p2:
        return 1
    return 0


def clean_markdown_summary(text: Optional[str], max_len: int = 240) -> str:
    """Remove sintaxe Markdown crua (`### Impact`, `-`, `*`, `Full Changelog`, links)."""
    if not text:
        return ""
    cleaned_lines: list[str] = []
    for raw_line in str(text).splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _FULL_CHANGELOG_RE.match(line):
            continue
        line = _MD_LINK_RE.sub(r"\1", line)
        line = _HTML_TAG_RE.sub(" ", line)
        line = re.sub(r"^#{1,6}\s*", "", line)
        line = re.sub(r"^[-*+•]\s+", "", line)
        line = re.sub(r"^\d+[.)]\s+", "", line)
        line = line.replace("**", "").replace("__", "").replace("`", "")
        line = re.sub(r"(?<!\w)[*_](?!\w)", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        # Ignora linhas que restaram apenas com um rótulo genérico de cabeçalho de advisory
        if not line or line.lower() in {"impact", "summary", "description", "patches"}:
            continue
        cleaned_lines.append(line)

    joined = " ".join(cleaned_lines)
    joined = re.sub(r"\s+", " ", joined).strip()
    if max_len > 3 and len(joined) > max_len:
        return joined[: max_len - 3].rstrip() + "..."
    return joined


def extract_fixed_version(vuln: dict[str, Any]) -> Optional[str]:
    """Lê `patched_versions` (preferencial) com fallback para `first_patched_version`."""
    candidates: list[str] = []

    raw_patched = vuln.get("patched_versions")
    if isinstance(raw_patched, str) and raw_patched.strip():
        candidates.append(raw_patched)
    elif isinstance(raw_patched, list):
        for entry in raw_patched:
            if isinstance(entry, dict):
                ident = entry.get("identifier") or entry.get("version")
                if ident:
                    candidates.append(str(ident))
            elif entry:
                candidates.append(str(entry))

    first_patched = vuln.get("first_patched_version")
    if isinstance(first_patched, dict):
        ident = first_patched.get("identifier") or first_patched.get("version")
        if ident:
            candidates.append(str(ident))
    elif isinstance(first_patched, str) and first_patched.strip():
        candidates.append(first_patched)

    parsed_versions: list[str] = []
    for cand in candidates:
        for match in _SEMVER_RE.finditer(cand):
            parsed_versions.append(match.group(1))
    if not parsed_versions:
        return None
    best = parsed_versions[0]
    for ver in parsed_versions[1:]:
        if compare_versions(ver, best) > 0:
            best = ver
    return best


def is_version_affected(
    installed_version: Optional[str],
    fixed_version: Optional[str] = None,
    vulnerable_range: Optional[str] = None,
) -> bool:
    """Retorna True se `installed_version` estiver vulnerável (evita falsos positivos)."""
    inst = extract_version(installed_version)
    if inst is None:
        return False

    fixed = extract_version(fixed_version)
    if fixed is not None and compare_versions(fixed, inst) <= 0:
        return False

    if vulnerable_range:
        clauses = [
            c.strip()
            for c in re.split(r"[,;&]+", vulnerable_range)
            if c.strip()
        ]
        if clauses:
            for clause in clauses:
                match = re.match(r"^(<=|>=|<|>|=+)\s*v?(\d+(?:\.\d+){1,3})$", clause)
                if not match:
                    continue
                op, bound = match.group(1), match.group(2)
                cmp = compare_versions(inst, bound)
                if op == "<=" and cmp > 0:
                    return False
                if op == "<" and cmp >= 0:
                    return False
                if op == ">=" and cmp < 0:
                    return False
                if op == ">" and cmp <= 0:
                    return False
                if op.startswith("=") and cmp != 0:
                    return False
    return True


def _normalize_severity(raw: Optional[str], fallback: AlertSeverity = AlertSeverity.MEDIUM) -> AlertSeverity:
    lowered = (raw or "").strip().lower()
    if lowered == "critical":
        return AlertSeverity.CRITICAL
    if lowered == "high":
        return AlertSeverity.HIGH
    if lowered in ("medium", "moderate"):
        return AlertSeverity.MEDIUM
    if lowered == "low":
        return AlertSeverity.LOW
    return fallback


@dataclass
class SecurityBackupInfo:
    """Metadados de backup controlado da versão anterior de um componente gerenciado."""

    component: str
    version: str
    backup_path: str
    previous_files: list[str] = field(default_factory=list)
    created_at: str = ""
    source: str = ""


@dataclass
class SecurityAlert:
    """Alerta de segurança ou atualização pendente exibido exclusivamente na aba Segurança."""

    id: str
    component: str
    kind: AlertKind
    severity: AlertSeverity
    title: str
    summary: str
    source_label: str
    reference_url: str
    installed_version: Optional[str] = None
    fixed_version: Optional[str] = None
    latest_version: Optional[str] = None
    policy: UpdatePolicy = UpdatePolicy.REPORT_TO_DEVELOPER
    release_download_url: Optional[str] = None


@dataclass
class ComponentSecurityStatus:
    """Resumo de status de um componente monitorado."""

    component: str
    display_name: str
    installed_version: Optional[str]
    latest_version: Optional[str]
    source_label: str
    policy: UpdatePolicy
    release_url: str
    release_summary: str = ""
    backup_info: Optional[SecurityBackupInfo] = None


@dataclass
class SecurityCheckReport:
    """Relatório consolidado da última verificação de segurança/atualizações."""

    checked_at: Optional[datetime] = None
    components: list[ComponentSecurityStatus] = field(default_factory=list)
    alerts: list[SecurityAlert] = field(default_factory=list)
    error_message: Optional[str] = None

    def visible_alerts(self, ignored_ids: Iterable[str]) -> list[SecurityAlert]:
        ignored = {item.strip() for item in ignored_ids if item and item.strip()}
        return [alert for alert in self.alerts if alert.id not in ignored]

    def ignored_count(self, ignored_ids: Iterable[str]) -> int:
        ignored = {item.strip() for item in ignored_ids if item and item.strip()}
        return len(ignored)

    def has_active_alerts(self, ignored_ids: Iterable[str]) -> bool:
        return bool(self.visible_alerts(ignored_ids))


def build_developer_issue_url(alert: SecurityAlert) -> str:
    """Constrói URL HTTPS pré-preenchida de Issue para o SNXLinux sem dados pessoais."""
    installed = alert.installed_version or "desconhecida"
    target = alert.latest_version or alert.fixed_version or "nova versão"
    title = f"[Segurança/Atualização] {alert.component}: {installed} -> {target}"
    body = (
        f"**Componente:** `{alert.component}`\n"
        f"**Versão instalada:** `{installed}`\n"
        f"**Versão / Correção detectada:** `{target}`\n"
        f"**Alerta:** `{alert.id}` — {alert.title}\n"
        f"**Fonte:** {alert.source_label}\n"
        f"**Referência oficial:** {alert.reference_url}\n\n"
        "Detalhes adicionais: (sem dados pessoais ou credenciais)\n"
    )
    return TrustedReferenceSources.github_new_issue_url(
        TrustedReferenceSources.SNXLINUX_OWNER,
        TrustedReferenceSources.SNXLINUX_REPO,
        title=title,
        body=body,
    )


class _StrictHttpsRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Impede redirecionamento para HTTP ou domínios fora da whitelist oficial."""

    def __init__(self, *, allow_download_redirects: bool = False) -> None:
        super().__init__()
        self._allow_download_redirects = allow_download_redirects

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        TrustedReferenceSources.validate_url(
            newurl,
            allow_download_redirects=self._allow_download_redirects,
        )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _default_http_request(
    method: str,
    url: str,
    payload: Optional[dict[str, Any]] = None,
    timeout: float = 8.0,
) -> Any:
    TrustedReferenceSources.validate_url(url)
    body_bytes: Optional[bytes] = None
    headers = {
        "Accept": "application/vnd.github+json, application/json",
        "User-Agent": f"SNXLinux/{SNXLINUX_VERSION}",
    }
    if payload is not None:
        body_bytes = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method.upper())
    opener = urllib.request.build_opener(_StrictHttpsRedirectHandler(allow_download_redirects=False))
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def _default_download_asset(url: str, dest_path: Path, timeout: float = 30.0) -> Path:
    TrustedReferenceSources.validate_url(url, allow_download_redirects=True)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"SNXLinux/{SNXLINUX_VERSION}"},
        method="GET",
    )
    opener = urllib.request.build_opener(_StrictHttpsRedirectHandler(allow_download_redirects=True))
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with opener.open(req, timeout=timeout) as resp, dest_path.open("wb") as out:
        shutil.copyfileobj(resp, out)
    return dest_path


class SecurityUpdateManager:
    """Gerencia atualização, rollback e exclusão de backups com whitelist estrita."""

    ALLOWED_MANAGED_COMPONENTS: frozenset[str] = ALLOWED_MANAGED_COMPONENTS

    def __init__(
        self,
        backup_root: Optional[Path] = None,
        downloader: Optional[Callable[[str, Path], Path]] = None,
        installer: Optional[Callable[[Path, str, str], None]] = None,
        restorer: Optional[Callable[[SecurityBackupInfo], None]] = None,
        snapshotter: Optional[Callable[[str, Path], list[str]]] = None,
    ) -> None:
        self.backup_root = (backup_root or DEFAULT_BACKUP_ROOT).expanduser()
        self._downloader = downloader or _default_download_asset
        self._installer = installer or self._default_install_downloaded
        self._restorer = restorer or self._default_restore_backup
        self._snapshotter = snapshotter or self._default_capture_snapshot

    @classmethod
    def _assert_allowed_component(cls, component: str) -> str:
        normalized = (component or "").strip()
        if normalized not in cls.ALLOWED_MANAGED_COMPONENTS:
            raise ValueError(
                f"Componente fora da whitelist gerenciável ({sorted(cls.ALLOWED_MANAGED_COMPONENTS)}): {component!r}"
            )
        return normalized

    def _component_backup_dir(self, component: str) -> Path:
        comp = self._assert_allowed_component(component)
        return self.backup_root / comp

    def _metadata_path(self, component: str) -> Path:
        return self._component_backup_dir(component) / "active_backup.json"

    def get_backup_info(self, component: str) -> Optional[SecurityBackupInfo]:
        comp = self._assert_allowed_component(component)
        meta_path = self._metadata_path(comp)
        if not meta_path.is_file():
            return None
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        backup_dir = Path(str(data.get("backup_path") or "")).resolve()
        scoped_root = self._component_backup_dir(comp).resolve()
        try:
            is_inside = backup_dir.is_relative_to(scoped_root)
        except ValueError:
            is_inside = False
        if not is_inside or not backup_dir.exists():
            return None
        return SecurityBackupInfo(
            component=comp,
            version=str(data.get("version") or "anterior"),
            backup_path=str(backup_dir),
            previous_files=[str(x) for x in (data.get("previous_files") or [])],
            created_at=str(data.get("created_at") or ""),
            source=str(data.get("source") or TrustedReferenceSources.source_label_for(comp)),
        )

    def _save_backup_info(self, info: SecurityBackupInfo) -> None:
        comp_dir = self._component_backup_dir(info.component)
        comp_dir.mkdir(parents=True, exist_ok=True)
        meta_path = self._metadata_path(info.component)
        payload = {
            "component": info.component,
            "version": info.version,
            "backup_path": info.backup_path,
            "previous_files": info.previous_files,
            "created_at": info.created_at,
            "source": info.source,
        }
        meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.chmod(meta_path, 0o600)

    def _default_capture_snapshot(self, component: str, dest_dir: Path) -> list[str]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        copied: list[str] = []
        for exe in ("snxctl", "snx-rs"):
            located = shutil.which(exe) or (
                detect_snxctl_binary() if exe == "snxctl" else None
            )
            if located and Path(located).is_file():
                target = dest_dir / Path(located).name
                shutil.copy2(located, target)
                copied.append(str(located))
        return copied

    def _default_install_downloaded(
        self,
        downloaded_path: Path,
        component: str,
        target_version: str,
    ) -> None:
        self._assert_allowed_component(component)
        name = downloaded_path.name.lower()
        if name.endswith(".deb"):
            cmd = [
                "pkexec",
                "sh",
                "-c",
                '(dpkg -i "$1" || (command -v apt-get >/dev/null 2>&1 && DEBIAN_FRONTEND=noninteractive apt-get install -f -y)) && systemctl enable --now snx-rs && systemctl restart snx-rs',
                "snxlinux-installer",
                str(downloaded_path),
            ]
        elif name.endswith(".rpm"):
            cmd = [
                "pkexec",
                "sh",
                "-c",
                '(command -v dnf >/dev/null 2>&1 && dnf install -y "$1" || rpm -Uvh --replacepkgs "$1") && systemctl enable --now snx-rs && systemctl restart snx-rs',
                "snxlinux-installer",
                str(downloaded_path),
            ]
        else:
            raise RuntimeError(
                f"Instalador automático suporta pacotes .deb/.rpm oficiais; arquivo recebido: {downloaded_path.name} ({target_version})."
            )

        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as exc:
            if exc.returncode in (126, 127):
                raise RuntimeError("Autenticação administrativa cancelada pelo usuário.") from exc
            details = (exc.stderr or exc.stdout or str(exc)).strip()
            raise RuntimeError(details or f"Falha na instalação (código {exc.returncode}).") from exc

    def _default_restore_backup(self, info: SecurityBackupInfo) -> None:
        self._assert_allowed_component(info.component)
        backup_dir = Path(info.backup_path)
        commands: list[str] = []
        for orig_str in info.previous_files:
            orig_path = Path(orig_str)
            saved_file = backup_dir / orig_path.name
            if not saved_file.is_file():
                continue
            if os.access(orig_path.parent, os.W_OK):
                shutil.copy2(saved_file, orig_path)
                os.chmod(orig_path, 0o755)
            else:
                commands.append(f"install -m 0755 '{saved_file}' '{orig_path}'")
        if commands:
            subprocess.run(
                ["pkexec", "sh", "-c", " && ".join(commands)],
                check=True,
                capture_output=True,
                text=True,
            )

    def update_component(
        self,
        component: str,
        download_url: str,
        target_version: str,
        installed_version: Optional[str],
    ) -> SecurityBackupInfo:
        """Salva backup da versão atual do componente whitelisted e instala a nova."""
        comp = self._assert_allowed_component(component)
        TrustedReferenceSources.validate_url(download_url, allow_download_redirects=True)

        prev_ver = extract_version(installed_version) or "anterior"
        safe_tag = re.sub(r"[^A-Za-z0-9._-]", "_", prev_ver)
        comp_dir = self._component_backup_dir(comp)
        snapshot_dir = comp_dir / f"v{safe_tag}"
        if snapshot_dir.exists():
            shutil.rmtree(snapshot_dir)
        snapshot_dir.mkdir(parents=True, exist_ok=True)

        previous_files = self._snapshotter(comp, snapshot_dir)
        backup_info = SecurityBackupInfo(
            component=comp,
            version=prev_ver,
            backup_path=str(snapshot_dir),
            previous_files=previous_files,
            created_at=datetime.now(timezone.utc).isoformat(),
            source=TrustedReferenceSources.source_label_for(comp),
        )

        staging_dir = Path(tempfile.mkdtemp(prefix=f"{comp}-staging-", dir=str(comp_dir)))
        try:
            parsed_url = urllib.parse.urlparse(download_url)
            asset_name = Path(parsed_url.path).name or f"{comp}-{target_version}.bin"
            dest_file = staging_dir / asset_name
            downloaded = self._downloader(download_url, dest_file)
            self._installer(downloaded, comp, target_version)
            self._save_backup_info(backup_info)
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)

        return backup_info

    def rollback_component(self, component: str) -> SecurityBackupInfo:
        """Restaura a versão anterior salva em backup controlado (apenas whitelist)."""
        comp = self._assert_allowed_component(component)
        info = self.get_backup_info(comp)
        if info is None:
            raise FileNotFoundError(f"Nenhum backup anterior encontrado para {comp}.")
        self._restorer(info)
        self.delete_old_backup(comp)
        return info

    def delete_old_backup(self, component: str) -> bool:
        """Remove definitivamente apenas o backup controlado de `component` dentro do diretório do app."""
        comp = self._assert_allowed_component(component)
        scoped_dir = self._component_backup_dir(comp).resolve()
        meta_path = self._metadata_path(comp)
        deleted = False

        if meta_path.is_file():
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
                raw_backup = data.get("backup_path")
                if raw_backup:
                    target = Path(str(raw_backup)).resolve()
                    if target != scoped_dir and target.is_relative_to(scoped_dir) and target.exists():
                        shutil.rmtree(target)
                        deleted = True
            except (OSError, json.JSONDecodeError, ValueError):
                pass
            meta_path.unlink(missing_ok=True)
            deleted = True

        # Remove quaisquer diretórios residuais estritamente internos de versões antigas
        if scoped_dir.exists():
            for child in list(scoped_dir.iterdir()):
                resolved = child.resolve()
                if resolved.is_relative_to(scoped_dir) and resolved != scoped_dir:
                    if child.is_dir():
                        shutil.rmtree(child, ignore_errors=True)
                    else:
                        child.unlink(missing_ok=True)
                    deleted = True
        return deleted


class SecurityMonitorService:
    """Consulta fontes oficiais HTTPS sem impactar a VPN e sem falsos positivos."""

    def __init__(
        self,
        http_client: Optional[Callable[[str, str, Optional[dict[str, Any]]], Any]] = None,
        update_manager: Optional[SecurityUpdateManager] = None,
    ) -> None:
        self._http_client = http_client or _default_http_request
        self.update_manager = update_manager or SecurityUpdateManager()

    @staticmethod
    def detect_installed_snx_rs_version(
        diagnostics: Optional[SystemDiagnostics] = None,
        custom_snxctl_path: Optional[str] = None,
    ) -> Optional[str]:
        if diagnostics and diagnostics.snxctl_version:
            parsed = extract_version(diagnostics.snxctl_version)
            if parsed:
                return parsed

        binary = detect_snxctl_binary(custom_snxctl_path)
        if not binary:
            return None
        try:
            proc = subprocess.run(
                [binary, "--version"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            return extract_version(f"{proc.stdout}\n{proc.stderr}")
        except (OSError, subprocess.SubprocessError):
            return None

    async def check_all(
        self,
        diagnostics: Optional[SystemDiagnostics] = None,
        custom_snxctl_path: Optional[str] = None,
    ) -> SecurityCheckReport:
        """Executa verificação completa em thread separada e nunca propaga erro de rede."""
        return await asyncio.to_thread(
            self._check_all_sync,
            diagnostics,
            custom_snxctl_path,
        )

    @staticmethod
    def _arch_tokens() -> tuple[str, ...]:
        machine = platform.machine().lower()
        if machine in ("aarch64", "arm64"):
            return ("arm64", "aarch64")
        return ("amd64", "x86_64")

    @classmethod
    def _pick_package_asset_for_host(
        cls,
        release_data: dict[str, Any],
        *,
        preferred_exts: tuple[str, ...],
    ) -> Optional[str]:
        assets = release_data.get("assets")
        if not isinstance(assets, list):
            return None
        arch_tokens = cls._arch_tokens()
        for ext in preferred_exts:
            for allow_webkit in (False, True):
                for asset in assets:
                    if not isinstance(asset, dict):
                        continue
                    name = str(asset.get("name") or "").lower()
                    dl_url = str(asset.get("browser_download_url") or "")
                    if not name.endswith(ext):
                        continue
                    if ext in (".deb", ".rpm") and not any(tok in name for tok in arch_tokens):
                        continue
                    if not allow_webkit and "webkit" in name:
                        continue
                    if TrustedReferenceSources.is_trusted_url(dl_url):
                        return dl_url
        return None

    @staticmethod
    def _pick_deb_asset_for_arch(release_data: dict[str, Any]) -> Optional[str]:
        return SecurityMonitorService._pick_package_asset_for_host(
            release_data, preferred_exts=(".deb",)
        )

    def _install_latest_snx_rs_sync(self) -> tuple[bool, str]:
        releases_page = TrustedReferenceSources.github_repo_releases_url(
            TrustedReferenceSources.SNX_RS_OWNER,
            TrustedReferenceSources.SNX_RS_REPO,
        )
        if not shutil.which("pkexec"):
            return False, releases_page
        has_dpkg = bool(shutil.which("dpkg"))
        has_rpm = bool(shutil.which("rpm") or shutil.which("dnf"))
        if has_dpkg:
            preferred_exts: tuple[str, ...] = (".deb",)
        elif has_rpm:
            preferred_exts = (".rpm",)
        else:
            return False, releases_page

        release_data = self._safe_fetch_json(
            "GET",
            TrustedReferenceSources.github_latest_release_url(
                TrustedReferenceSources.SNX_RS_OWNER,
                TrustedReferenceSources.SNX_RS_REPO,
            ),
        )
        if not isinstance(release_data, dict):
            return False, releases_page

        pkg_url = self._pick_package_asset_for_host(
            release_data, preferred_exts=preferred_exts
        )
        if not pkg_url:
            return False, releases_page

        version = (
            extract_version(str(release_data.get("tag_name") or release_data.get("name") or ""))
            or "latest"
        )
        staging_dir = Path(tempfile.mkdtemp(prefix="snx-rs-install-"))
        try:
            asset_name = Path(urllib.parse.urlparse(pkg_url).path).name or f"snx-rs-{version}{preferred_exts[0]}"
            downloaded = self.update_manager._downloader(pkg_url, staging_dir / asset_name)
            self.update_manager._installer(downloaded, "snx-rs", version)
            return True, version
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)

    async def install_latest_snx_rs(self) -> tuple[bool, str]:
        """Instala a versão mais recente do `snx-rs` (.deb/.rpm oficial) sob consentimento do usuário."""
        return await asyncio.to_thread(self._install_latest_snx_rs_sync)

    @staticmethod
    def _start_snx_rs_service_sync() -> None:
        if not shutil.which("pkexec"):
            raise RuntimeError("pkexec não encontrado. Execute no terminal: sudo systemctl enable --now snx-rs")
        try:
            subprocess.run(
                ["pkexec", "systemctl", "enable", "--now", "snx-rs"],
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            if exc.returncode in (126, 127):
                raise RuntimeError("Autenticação administrativa cancelada pelo usuário.") from exc
            details = (exc.stderr or exc.stdout or str(exc)).strip()
            raise RuntimeError(details or f"Falha ao iniciar serviço (código {exc.returncode}).") from exc

    async def start_snx_rs_service(self) -> None:
        """Habilita e inicia o serviço `systemd` do `snx-rs` via `pkexec`."""
        await asyncio.to_thread(self._start_snx_rs_service_sync)

    def _safe_fetch_json(
        self,
        method: str,
        url: str,
        payload: Optional[dict[str, Any]] = None,
        errors: Optional[list[str]] = None,
    ) -> Any:
        try:
            TrustedReferenceSources.validate_url(url)
            return self._http_client(method, url, payload)
        except Exception as exc:
            if errors is not None:
                errors.append(str(exc))
            return None

    def _check_all_sync(
        self,
        diagnostics: Optional[SystemDiagnostics],
        custom_snxctl_path: Optional[str],
    ) -> SecurityCheckReport:
        errors: list[str] = []
        snx_rs_version = self.detect_installed_snx_rs_version(
            diagnostics=diagnostics,
            custom_snxctl_path=custom_snxctl_path,
        )
        snxlinux_version = extract_version(SNXLINUX_VERSION) or SNXLINUX_VERSION

        snx_rs_status, snx_rs_alerts = self._inspect_github_component(
            component="snx-rs",
            display_name="snx-rs / snxctl",
            owner=TrustedReferenceSources.SNX_RS_OWNER,
            repo=TrustedReferenceSources.SNX_RS_REPO,
            installed_version=snx_rs_version,
            policy=UpdatePolicy.MANAGED_EXTERNAL_UPDATE,
            query_osv=True,
            errors=errors,
        )
        snx_rs_status.backup_info = self.update_manager.get_backup_info("snx-rs")

        snxlinux_status, snxlinux_alerts = self._inspect_github_component(
            component="snxlinux",
            display_name="SNXLinux",
            owner=TrustedReferenceSources.SNXLINUX_OWNER,
            repo=TrustedReferenceSources.SNXLINUX_REPO,
            installed_version=snxlinux_version,
            policy=UpdatePolicy.REPORT_TO_DEVELOPER,
            query_osv=False,
            errors=errors,
        )

        all_alerts = snx_rs_alerts + snxlinux_alerts
        severity_rank = {
            AlertSeverity.CRITICAL: 0,
            AlertSeverity.HIGH: 1,
            AlertSeverity.MEDIUM: 2,
            AlertSeverity.LOW: 3,
            AlertSeverity.UPDATE: 4,
        }
        all_alerts.sort(key=lambda a: (severity_rank.get(a.severity, 9), a.component, a.id))

        return SecurityCheckReport(
            checked_at=datetime.now(timezone.utc),
            components=[snx_rs_status, snxlinux_status],
            alerts=all_alerts,
            error_message="; ".join(errors[:2]) if errors and not all_alerts else None,
        )

    def _pick_release_download_url(self, release_data: dict[str, Any]) -> Optional[str]:
        if shutil.which("dpkg"):
            exts: tuple[str, ...] = (".deb", ".tar.gz", ".zip")
        elif shutil.which("rpm") or shutil.which("dnf"):
            exts = (".rpm", ".tar.gz", ".zip")
        else:
            exts = (".deb", ".rpm", ".tar.gz", ".zip")

        picked = self._pick_package_asset_for_host(release_data, preferred_exts=exts)
        if picked:
            return picked

        assets = release_data.get("assets")
        if not isinstance(assets, list):
            return None
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            dl_url = str(asset.get("browser_download_url") or "")
            if TrustedReferenceSources.is_trusted_url(dl_url):
                return dl_url
        return None

    def _inspect_github_component(
        self,
        *,
        component: str,
        display_name: str,
        owner: str,
        repo: str,
        installed_version: Optional[str],
        policy: UpdatePolicy,
        query_osv: bool,
        errors: list[str],
    ) -> tuple[ComponentSecurityStatus, list[SecurityAlert]]:
        source_label = TrustedReferenceSources.source_label_for(component)
        alerts: list[SecurityAlert] = []
        seen_advisory_keys: set[str] = set()

        latest_version: Optional[str] = None
        release_url = TrustedReferenceSources.github_repo_releases_url(owner, repo)
        release_summary = ""
        release_download_url: Optional[str] = None

        release_data = self._safe_fetch_json(
            "GET",
            TrustedReferenceSources.github_latest_release_url(owner, repo),
            errors=errors,
        )
        if isinstance(release_data, dict):
            latest_version = extract_version(
                str(release_data.get("tag_name") or release_data.get("name") or "")
            )
            html_url = str(release_data.get("html_url") or "")
            if TrustedReferenceSources.is_trusted_url(html_url):
                release_url = html_url
            raw_title = clean_markdown_summary(release_data.get("name"), max_len=120)
            raw_body = clean_markdown_summary(release_data.get("body"), max_len=240)
            release_summary = raw_body or raw_title
            release_download_url = self._pick_release_download_url(release_data)

            if (
                installed_version
                and latest_version
                and compare_versions(latest_version, installed_version) > 0
            ):
                alerts.append(
                    SecurityAlert(
                        id=f"update:{component}:{latest_version}",
                        component=component,
                        kind=AlertKind.UPDATE,
                        severity=AlertSeverity.UPDATE,
                        title=raw_title or f"{display_name} v{latest_version}",
                        summary=release_summary or f"Versão {latest_version} disponível.",
                        source_label=source_label,
                        reference_url=release_url,
                        installed_version=installed_version,
                        latest_version=latest_version,
                        policy=policy,
                        release_download_url=release_download_url,
                    )
                )

        # 2. GitHub Security Advisories (/repos/{owner}/{repo}/security-advisories)
        advisories = self._safe_fetch_json(
            "GET",
            TrustedReferenceSources.github_advisories_url(owner, repo),
            errors=errors,
        )
        if isinstance(advisories, list) and installed_version:
            for adv in advisories:
                if not isinstance(adv, dict):
                    continue
                adv_id = str(adv.get("ghsa_id") or adv.get("cve_id") or adv.get("id") or "").strip()
                if not adv_id:
                    continue

                vulns = adv.get("vulnerabilities")
                affected_match = False
                best_fixed: Optional[str] = None
                if isinstance(vulns, list) and vulns:
                    for v in vulns:
                        if not isinstance(v, dict):
                            continue
                        pkg = v.get("package")
                        if isinstance(pkg, dict):
                            pkg_name = str(pkg.get("name") or "").strip().lower()
                            if pkg_name and pkg_name not in (component.lower(), "snxctl"):
                                continue
                        fixed = extract_fixed_version(v)
                        v_range = (
                            str(v.get("vulnerable_version_range"))
                            if v.get("vulnerable_version_range")
                            else None
                        )
                        if is_version_affected(installed_version, fixed, v_range):
                            affected_match = True
                            if fixed:
                                best_fixed = fixed
                else:
                    # Sem detalhe estruturado por versão; usa fallback se houver range superior
                    best_fixed = extract_fixed_version(adv)
                    affected_match = is_version_affected(installed_version, best_fixed)

                if not affected_match:
                    continue

                seen_advisory_keys.add(adv_id)
                cve = str(adv.get("cve_id") or "").strip()
                if cve:
                    seen_advisory_keys.add(cve)

                ref_url = str(adv.get("html_url") or "")
                if not TrustedReferenceSources.is_trusted_url(ref_url):
                    ref_url = release_url
                title = clean_markdown_summary(
                    adv.get("summary") or adv_id,
                    max_len=140,
                )
                summary = clean_markdown_summary(
                    adv.get("description") or adv.get("summary") or "",
                    max_len=240,
                )
                alerts.append(
                    SecurityAlert(
                        id=adv_id,
                        component=component,
                        kind=AlertKind.VULNERABILITY,
                        severity=_normalize_severity(adv.get("severity")),
                        title=f"{adv_id}: {title}" if title and adv_id not in title else (title or adv_id),
                        summary=summary,
                        source_label=source_label,
                        reference_url=ref_url,
                        installed_version=installed_version,
                        fixed_version=best_fixed,
                        latest_version=latest_version,
                        policy=policy,
                        release_download_url=release_download_url,
                    )
                )

        # 3. OSV.dev (Google) para pacote externo instalado (snx-rs via crates.io)
        if query_osv and installed_version:
            osv_payload = {
                "version": installed_version,
                "package": {"name": component, "ecosystem": "crates.io"},
            }
            osv_data = self._safe_fetch_json(
                "POST",
                TrustedReferenceSources.osv_query_url(),
                payload=osv_payload,
                errors=errors,
            )
            if isinstance(osv_data, dict):
                for vuln in osv_data.get("vulns") or []:
                    if not isinstance(vuln, dict):
                        continue
                    osv_id = str(vuln.get("id") or "").strip()
                    aliases = [str(a).strip() for a in (vuln.get("aliases") or []) if a]
                    if not osv_id or osv_id in seen_advisory_keys or any(
                        a in seen_advisory_keys for a in aliases
                    ):
                        continue

                    osv_fixed = self._extract_osv_fixed_version(vuln)
                    if not is_version_affected(installed_version, osv_fixed):
                        continue

                    seen_advisory_keys.add(osv_id)
                    seen_advisory_keys.update(aliases)

                    ref_url = release_url
                    for ref in vuln.get("references") or []:
                        if isinstance(ref, dict):
                            candidate_url = str(ref.get("url") or "")
                            if TrustedReferenceSources.is_trusted_url(candidate_url):
                                ref_url = candidate_url
                                break

                    title = clean_markdown_summary(
                        vuln.get("summary") or osv_id,
                        max_len=140,
                    )
                    summary = clean_markdown_summary(
                        vuln.get("details") or vuln.get("summary") or "",
                        max_len=240,
                    )
                    alerts.append(
                        SecurityAlert(
                            id=osv_id,
                            component=component,
                            kind=AlertKind.VULNERABILITY,
                            severity=_normalize_severity(
                                vuln.get("database_specific", {}).get("severity")
                                if isinstance(vuln.get("database_specific"), dict)
                                else None
                            ),
                            title=f"{osv_id}: {title}" if title and osv_id not in title else (title or osv_id),
                            summary=summary,
                            source_label=source_label,
                            reference_url=ref_url,
                            installed_version=installed_version,
                            fixed_version=osv_fixed,
                            latest_version=latest_version,
                            policy=policy,
                            release_download_url=release_download_url,
                        )
                    )

        status = ComponentSecurityStatus(
            component=component,
            display_name=display_name,
            installed_version=installed_version,
            latest_version=latest_version,
            source_label=source_label,
            policy=policy,
            release_url=release_url,
            release_summary=release_summary,
        )
        return status, alerts

    @staticmethod
    def _extract_osv_fixed_version(vuln: dict[str, Any]) -> Optional[str]:
        candidates: list[str] = []
        for aff in vuln.get("affected") or []:
            if not isinstance(aff, dict):
                continue
            for rng in aff.get("ranges") or []:
                if not isinstance(rng, dict):
                    continue
                for evt in rng.get("events") or []:
                    if isinstance(evt, dict) and evt.get("fixed"):
                        candidates.append(str(evt["fixed"]))
        if not candidates:
            return None
        parsed = [extract_version(c) for c in candidates]
        valid = [p for p in parsed if p is not None]
        if not valid:
            return None
        best = valid[0]
        for ver in valid[1:]:
            if compare_versions(ver, best) > 0:
                best = ver
        return best

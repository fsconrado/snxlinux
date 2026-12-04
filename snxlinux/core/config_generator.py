"""Gerador seguro de arquivos .conf compatíveis com snx-rs / snxctl 6.7.0+."""

from __future__ import annotations

import ipaddress
import os
import re
from pathlib import Path
from typing import Optional

from snxlinux.core.models import (
    IKEVersion,
    IPsecTransportType,
    TransportMode,
    VPNProfile,
)


def normalize_server_target(server_address: str, port: int = 443) -> str:
    """Normaliza endereço do gateway para `<host>` ou `<host>:<port>` se port != 443."""
    host = server_address.strip()
    for prefix in ("https://", "http://"):
        if host.lower().startswith(prefix):
            host = host[len(prefix) :]
            break
    host = host.split("/", 1)[0].strip()

    if not host:
        return ""

    # Mantém porta explícita apenas se não for 443 e o host ainda não incluir porta.
    if port != 443 and ":" not in host:
        return f"{host}:{port}"
    return host


def normalize_routes(routes: list[str]) -> list[str]:
    """Normaliza rotas adicionais convertendo IPv4 sem máscara em `/32`."""
    normalized: list[str] = []
    seen: set[str] = set()

    for raw_item in routes:
        for token in re.split(r"[,;\s]+", raw_item.strip()):
            entry = token.strip()
            if not entry:
                continue

            if "/" not in entry:
                try:
                    addr = ipaddress.ip_address(entry)
                    suffix = "/32" if isinstance(addr, ipaddress.IPv4Address) else "/128"
                    entry = f"{addr}{suffix}"
                except ValueError:
                    pass

            if entry not in seen:
                seen.add(entry)
                normalized.append(entry)

    return normalized


class SnxConfigGenerator:
    """Gera arquivos `.conf` em `~/.config/snx-rs/snxlinux-<uuid>.conf` com modo 0600."""

    def __init__(self, config_dir: Optional[Path] = None) -> None:
        self.config_dir = config_dir or (Path.home() / ".config" / "snx-rs")

    def config_path_for(self, profile_id: object) -> Path:
        """Retorna o caminho esperado do `.conf` para o UUID do perfil."""
        return self.config_dir / f"snxlinux-{profile_id}.conf"

    def render(self, profile: VPNProfile) -> str:
        """Renderiza o conteúdo do arquivo `.conf` usando apenas chaves oficiais do snx-rs."""
        target = normalize_server_target(profile.server_address, profile.port)
        login_type = (profile.login_type or "").strip() or "vpn"

        lines: list[str] = [
            f"server-name={target}",
        ]

        username = profile.username.strip()
        if username:
            lines.append(f"user-name={username}")

        lines.append(f"login-type={login_type}")

        if profile.certificate_path and profile.certificate_path.strip():
            lines.append("cert-type=pkcs12")
            lines.append(f"cert-path={profile.certificate_path.strip()}")

        if profile.ca_cert_path and profile.ca_cert_path.strip():
            lines.append(f"ca-cert={profile.ca_cert_path.strip()}")

        if profile.ignore_server_cert:
            lines.append("ignore-server-cert=true")

        if profile.transport == TransportMode.SSL:
            lines.append("tunnel-type=ssl")
        elif profile.transport == TransportMode.IPSEC:
            lines.append("tunnel-type=ipsec")

        if profile.ike_version == IKEVersion.V2:
            lines.append("ike-version=2")
        elif profile.ike_version == IKEVersion.V1:
            lines.append("ike-version=1")

        if profile.ipsec_transport_type != IPsecTransportType.AUTO:
            lines.append(f"transport-type={profile.ipsec_transport_type.value}")

        if profile.mtu is not None and profile.mtu > 0:
            lines.append(f"mtu={profile.mtu}")

        routes = normalize_routes(profile.additional_routes)
        if routes:
            lines.append(f"add-routes={','.join(routes)}")

        if profile.set_routing_domains:
            lines.append("set-routing-domains=true")

        if profile.default_route:
            lines.append("default-route=true")

        if profile.disable_ipv6:
            lines.append("disable-ipv6=true")

        if profile.ike_persist:
            lines.append("ike-persist=true")

        lines.append("log-level=info")
        return "\n".join(lines) + "\n"

    def generate(self, profile: VPNProfile) -> Path:
        """Escreve o `.conf` no disco aplicando permissão POSIX estrita `0600`."""
        self.config_dir.mkdir(parents=True, exist_ok=True)
        path = self.config_path_for(profile.id)
        content = self.render(profile)

        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, content.encode("utf-8"))
        finally:
            os.close(fd)

        os.chmod(path, 0o600)
        return path

    def delete_for(self, profile_id: object) -> None:
        """Remove o arquivo `.conf` associado a um perfil se existir."""
        path = self.config_path_for(profile_id)
        if path.exists():
            path.unlink()

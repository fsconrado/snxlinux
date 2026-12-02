"""Inspeção de interfaces de túnel Linux e health-check TCP leve."""

from __future__ import annotations

import asyncio
import fcntl
import socket
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import psutil

TUNNEL_PREFIXES: tuple[str, ...] = ("snx", "tun", "tunsnx", "utun", "xfrm")
_IFF_UP = 0x1
_SIOCGIFADDR = 0x8915


@dataclass(frozen=True)
class TunnelInterfaceInfo:
    """Informações de uma interface de túnel no kernel Linux."""

    name: str
    is_up: bool
    ip_addresses: list[str] = field(default_factory=list)


def _is_tunnel_name(name: str) -> bool:
    lowered = name.lower()
    return any(lowered.startswith(prefix) for prefix in TUNNEL_PREFIXES)


def _sysfs_is_up(iface: str) -> Optional[bool]:
    flags_path = Path("/sys/class/net") / iface / "flags"
    try:
        raw = flags_path.read_text(encoding="utf-8").strip()
        flags = int(raw, 16)
        return bool(flags & _IFF_UP)
    except (OSError, ValueError):
        return None


def _ioctl_ipv4(iface: str) -> Optional[str]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            ifreq = struct.pack("256s", iface.encode("utf-8")[:15])
            res = fcntl.ioctl(sock.fileno(), _SIOCGIFADDR, ifreq)
            return socket.inet_ntoa(res[20:24])
    except OSError:
        return None


class NetworkInterfaceInspector:
    """Inspeciona interfaces de túnel Linux via psutil + /sys/class/net + socket/fcntl."""

    def list_tunnel_interfaces(
        self,
        extra_names: Optional[set[str]] = None,
    ) -> list[TunnelInterfaceInfo]:
        """Retorna todas as interfaces `snx*`, `tun*`, `tunsnx*`, `utun*`, `xfrm*` do sistema."""
        extra = {n for n in (extra_names or set()) if n}
        psutil_addrs: dict[str, list[str]] = {}
        psutil_up: dict[str, bool] = {}

        def _include(name: str) -> bool:
            return _is_tunnel_name(name) or name in extra

        try:
            all_addrs = psutil.net_if_addrs()
            all_stats = psutil.net_if_stats()
            for name, addrs in all_addrs.items():
                if not _include(name):
                    continue
                ips: list[str] = []
                for addr in addrs:
                    if addr.family in (socket.AF_INET, socket.AF_INET6):
                        ip = addr.address.split("%", 1)[0]
                        if ip and ip not in ips:
                            ips.append(ip)
                psutil_addrs[name] = ips
            for name, stat in all_stats.items():
                if _include(name):
                    psutil_up[name] = bool(stat.isup)
        except Exception:
            pass

        sysfs_names: set[str] = set()
        net_dir = Path("/sys/class/net")
        if net_dir.is_dir():
            try:
                for entry in net_dir.iterdir():
                    if _include(entry.name):
                        sysfs_names.add(entry.name)
            except OSError:
                pass

        names = sorted(set(psutil_addrs.keys()) | set(psutil_up.keys()) | sysfs_names)
        result: list[TunnelInterfaceInfo] = []

        for name in names:
            sys_up = _sysfs_is_up(name)
            is_up = sys_up if sys_up is not None else psutil_up.get(name, False)

            ips = list(psutil_addrs.get(name, []))
            if not ips:
                ioctl_ip = _ioctl_ipv4(name)
                if ioctl_ip:
                    ips.append(ioctl_ip)

            result.append(TunnelInterfaceInfo(name=name, is_up=is_up, ip_addresses=ips))

        return result

    def find_active_tunnel(
        self,
        preferred_name: Optional[str] = None,
    ) -> Optional[TunnelInterfaceInfo]:
        """Retorna interface de túnel UP com ao menos um IP ativo."""
        extra = {preferred_name} if preferred_name else None
        interfaces = self.list_tunnel_interfaces(extra_names=extra)
        active = [iface for iface in interfaces if iface.is_up and iface.ip_addresses]
        if not active:
            return None

        if preferred_name:
            for iface in active:
                if iface.name == preferred_name:
                    return iface

        return active[0]


async def tcp_health_check(host: str, port: int, timeout: float = 3.0) -> Optional[float]:
    """Executa conexão TCP leve com timeout e retorna latência em ms (ou None se falhar)."""
    target = host.strip()
    if not target:
        return None

    start = time.perf_counter()
    writer: Optional[asyncio.StreamWriter] = None
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(target, port),
            timeout=timeout,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return round(elapsed_ms, 1)
    except (OSError, asyncio.TimeoutError, ValueError):
        return None
    finally:
        if writer is not None:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=0.5)
            except Exception:
                pass

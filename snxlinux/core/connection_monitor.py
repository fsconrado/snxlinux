"""Monitoramento periódico em 3 camadas da sessão VPN ativa."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional

from snxlinux.core.backend import VPNBackendProtocol
from snxlinux.core.models import ActiveSessionInfo, VPNProfile
from snxlinux.core.network_inspector import NetworkInterfaceInspector, tcp_health_check


class ConnectionMonitor:
    """Executa verificações periódicas em 3 camadas (Daemon, Kernel, TCP)."""

    def __init__(
        self,
        backend: VPNBackendProtocol,
        network_inspector: NetworkInterfaceInspector,
        interval_seconds: int = 5,
        tcp_checker: Callable[[str, int, float], Awaitable[Optional[float]]] = tcp_health_check,
        on_healthy: Optional[Callable[[ActiveSessionInfo], Awaitable[None]]] = None,
        on_degraded: Optional[Callable[[ActiveSessionInfo, str], Awaitable[None]]] = None,
        on_dropped: Optional[Callable[[str], Awaitable[None]]] = None,
    ) -> None:
        self._backend = backend
        self._network_inspector = network_inspector
        self._interval_seconds = max(3, int(interval_seconds))
        self._tcp_checker = tcp_checker
        self._on_healthy = on_healthy
        self._on_degraded = on_degraded
        self._on_dropped = on_dropped

        self._task: Optional[asyncio.Task[None]] = None
        self._wakeup_event = asyncio.Event()
        self._running = False
        self._profile: Optional[VPNProfile] = None
        self._session: Optional[ActiveSessionInfo] = None

    def set_interval(self, interval_seconds: int) -> None:
        """Atualiza o intervalo entre verificações."""
        self._interval_seconds = max(3, int(interval_seconds))
        self._wakeup_event.set()

    def set_backend(self, backend: VPNBackendProtocol) -> None:
        """Atualiza referência do backend (ex: troca entre Real e Mock)."""
        self._backend = backend

    def start(self, profile: VPNProfile, session: ActiveSessionInfo) -> None:
        """Inicia monitoramento contínuo para a sessão ativa."""
        self.stop()
        self._profile = profile
        self._session = session
        self._running = True
        self._wakeup_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="snxlinux-connection-monitor")

    def update_context(self, profile: VPNProfile, session: ActiveSessionInfo) -> None:
        """Atualiza perfil ou sessão monitorada sem reiniciar a task."""
        self._profile = profile
        self._session = session

    def stop(self) -> None:
        """Interrompe a task de monitoramento."""
        self._running = False
        self._wakeup_event.set()
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None

    def trigger_immediate_check(self) -> None:
        """Solicita verificação imediata (ex: após wakeup ou troca de rede D-Bus)."""
        self._wakeup_event.set()

    async def check_once(
        self,
        profile: VPNProfile,
        session: ActiveSessionInfo,
    ) -> None:
        """Executa uma rodada completa de verificação nas 3 camadas."""
        # Camada 1 (Daemon): snxctl -c <conf> status
        daemon_status = await self._backend.status()
        if not daemon_status.is_connected:
            if self._on_dropped:
                await self._on_dropped("O daemon snx-rs informou que o túnel foi encerrado.")
            return

        assigned_ip = daemon_status.assigned_ip or session.assigned_ip
        interface_name = daemon_status.interface_name or session.interface_name

        # Camada 2 (Kernel Linux): verifica interface UP com IP ativo (ignorado em modo mock)
        if not self._backend.is_mock:
            iface_info = self._network_inspector.find_active_tunnel(interface_name)
            if iface_info is None:
                if self._on_dropped:
                    await self._on_dropped(
                        "Interface de túnel Linux (tun/tunsnx/utun/xfrm) caiu ou está sem IP."
                    )
                return
            interface_name = iface_info.name
            if not assigned_ip and iface_info.ip_addresses:
                assigned_ip = iface_info.ip_addresses[0]

        now = datetime.now(timezone.utc)
        latency_ms: Optional[float] = None

        # Camada 3 (Health-Check TCP opcional)
        hc_host = (profile.health_check_host or "").strip()
        if hc_host:
            latency_ms = await self._tcp_checker(hc_host, profile.health_check_port, 3.0)
            updated_session = ActiveSessionInfo(
                profile_id=session.profile_id,
                profile_name=profile.name,
                gateway_address=session.gateway_address,
                assigned_ip=assigned_ip,
                interface_name=interface_name,
                connected_at=session.connected_at,
                last_health_check_at=now,
                latency_ms=latency_ms,
            )
            self._session = updated_session

            if latency_ms is None:
                if self._on_degraded:
                    await self._on_degraded(
                        updated_session,
                        "Túnel ativo, mas host interno inacessível",
                    )
                return
        else:
            updated_session = ActiveSessionInfo(
                profile_id=session.profile_id,
                profile_name=profile.name,
                gateway_address=session.gateway_address,
                assigned_ip=assigned_ip,
                interface_name=interface_name,
                connected_at=session.connected_at,
                last_health_check_at=now,
                latency_ms=session.latency_ms,
            )
            self._session = updated_session

        if self._on_healthy:
            await self._on_healthy(updated_session)

    async def _run_loop(self) -> None:
        try:
            while self._running:
                self._wakeup_event.clear()
                try:
                    await asyncio.wait_for(
                        self._wakeup_event.wait(),
                        timeout=float(self._interval_seconds),
                    )
                except asyncio.TimeoutError:
                    pass

                if not self._running:
                    break

                if self._profile is not None and self._session is not None:
                    await self.check_once(self._profile, self._session)
        except asyncio.CancelledError:
            return

"""Monitoramento de eventos de suspensão/retorno e troca de rede via D-Bus."""

from __future__ import annotations

from typing import Callable, Optional


class SystemEventWatcher:
    """Observa `org.freedesktop.login1` e `NetworkManager` via QtDBus com fallback seguro."""

    def __init__(
        self,
        on_sleep: Optional[Callable[[], None]] = None,
        on_wake: Optional[Callable[[], None]] = None,
        on_network_changed: Optional[Callable[[int], None]] = None,
    ) -> None:
        self._on_sleep = on_sleep
        self._on_wake = on_wake
        self._on_network_changed = on_network_changed
        self.available = False
        self.status_message = "D-Bus não inicializado"
        self._receiver: object = None
        self._bus: object = None

    def start(self) -> bool:
        """Tenta registrar listeners D-Bus no barramento de sistema; nunca levanta exceção."""
        try:
            from PySide6.QtCore import QCoreApplication, QObject, Slot
            from PySide6.QtDBus import QDBusConnection
        except ImportError:
            self.available = False
            self.status_message = "QtDBus indisponível; monitoramento D-Bus desativado"
            return False

        if QCoreApplication.instance() is None:
            self.available = False
            self.status_message = "Sem QCoreApplication ativo para sinais QtDBus"
            return False

        bus = QDBusConnection.systemBus()
        if not bus.isConnected():
            self.available = False
            self.status_message = "Barramento D-Bus do sistema indisponível"
            return False

        watcher = self

        class _DBusSignalReceiver(QObject):
            @Slot(bool)
            def handle_prepare_for_sleep(self, sleeping: bool) -> None:
                if sleeping:
                    if watcher._on_sleep:
                        watcher._on_sleep()
                else:
                    if watcher._on_wake:
                        watcher._on_wake()

            @Slot("uint")
            def handle_nm_state_changed(self, state: int) -> None:
                if watcher._on_network_changed:
                    watcher._on_network_changed(int(state))

        receiver = _DBusSignalReceiver(QCoreApplication.instance())

        login1_ok = bus.connect(
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "PrepareForSleep",
            receiver,
            "1handle_prepare_for_sleep(bool)",
        )
        nm_ok = bus.connect(
            "org.freedesktop.NetworkManager",
            "/org/freedesktop/NetworkManager",
            "org.freedesktop.NetworkManager",
            "StateChanged",
            receiver,
            "1handle_nm_state_changed(uint)",
        )

        self._bus = bus
        self._receiver = receiver
        self.available = bool(login1_ok or nm_ok)
        if self.available:
            parts = []
            if login1_ok:
                parts.append("login1")
            if nm_ok:
                parts.append("NetworkManager")
            self.status_message = f"D-Bus ativo ({', '.join(parts)})"
        else:
            self.status_message = "Serviços login1/NetworkManager não responderam no D-Bus"
        return self.available

    def stop(self) -> None:
        """Remove assinaturas D-Bus registradas."""
        if self._bus is not None and self._receiver is not None:
            try:
                self._bus.disconnect(  # type: ignore[attr-defined]
                    "org.freedesktop.login1",
                    "/org/freedesktop/login1",
                    "org.freedesktop.login1.Manager",
                    "PrepareForSleep",
                    self._receiver,
                    "1handle_prepare_for_sleep(bool)",
                )
                self._bus.disconnect(  # type: ignore[attr-defined]
                    "org.freedesktop.NetworkManager",
                    "/org/freedesktop/NetworkManager",
                    "org.freedesktop.NetworkManager",
                    "StateChanged",
                    self._receiver,
                    "1handle_nm_state_changed(uint)",
                )
            except Exception:
                pass
        self._receiver = None
        self._bus = None
        self.available = False

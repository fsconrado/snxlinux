"""Ponte thread-safe entre `asyncio` (Core) e o loop de eventos do PySide6 (UI)."""

from __future__ import annotations

import asyncio
import concurrent.futures
import sys
import threading
import traceback
from typing import Any, Coroutine, TypeVar

from PySide6.QtCore import QObject, Signal

from snxlinux.core.models import (
    AppSettings,
    ConnectionState,
    LogEntry,
    SystemDiagnostics,
)
from snxlinux.core.vpn_store import VPNStore

T = TypeVar("T")


class AsyncLoopRunner:
    """Executa um `asyncio` event loop dedicado em thread background."""

    def __init__(self) -> None:
        self._ready = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread = threading.Thread(
            target=self._thread_main,
            name="snxlinux-asyncio-loop",
            daemon=True,
        )
        self._thread.start()
        self._ready.wait(timeout=5.0)

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        assert self._loop is not None
        return self._loop

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

    def submit(self, coro: Coroutine[Any, Any, T]) -> concurrent.futures.Future[T]:
        """Agenda uma corrotina no loop asyncio e retorna um Future thread-safe."""
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        future.add_done_callback(self._log_unhandled_exception)
        return future

    @staticmethod
    def _log_unhandled_exception(future: concurrent.futures.Future[Any]) -> None:
        if future.cancelled():
            return
        exc = future.exception()
        if exc is not None:
            traceback.print_exception(type(exc), exc, exc.__traceback__, file=sys.stderr)

    def shutdown(self, timeout: float = 5.0) -> None:
        """Encerra o loop asyncio e aguarda a thread terminar."""
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=timeout)


class QtStoreBridge(QObject):
    """Encaminha eventos do `VPNStore` (qualquer thread) para sinais Qt na UI thread."""

    state_changed = Signal(object)
    profiles_changed = Signal(object)
    log_added = Signal(object)
    logs_cleared = Signal()
    settings_changed = Signal(object)
    diagnostics_changed = Signal(object)
    security_changed = Signal(object)
    notification_requested = Signal(str, str)

    def __init__(self, store: VPNStore, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._store.add_listener(self._on_store_event)

    def detach(self) -> None:
        self._store.remove_listener(self._on_store_event)

    def _on_store_event(self, event: str, payload: Any) -> None:
        if event == "state_changed":
            assert isinstance(payload, ConnectionState)
            self.state_changed.emit(payload)
        elif event == "profiles_changed":
            self.profiles_changed.emit(payload)
        elif event == "log_added":
            assert isinstance(payload, LogEntry)
            self.log_added.emit(payload)
        elif event == "logs_cleared":
            self.logs_cleared.emit()
        elif event == "settings_changed":
            assert isinstance(payload, AppSettings)
            self.settings_changed.emit(payload)
        elif event == "diagnostics_changed":
            assert isinstance(payload, SystemDiagnostics)
            self.diagnostics_changed.emit(payload)
        elif event == "security_changed":
            self.security_changed.emit(payload)
        elif event == "notification_requested":
            title, message = payload
            self.notification_requested.emit(str(title), str(message))

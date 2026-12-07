"""Guarda de instância única usando QLocalServer/QLocalSocket por usuário."""

from __future__ import annotations

import os
from typing import Callable, Optional

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstanceGuard(QObject):
    """Garante apenas uma instância gráfica ativa por usuário Linux."""

    def __init__(
        self,
        server_name: Optional[str] = None,
        on_activate: Optional[Callable[[], None]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._server_name = server_name or f"snxlinux-instance-{os.getuid()}"
        self._on_activate = on_activate
        self._server: Optional[QLocalServer] = None

    @property
    def server_name(self) -> str:
        return self._server_name

    def set_activate_callback(self, callback: Callable[[], None]) -> None:
        self._on_activate = callback

    def acquire(self) -> bool:
        """Tenta assumir o papel de instância principal; caso já exista, sinaliza e retorna False."""
        probe = QLocalSocket()
        probe.connectToServer(self._server_name)
        if probe.waitForConnected(250):
            probe.write(b"SHOW\n")
            probe.flush()
            probe.waitForBytesWritten(150)
            probe.disconnectFromServer()
            return False
        probe.abort()

        QLocalServer.removeServer(self._server_name)

        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        server.newConnection.connect(self._handle_new_connection)

        if not server.listen(self._server_name):
            QLocalServer.removeServer(self._server_name)
            if not server.listen(self._server_name):
                server.deleteLater()
                return True

        self._server = server
        return True

    def _handle_new_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            client = self._server.nextPendingConnection()
            if client is not None:
                client.waitForReadyRead(100)
                client.readAll()
                client.disconnectFromServer()
                client.deleteLater()
        if self._on_activate is not None:
            self._on_activate()

    def release(self) -> None:
        """Fecha o servidor local e remove o socket ao encerrar o app."""
        if self._server is not None:
            self._server.close()
            self._server.deleteLater()
            self._server = None
        QLocalServer.removeServer(self._server_name)

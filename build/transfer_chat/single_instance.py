from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

APP_KEY = "transfer-hub-chat-single-instance"


class SingleInstance(QObject):
    """Ensure only one process runs; secondary instances ask the primary to raise."""

    raise_requested = pyqtSignal()

    def __init__(self, key: str = APP_KEY, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._key = key
        self._server: QLocalServer | None = None

    def ensure_primary(self) -> bool:
        """Return True if this process is the primary instance."""
        probe = QLocalSocket(self)
        probe.connectToServer(self._key)
        if probe.waitForConnected(150):
            probe.write(b"raise\n")
            probe.waitForBytesWritten(150)
            probe.flush()
            probe.disconnectFromServer()
            if probe.state() != QLocalSocket.LocalSocketState.UnconnectedState:
                probe.waitForDisconnected(150)
            return False

        QLocalServer.removeServer(self._key)
        server = QLocalServer(self)
        if not server.listen(self._key):
            # Stale socket; retry once.
            QLocalServer.removeServer(self._key)
            if not server.listen(self._key):
                return True  # degrade: allow start rather than block forever
        server.newConnection.connect(self._on_new_connection)
        self._server = server
        return True

    def _on_new_connection(self) -> None:
        if not self._server:
            return
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock is None:
                continue
            sock.readyRead.connect(lambda s=sock: self._read_client(s))
            # Even without payload, treat connect as a raise request.
            self.raise_requested.emit()

    def _read_client(self, sock: QLocalSocket) -> None:
        _ = bytes(sock.readAll())
        self.raise_requested.emit()
        sock.disconnectFromServer()
        sock.deleteLater()

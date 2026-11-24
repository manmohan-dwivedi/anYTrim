"""One running copy of anYTrim, and a civil way to ask for a second window.

Double-clicking the shortcut three times used to start three independent
copies of the app. Each had its own download queue, its own settings object
and its own in-memory copy of the history file — so the last one to close
overwrote whatever the others had recorded. Nothing warned about it, and it
is an easy thing to do by accident on a slow first launch, when the window
takes a moment to appear and clicking again feels like the fix.

So the first copy to start claims a named local socket. A later copy finds
that socket already answered, posts "someone tried to start me" down it,
and exits straight away. The copy that is already running decides what to
do: come to the front, or open a second window if that is what was wanted.

**Deciding in the running copy rather than in the new process is the whole
point.** Five impatient double-clicks produce five short-lived processes,
and five separate dialogs would be worse than the problem they warn about.
Arriving as five messages to one window instead, they become one question
and four that are ignored.

This module knows nothing about windows. It only carries the message; see
``MainWindow.on_second_launch`` for what happens when one lands.
"""

from __future__ import annotations

import getpass
import hashlib

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

#: Sent by a second copy, and checked by the first, so that an unrelated
#: process holding a similarly named pipe cannot make windows appear.
_HELLO = b"anYTrim:activate"

#: Sent back, so the second copy knows the message was taken out of the
#: pipe and may safely exit. Without this handshake the second process
#: exits, Windows tears the pipe down, and the message dies in a buffer
#: nobody got around to reading — which looks exactly like a shortcut that
#: does nothing. This was measured, not imagined.
_ACK = b"anYTrim:got-it"

#: Half a second is long for a local named pipe — a live copy answers in
#: single-digit milliseconds. It is short enough that if nothing is
#: listening, the user does not notice the wait before their window opens.
_TIMEOUT_MS = 500

#: Longer, because this one is waited on only when a copy *is* known to be
#: running. Someone has just double-clicked a shortcut; a moment's patience
#: beats dropping the click on the floor because the other copy was busy.
_ACK_TIMEOUT_MS = 1500


def socket_name() -> str:
    """A pipe name unique to this application and this user.

    Windows named pipes share one namespace across every logged-in session
    on the machine. Leaving the user out of the name would let one
    account's running copy swallow another account's launch — and then
    raise a window on a desktop nobody is looking at. Hashing keeps
    characters that are illegal in a pipe name out of it.
    """
    try:
        who = getpass.getuser()
    except Exception:                                    # noqa: BLE001
        who = "unknown"
    digest = hashlib.sha256(who.encode("utf-8", "replace")).hexdigest()
    return f"anYTrim-{digest[:16]}"


class SingleInstance(QObject):
    """Claims the app for the first copy; relays later launches to it."""

    #: Emitted in the *running* copy when another copy was started.
    activation_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.name = socket_name()
        self._server: QLocalServer | None = None

    # ------------------------------------------------------ starting up
    def claim(self) -> bool:
        """True when this copy may open a window.

        False means another copy answered the socket, and the caller should
        hand the launch over with :meth:`hand_over` and exit.
        """
        probe = QLocalSocket()
        probe.connectToServer(self.name)
        if probe.waitForConnected(_TIMEOUT_MS):
            probe.abort()
            return False

        # A copy killed outright — Task Manager, a crash, a power cut —
        # can leave its socket name behind. Nothing answered the probe
        # above, so any socket still registered under this name is dead
        # and clearing it is safe.
        QLocalServer.removeServer(self.name)

        server = QLocalServer(self)
        if not server.listen(self.name):
            # Could neither connect to it nor claim it. Starting anyway is
            # the lesser evil: the user gets the old behaviour, which is a
            # second window, rather than an app that refuses to open.
            return True

        server.newConnection.connect(self._accept)
        self._server = server
        return True

    def hand_over(self) -> bool:
        """Tell the running copy that someone launched us, and wait for it
        to confirm that it has the message.

        The waiting is the point. This process is about to exit, and an
        exiting process takes its end of the pipe with it — including
        anything the other side had not read yet.

        Returns False if the handover could not be confirmed. The caller
        should still exit: a lost launch looks like a shortcut that did
        nothing, which is poor, but two copies fighting over one history
        file is worse.
        """
        sock = QLocalSocket()
        sock.connectToServer(self.name)
        if not sock.waitForConnected(_TIMEOUT_MS):
            return False
        sock.write(_HELLO)
        sock.flush()
        # A modal dialog in the running copy does not stop this arriving:
        # exec() spins a nested event loop, so its sockets stay serviced.
        got = sock.waitForReadyRead(_ACK_TIMEOUT_MS)
        confirmed = got and bytes(sock.readAll().data()).strip() == _ACK
        sock.disconnectFromServer()
        return bool(confirmed)

    # --------------------------------------------- inside the running copy
    def _accept(self) -> None:
        if not self._server:
            return
        sock = self._server.nextPendingConnection()
        if not sock:
            return
        sock.readyRead.connect(lambda s=sock: self._read(s))
        sock.disconnected.connect(sock.deleteLater)
        # The sender writes and hangs up in one breath, so the message is
        # often already sitting in the buffer by the time this connection
        # is accepted -- and on a socket that has already closed, readyRead
        # will not fire again. Look now as well as later.
        if sock.bytesAvailable():
            self._read(sock)

    def _read(self, sock: QLocalSocket) -> None:
        if bytes(sock.readAll().data()).strip() != _HELLO:
            sock.disconnectFromServer()
            return
        sock.write(_ACK)
        sock.flush()
        sock.disconnectFromServer()
        # Announce it through the event loop rather than from inside this
        # socket callback. What reacts to it opens a modal dialog, and that
        # would run a nested event loop here, in the middle of tearing this
        # connection down -- with this socket already queued for deletion.
        QTimer.singleShot(0, self.activation_requested.emit)

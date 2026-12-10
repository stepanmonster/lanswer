"""One client connection: reader thread, framing, and serialized sends.

A dedicated reader thread decodes newline-delimited JSON and hands each
message to ``on_message``. Sends are serialized with a lock because the game
loop and heartbeat thread may both write to the same socket.

``close()`` is idempotent and calls ``on_disconnect`` exactly once, so the
server can remove a player regardless of whether the peer closed, a send
failed, or shutdown initiated the close.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from collections.abc import Callable
from typing import Any

from common.config import SEND_TIMEOUT
from common.protocol import (
    LineFramer,
    OversizedFrameError,
    ProtocolError,
    send_message,
)

LOGGER = logging.getLogger(__name__)

RECV_CHUNK_BYTES = 4096
CLOSE_JOIN_SECONDS = 2.0

Message = dict[str, Any]
MessageHandler = Callable[["ClientConnection", Message], None]
DisconnectHandler = Callable[["ClientConnection"], None]


class ClientConnection:
    """Wrap one accepted socket with a reader thread and a send lock."""

    def __init__(
        self,
        sock: socket.socket,
        address: tuple[str, int],
        *,
        on_message: MessageHandler,
        on_disconnect: DisconnectHandler,
        send_timeout: float = SEND_TIMEOUT,
    ) -> None:
        self._sock = sock
        self.address = address
        self._on_message = on_message
        self._on_disconnect = on_disconnect
        self._framer = LineFramer()
        self._send_lock = threading.Lock()
        self._close_lock = threading.Lock()
        self._closed = threading.Event()
        self._reader_thread: threading.Thread | None = None
        self._last_activity = time.monotonic()
        self._sock.settimeout(send_timeout)

    @property
    def is_closed(self) -> bool:
        """True once ``close()`` has started."""
        return self._closed.is_set()

    @property
    def last_activity(self) -> float:
        """Monotonic time of the last bytes received from the peer."""
        return self._last_activity

    def mark_alive(self) -> None:
        """Record inbound activity for heartbeat liveness checks."""
        self._last_activity = time.monotonic()

    def start(self) -> None:
        """Start the reader thread."""
        self._reader_thread = threading.Thread(
            target=self._read_loop,
            name=f"client-{self.address[0]}:{self.address[1]}",
            daemon=True,
        )
        self._reader_thread.start()

    def send(self, message: Message) -> bool:
        """Write one message; return ``False`` when the peer is gone.

        ``ProtocolError`` (a bug in message construction) is not swallowed.
        Socket failures close the connection and notify the server once.
        """
        if self._closed.is_set():
            return False
        try:
            with self._send_lock:
                if self._closed.is_set():
                    return False
                send_message(self._sock, message)
            return True
        except OSError as exc:
            LOGGER.info("Send to %s failed: %s", self.address, exc)
            self.close()
            return False

    def close(self) -> None:
        """Close the socket and notify the server exactly once."""
        with self._close_lock:
            if self._closed.is_set():
                return
            self._closed.set()

        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass

        thread = self._reader_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=CLOSE_JOIN_SECONDS)

        try:
            self._on_disconnect(self)
        except Exception:
            LOGGER.exception("Disconnect handler failed for %s", self.address)

    def _read_loop(self) -> None:
        try:
            while not self._closed.is_set():
                try:
                    chunk = self._sock.recv(RECV_CHUNK_BYTES)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not chunk:
                    break

                self.mark_alive()
                close_after_dispatch = False
                try:
                    messages = self._framer.feed(chunk)
                except OversizedFrameError as exc:
                    LOGGER.warning(
                        "Oversized frame from %s: %s", self.address, exc
                    )
                    messages = exc.decoded_messages
                    close_after_dispatch = True
                except ProtocolError as exc:
                    LOGGER.warning("Malformed frame from %s: %s", self.address, exc)
                    messages = exc.decoded_messages

                for message in messages:
                    if self._closed.is_set():
                        break
                    try:
                        self._on_message(self, message)
                    except Exception:
                        LOGGER.exception(
                            "Message handler failed for %s", self.address
                        )
                if close_after_dispatch:
                    break
        finally:
            self.close()

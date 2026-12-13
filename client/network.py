"""Client-side TCP transport, framing, and thread-safe event bridge.

The UI layer (``client.ui``) calls methods on ``ClientNetwork`` and polls
``events`` from the Tkinter main thread. All socket calls, framing, heartbeats,
and background threads stay confined to this module; ``tkinter`` and ``server``
are never imported here.
"""

from __future__ import annotations

import logging
import queue
import socket
import threading
import time
from typing import Any

from common import messages
from common.config import CLIENT_LIVENESS_TIMEOUT, SEND_TIMEOUT
from common.protocol import LineFramer, ProtocolError, send_message

LOGGER = logging.getLogger(__name__)

DISCONNECTED = "disconnected"

validate_nickname = messages.nickname_error

RECV_CHUNK_BYTES = 4096
MAX_RECV_POLL_SECONDS = 0.5
THREAD_JOIN_SECONDS = 2.0
_STOP_SENTINEL = object()


class ClientNetwork:
    """Manage one TCP connection with background receiver and sender threads."""

    def __init__(
        self,
        *,
        connect_timeout: float = SEND_TIMEOUT,
        send_timeout: float = SEND_TIMEOUT,
        liveness_timeout: float = CLIENT_LIVENESS_TIMEOUT,
    ) -> None:
        self._connect_timeout = connect_timeout
        self._send_timeout = send_timeout
        self._liveness_timeout = liveness_timeout

        self.events: queue.Queue[dict[str, Any]] = queue.Queue()
        self._outbound: queue.Queue[dict[str, Any] | object] = queue.Queue()
        self._framer = LineFramer()

        self._lifecycle_lock = threading.Lock()
        self._close_lock = threading.Lock()
        self._stop = threading.Event()
        self._expected_close = False
        self._disconnect_emitted = False

        self._sock: socket.socket | None = None
        self._receiver_thread: threading.Thread | None = None
        self._sender_thread: threading.Thread | None = None
        self._last_activity = 0.0

    @property
    def is_connected(self) -> bool:
        """True when a socket is open and shutdown has not started."""
        return self._sock is not None and not self._stop.is_set()

    def connect(
        self,
        host: str,
        port: int,
        nickname: str,
        *,
        initial_message: dict[str, Any] | None = None,
    ) -> None:
        """Connect to ``host:port`` on a background thread and send ``join``.

        Socket errors never escape this call; failures are delivered on
        ``events`` as ``{"type": "disconnected", "reason": ...}``.
        """
        with self._lifecycle_lock:
            self.close()
            self._reset_session_state()

            first_payload = (
                initial_message
                if initial_message is not None
                else {"type": messages.JOIN, "nickname": nickname}
            )
            self._outbound.put(first_payload)

            self._receiver_thread = threading.Thread(
                target=self._connect_and_receive,
                args=(host, port),
                name="lanswer-client-recv",
                daemon=True,
            )
            self._receiver_thread.start()

    def connect_display(self, host: str, port: int) -> None:
        """Connect to ``host:port`` as a read-only host display."""
        self.connect(
            host,
            port,
            "",
            initial_message={"type": messages.DISPLAY_JOIN},
        )

    def send(self, message: dict[str, Any]) -> None:
        """Queue an outbound message for the sender thread."""
        if not self._stop.is_set():
            self._outbound.put(message)

    def send_answer(self, question_index: int, choice: int) -> None:
        """Queue a player answer for the current question."""
        self.send(
            {
                "type": messages.ANSWER,
                "question_index": question_index,
                "choice": choice,
            }
        )

    def start_game(self) -> None:
        """Ask the server to start the game (host display only)."""
        self.send({"type": messages.START_GAME})

    def terminate_game(self) -> None:
        """Ask the server to terminate the active game (host display only)."""
        self.send({"type": messages.TERMINATE_GAME})

    def poll_events(self) -> list[dict[str, Any]]:
        """Drain and return all pending inbound events without blocking."""
        drained: list[dict[str, Any]] = []
        while True:
            try:
                drained.append(self.events.get_nowait())
            except queue.Empty:
                return drained

    def close(self) -> None:
        """Close the connection and join worker threads idempotently."""
        self._close_internal(reason=None, emit_event=False)

    def _reset_session_state(self) -> None:
        self._stop.clear()
        self._expected_close = False
        self._disconnect_emitted = False
        self._framer.reset()
        self._drain_queue(self.events)
        self._drain_queue(self._outbound)

    @staticmethod
    def _drain_queue(target: queue.Queue[Any]) -> None:
        while True:
            try:
                target.get_nowait()
            except queue.Empty:
                return

    def _connect_and_receive(self, host: str, port: int) -> None:
        try:
            # Bounded connect timeout prevents UI hangs on unreachable LAN hosts.
            sock = socket.create_connection(
                (host, port),
                timeout=self._connect_timeout,
            )
            poll_interval = min(
                MAX_RECV_POLL_SECONDS,
                max(0.05, self._liveness_timeout / 3.0),
            )
            sock.settimeout(poll_interval)
        except OSError as exc:
            self._close_internal(
                reason=f"Could not connect to {host}:{port}: {exc}",
                emit_event=True,
            )
            return

        if self._stop.is_set():
            self._safe_close_socket(sock)
            return

        self._sock = sock
        self._last_activity = time.monotonic()

        sender = threading.Thread(
            target=self._send_loop,
            args=(sock,),
            name="lanswer-client-send",
            daemon=True,
        )
        self._sender_thread = sender
        sender.start()

        self._receive_loop(sock)

    def _receive_loop(self, sock: socket.socket) -> None:
        reason = "Disconnected from server"
        try:
            while not self._stop.is_set():
                try:
                    chunk = sock.recv(RECV_CHUNK_BYTES)
                except socket.timeout:
                    if time.monotonic() - self._last_activity > self._liveness_timeout:
                        reason = "Connection lost (server timed out)"
                        break
                    continue
                except OSError as exc:
                    reason = f"Connection error: {exc}"
                    break

                if not chunk:
                    reason = "Server closed the connection"
                    break

                self._last_activity = time.monotonic()
                try:
                    decoded = self._framer.feed(chunk)
                except ProtocolError as exc:
                    LOGGER.warning("Malformed server frame: %s", exc)
                    decoded = exc.decoded_messages

                for message in decoded:
                    if message.get("type") == messages.PING:
                        # Auto-reply to keep heartbeat alive without noisy UI events.
                        self.send({"type": messages.PONG})
                    else:
                        self.events.put(message)
        finally:
            self._close_internal(reason=reason, emit_event=True)

    def _send_loop(self, sock: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                item = self._outbound.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is _STOP_SENTINEL or self._stop.is_set():
                return
            assert isinstance(item, dict)
            try:
                send_message(sock, item)
            except (OSError, ProtocolError) as exc:
                self._close_internal(
                    reason=f"Send failed: {exc}",
                    emit_event=True,
                )
                return

    def _close_internal(self, *, reason: str | None, emit_event: bool) -> None:
        with self._close_lock:
            if not emit_event:
                self._expected_close = True
            should_emit = (
                emit_event
                and not self._expected_close
                and not self._disconnect_emitted
            )
            if should_emit:
                self._disconnect_emitted = True
            self._stop.set()

        self._outbound.put(_STOP_SENTINEL)
        sock = self._sock
        self._sock = None
        if sock is not None:
            self._safe_close_socket(sock)

        # Acyclic join order (caller -> receiver -> sender) prevents mutual-join deadlocks.
        current = threading.current_thread()
        if current is self._receiver_thread:
            if self._sender_thread is not None:
                self._sender_thread.join(timeout=THREAD_JOIN_SECONDS)
        elif current is not self._sender_thread:
            for thread in (self._receiver_thread, self._sender_thread):
                if thread is not None:
                    thread.join(timeout=THREAD_JOIN_SECONDS)

        if should_emit:
            self.events.put(
                {
                    "type": DISCONNECTED,
                    "reason": reason or "Disconnected from server",
                }
            )

    @staticmethod
    def _safe_close_socket(sock: socket.socket) -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass
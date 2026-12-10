"""Server listener, accept loop, and host console.

``ServerApp`` owns the listening socket and a small accept thread. The main
thread runs the host console, so ``input()`` stays simple and Ctrl+C triggers
the same clean shutdown path as ``quit``.

Accepted sockets are wrapped in ``ClientConnection`` so each has a reader
thread and serialized sends. ``join`` is handled here; ``answer`` and ``pong``
arrive in later tasks.
"""

from __future__ import annotations

import logging
import os
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterable
from typing import Any

from common import messages
from common.config import ServerConfig
from server.connection import ClientConnection
from server.registry import PlayerRegistry

LOGGER = logging.getLogger(__name__)

ACCEPT_POLL_SECONDS = 0.5
SHUTDOWN_JOIN_SECONDS = 2.0

HELP_TEXT = """\
Commands:
  help    show this help
  status  show server address and connection count
  quit    stop the server"""

PHASE_LOBBY = "LOBBY"


class ServerStartError(Exception):
    """The listening socket could not be created (port in use, bad host, ...)."""


def create_listener(config: ServerConfig) -> socket.socket:
    """Bind and listen, returning a socket ready for ``accept()``.

    ``config.port == 0`` requests an ephemeral port, which tests use to avoid
    collisions. The socket has a short timeout so the accept thread wakes up
    regularly and notices shutdown.
    """
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # On Windows SO_REUSEADDR lets a second process bind a live port,
            # which hides "port already in use" errors. Exclusive is the safe
            # server-side equivalent.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((config.host, config.port))
        listener.listen(socket.SOMAXCONN)
        listener.settimeout(ACCEPT_POLL_SECONDS)
        return listener
    except OSError as exc:
        listener.close()
        raise ServerStartError(
            f"could not listen on {config.host}:{config.port}: {exc}. "
            "Is another server already running on this port?"
        ) from exc


def lan_ipv4_addresses() -> list[str]:
    """Return non-loopback IPv4 addresses for this machine (best effort)."""
    try:
        _, _, addresses = socket.gethostbyname_ex(socket.gethostname())
    except OSError:
        return []
    return sorted(
        {
            address
            for address in addresses
            if not address.startswith("127.") and address != "0.0.0.0"
        }
    )


def connection_hints(bind_host: str) -> list[str]:
    """Return addresses players can type into the client."""
    if bind_host not in {"0.0.0.0", "::", ""}:
        return [bind_host]
    hints = ["127.0.0.1", *lan_ipv4_addresses()]
    return list(dict.fromkeys(hints))


def startup_lines(bind_host: str, port: int, hints: Iterable[str]) -> list[str]:
    """Build the banner shown once the listener is ready."""
    lines = [
        f"LANswer server listening on {bind_host}:{port}",
        "Players can connect to:",
    ]
    lines.extend(f"  {hint}:{port}" for hint in hints)
    lines.append("Type 'help' for console commands.")
    return lines


class ServerApp:
    """Owns the listener, accept thread, and console loop."""

    def __init__(
        self,
        config: ServerConfig,
        *,
        input_func: Callable[[str], str] = input,
    ) -> None:
        self.config = config
        self._input = input_func
        self._listener: socket.socket | None = None
        self._bound_address: tuple[str, int] | None = None
        self._accept_thread: threading.Thread | None = None
        self._heartbeat_thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._clients: set[ClientConnection] = set()
        self._clients_lock = threading.Lock()
        self._registry = PlayerRegistry()
        # Task 2.1 replaces this with the GameSession phase.
        self._phase = PHASE_LOBBY
        self._started_at = 0.0

    @property
    def address(self) -> tuple[str, int]:
        """Actual bound address (useful when the configured port is 0)."""
        if self._bound_address is not None:
            return self._bound_address
        return (self.config.host, self.config.port)

    @property
    def client_count(self) -> int:
        """Number of live client connections."""
        with self._clients_lock:
            return len(self._clients)

    def start(self) -> None:
        """Bind, print the banner, and start accepting connections."""
        listener = create_listener(self.config)
        self._listener = listener
        self._bound_address = listener.getsockname()[:2]
        self._started_at = time.monotonic()
        self._stop.clear()

        _, port = self.address
        for line in startup_lines(
            self.config.host,
            port,
            connection_hints(self.config.host),
        ):
            print(line)

        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="lanswer-accept",
            daemon=True,
        )
        self._accept_thread.start()

        self._heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            name="lanswer-heartbeat",
            daemon=True,
        )
        self._heartbeat_thread.start()

    def run(self) -> int:
        """Start the server, run the console, and shut down cleanly."""
        try:
            self.start()
        except ServerStartError as exc:
            print(f"Server error: {exc}", file=sys.stderr)
            return 1

        try:
            self._console_loop()
        except KeyboardInterrupt:
            print("\nInterrupted.")
        finally:
            self.shutdown()
            print("Server stopped.")
        return 0

    def shutdown(self) -> None:
        """Stop accepting, close every tracked socket, and join the thread."""
        self._stop.set()

        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                listener.close()
            except OSError:
                pass

        with self._clients_lock:
            connections = list(self._clients)
            self._clients.clear()
        for connection in connections:
            connection.close()

        thread = self._accept_thread
        self._accept_thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=SHUTDOWN_JOIN_SECONDS)

        heartbeat = self._heartbeat_thread
        self._heartbeat_thread = None
        if heartbeat is not None and heartbeat is not threading.current_thread():
            heartbeat.join(timeout=SHUTDOWN_JOIN_SECONDS)

    def status_text(self) -> str:
        """One-line summary for the ``status`` console command."""
        host, port = self.address
        uptime = max(0.0, time.monotonic() - self._started_at)
        return (
            f"Listening on {host}:{port} | uptime {uptime:.0f}s | "
            f"clients: {self.client_count} | players: {self._registry.count} | "
            f"phase: {self._phase} | min players: {self.config.min_players}"
        )

    def _accept_loop(self) -> None:
        """Accept sockets and hand each one to a ``ClientConnection``."""
        while not self._stop.is_set():
            listener = self._listener
            if listener is None:
                break
            try:
                client, address = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    break
                LOGGER.exception("accept failed")
                continue

            peer = (address[0], address[1])
            LOGGER.info("Connection from %s:%s", *peer)
            try:
                connection = ClientConnection(
                    client,
                    peer,
                    on_message=self._on_message,
                    on_disconnect=self._on_disconnect,
                    send_timeout=self.config.send_timeout,
                )
            except OSError:
                client.close()
                continue

            with self._clients_lock:
                stopping = self._stop.is_set()
                if not stopping:
                    self._clients.add(connection)
            if stopping:
                connection.close()
                break
            connection.start()

    def _heartbeat_loop(self) -> None:
        """Ping every client and close any that have gone silent."""
        while not self._stop.wait(self.config.heartbeat_interval):
            with self._clients_lock:
                connections = list(self._clients)
            for connection in connections:
                if self._stop.is_set():
                    return
                if (
                    time.monotonic() - connection.last_activity
                    > self.config.heartbeat_timeout
                ):
                    LOGGER.info(
                        "Heartbeat timeout for %s",
                        connection.address,
                    )
                    connection.close()
                else:
                    connection.send({"type": messages.PING})

    def _on_message(
        self,
        connection: ClientConnection,
        message: dict[str, Any],
    ) -> None:
        """Dispatch one inbound message on the connection's reader thread."""
        message_type = message.get("type")
        if message_type == messages.JOIN:
            self._handle_join(connection, message)
        elif message_type == messages.PONG:
            # The reader already marks every inbound chunk; handling pong
            # explicitly keeps the liveness path obvious and avoids debug noise.
            connection.mark_alive()
        else:
            LOGGER.debug(
                "Ignoring message %r from %s",
                message_type,
                connection.address,
            )

    def _handle_join(
        self,
        connection: ClientConnection,
        message: dict[str, Any],
    ) -> None:
        """Validate and register a join, then broadcast the lobby roster."""
        if self._registry.player_for(connection) is not None:
            connection.send(
                {"type": messages.JOIN_ERROR, "reason": "Already joined"}
            )
            return

        if self._phase != PHASE_LOBBY:
            connection.send(
                {
                    "type": messages.JOIN_ERROR,
                    "reason": "Game already in progress",
                }
            )
            return

        try:
            nickname = messages.parse_join(message)
        except messages.MessageError as exc:
            connection.send(
                {"type": messages.JOIN_ERROR, "reason": str(exc)}
            )
            return

        if not self._registry.try_register(nickname, connection):
            connection.send(
                {
                    "type": messages.JOIN_ERROR,
                    "reason": "Nickname already taken",
                }
            )
            return

        joined = connection.send(
            {
                "type": messages.JOIN_OK,
                "nickname": nickname,
                "player_count": self._registry.count,
            }
        )
        if not joined:
            return
        self._broadcast_lobby_update()

    def _broadcast_lobby_update(self) -> None:
        """Send the current lobby roster to every joined player."""
        players = [player.nickname for player in self._registry.snapshot()]
        self._broadcast({"type": messages.LOBBY_UPDATE, "players": players})

    def _broadcast(self, message: dict[str, Any]) -> None:
        """Send one message to every live player (outside registry locks)."""
        for player in self._registry.snapshot():
            if player.connection.is_closed:
                continue
            player.connection.send(message)

    def _on_disconnect(self, connection: ClientConnection) -> None:
        """Remove a closed connection and notify the remaining players."""
        with self._clients_lock:
            self._clients.discard(connection)
        player = self._registry.remove(connection)
        if player is None:
            LOGGER.info("Disconnected %s", connection.address)
            return

        LOGGER.info("%s disconnected", player.nickname)
        if self._stop.is_set():
            return

        self._broadcast(
            {
                "type": messages.PLAYER_LEFT,
                "nickname": player.nickname,
                "reason": "disconnected",
            }
        )
        if self._phase == PHASE_LOBBY:
            self._broadcast_lobby_update()

    def _console_loop(self) -> None:
        """Read host commands until ``quit`` or end-of-input."""
        while not self._stop.is_set():
            try:
                line = self._input("> ")
            except EOFError:
                print()
                return

            command = line.strip().lower()
            if not command:
                continue
            if command in {"quit", "exit"}:
                return
            if command == "help":
                print(HELP_TEXT)
            elif command == "status":
                print(self.status_text())
            else:
                print(f"Unknown command: {command!r}. Type 'help' for commands.")

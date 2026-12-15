"""Server listener, accept loop, and host console.

``ServerApp`` owns the listening socket and a small accept thread. The main
thread runs the host console, so ``input()`` stays simple and Ctrl+C triggers
the same clean shutdown path as ``quit``.

Accepted sockets are wrapped in ``ClientConnection`` so each has a reader
thread and serialized sends. The host console starts one game thread at a
time; the game thread broadcasts questions and collects answers.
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
from server.game import GamePhase, GameSession, GameStateError
from server.questions import Question, load_questions
from server.registry import PlayerRegistry
from server.scoring import calculate_points

LOGGER = logging.getLogger(__name__)

ACCEPT_POLL_SECONDS = 0.5
SHUTDOWN_JOIN_SECONDS = 2.0

HELP_TEXT = """\
Commands:
  help    show this help
  start   start a game when enough players have joined
  stop    terminate the currently running game
  status  show server address and connection count
  quit    stop the server"""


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
        questions: list[Question] | None = None,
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
        self._displays: set[ClientConnection] = set()
        self._displays_lock = threading.Lock()
        self._registry = PlayerRegistry()
        bank = (
            load_questions(config.questions_path)
            if questions is None
            else questions
        )
        self._game = GameSession(bank)
        self._game_thread: threading.Thread | None = None
        self._game_cancel = threading.Event()
        self._question_started_at: float | None = None
        self._question_deadline: float | None = None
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
        self._game_cancel.set()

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
        with self._displays_lock:
            self._displays.clear()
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

        game = self._game_thread
        self._game_thread = None
        if game is not None and game is not threading.current_thread():
            game.join(timeout=SHUTDOWN_JOIN_SECONDS)

    def status_text(self) -> str:
        """One-line summary for the ``status`` console command."""
        host, port = self.address
        uptime = 0.0
        if self._started_at:
            uptime = max(0.0, time.monotonic() - self._started_at)
        progress = ""
        if self._game.phase in (GamePhase.QUESTION, GamePhase.REVEAL):
            progress = (
                f" | question: {self._game.question_index + 1}"
                f"/{self._game.question_count}"
            )
        return (
            f"Listening on {host}:{port} | uptime {uptime:.0f}s | "
            f"clients: {self.client_count} | players: {self._registry.count} | "
            f"phase: {self._game.phase.value}{progress} | "
            f"min players: {self.config.min_players}"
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
        elif message_type == messages.DISPLAY_JOIN:
            self._handle_display_join(connection)
        elif message_type == messages.START_GAME:
            self._handle_start_game(connection)
        elif message_type == messages.TERMINATE_GAME:
            self._handle_terminate_game(connection)
        elif message_type == messages.ANSWER:
            self._handle_answer(connection, message)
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

    def _is_display(self, connection: ClientConnection) -> bool:
        with self._displays_lock:
            return connection in self._displays

    def _handle_display_join(self, connection: ClientConnection) -> None:
        """Register a read-only host display connection without taking a player slot."""
        if self._registry.player_for(connection) is not None:
            connection.send(
                {"type": messages.JOIN_ERROR, "reason": "Already joined as a player"}
            )
            return
        with self._displays_lock:
            self._displays.add(connection)
        players = [player.nickname for player in self._registry.snapshot()]
        connection.send({"type": messages.DISPLAY_OK, "players": players})

    def _handle_start_game(self, connection: ClientConnection) -> None:
        """Start the game for a host display running on the server machine."""
        if not self._is_display(connection) or not connection.address[0].startswith(
            "127."
        ):
            reason = "Start is only allowed from the host display on the server PC (127.0.0.1)."
        elif self.start_game():
            return
        elif self._registry.count < self.config.min_players:
            reason = f"Need at least {self.config.min_players} player(s) to start."
        else:
            reason = "Could not start. Check the server console."
        connection.send({"type": messages.START_ERROR, "reason": reason})

    def _handle_terminate_game(self, connection: ClientConnection) -> None:
        """Terminate an active game for a host display on the server machine."""
        if not self._is_display(connection) or not connection.address[0].startswith(
            "127."
        ):
            reason = (
                "Terminate is only allowed from the host display on the "
                "server PC (127.0.0.1)."
            )
        elif self.terminate_game():
            return
        else:
            reason = "No game is currently running."
        connection.send({"type": messages.TERMINATE_ERROR, "reason": reason})

    def _handle_join(
        self,
        connection: ClientConnection,
        message: dict[str, Any],
    ) -> None:
        """Validate and register a join, then broadcast the lobby roster."""
        if self._is_display(connection):
            connection.send(
                {"type": messages.JOIN_ERROR, "reason": "Already joined as display"}
            )
            return
        if self._registry.player_for(connection) is not None:
            connection.send(
                {"type": messages.JOIN_ERROR, "reason": "Already joined"}
            )
            return

        if self._game.phase is not GamePhase.LOBBY:
            connection.send(
                {
                    "type": messages.JOIN_ERROR,
                    "reason": "Game already in progress",
                }
            )
            return

        if self._registry.count >= self.config.max_players:
            connection.send(
                {"type": messages.JOIN_ERROR, "reason": "Lobby is full"}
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

    def _handle_answer(
        self,
        connection: ClientConnection,
        message: dict[str, Any],
    ) -> None:
        """Validate and record an answer for the current question."""
        player = self._registry.player_for(connection)
        if player is None or self._game.phase is not GamePhase.QUESTION:
            return

        question = self._game.current_question
        if question is None:
            return

        try:
            choice = messages.parse_answer(
                message,
                expected_index=self._game.question_index,
                choice_count=len(question.choices),
            )
        except messages.MessageError as exc:
            LOGGER.debug("Ignored answer from %s: %s", player.nickname, exc)
            return

        started = self._question_started_at
        deadline = self._question_deadline
        if started is None or deadline is None:
            return
        now = time.monotonic()
        if now > deadline:
            return

        if not self._game.record_answer(player.nickname, choice, now - started):
            LOGGER.debug("Ignored duplicate/late answer from %s", player.nickname)

    def start_game(self) -> bool:
        """Start one game from the lobby; print why if it cannot start."""
        if self._game_thread is not None and self._game_thread.is_alive():
            print("A game is already running.")
            return False
        if self._game.phase is not GamePhase.LOBBY:
            print("The game is not in the lobby.")
            return False

        players = [player.nickname for player in self._registry.snapshot()]
        if len(players) < self.config.min_players:
            print(
                f"Need at least {self.config.min_players} player(s); "
                f"{len(players)} connected."
            )
            return False

        try:
            self._game.start_game(players)
        except GameStateError as exc:
            print(f"Cannot start game: {exc}")
            return False

        self._game_cancel.clear()
        self._game_thread = threading.Thread(
            target=self._game_loop,
            args=(players,),
            name="lanswer-game",
            daemon=True,
        )
        self._game_thread.start()
        return True

    def terminate_game(self) -> bool:
        """End the currently running game early and return everyone to lobby."""
        self._game_cancel.set()
        if not self._game.terminate():
            self._game_cancel.clear()
            print("No game is currently running.")
            return False

        game = self._game_thread
        if game is not None and game is not threading.current_thread():
            game.join(timeout=SHUTDOWN_JOIN_SECONDS)
        return True

    def _game_loop(self, players: list[str]) -> None:
        """Play one full game, then return the session to the lobby."""
        try:
            print(f"Game started with {len(players)} player(s).")

            while not self._stop.is_set() and not self._game_cancel.is_set():
                question = self._game.current_question
                if question is None:
                    break
                self._run_question(question)
                if (
                    self._stop.is_set()
                    or self._game_cancel.is_set()
                    or self._game.phase is not GamePhase.REVEAL
                ):
                    break
                if not self._game.next_question():
                    break
                if self._game_cancel.wait(self.config.intermission_seconds):
                    break

            if not self._stop.is_set() and self._game.phase is GamePhase.ENDED:
                self._finish_game(terminated=self._game_cancel.is_set())
            elif not self._stop.is_set() and self._game.phase is GamePhase.LOBBY:
                print("All players disconnected. Back to lobby.")
        except GameStateError as exc:
            LOGGER.warning("Game state error: %s", exc)
        except Exception:
            LOGGER.exception("Game loop failed")
        finally:
            if self._game.phase is not GamePhase.LOBBY:
                self._game.return_to_lobby()
                if not self._stop.is_set():
                    self._broadcast_lobby_update()

    def _run_question(self, question: Question) -> None:
        """Broadcast one question and wait for answers or the deadline."""
        index = self._game.question_index
        started = time.monotonic()
        self._question_started_at = started
        self._question_deadline = started + question.time_limit

        self._broadcast(
            {
                "type": messages.QUESTION,
                "index": index,
                "total": self._game.question_count,
                "text": question.text,
                "choices": list(question.choices),
                "time_limit": question.time_limit,
            }
        )
        print(
            f"Question {index + 1}/{self._game.question_count} sent; "
            f"{question.time_limit}s limit."
        )

        complete = self._game.wait_for_answers(
            self._question_deadline,
            stop_event=self._stop,
        )
        self._question_started_at = None
        self._question_deadline = None
        if (
            self._stop.is_set()
            or self._game_cancel.is_set()
            or self._game.phase is not GamePhase.QUESTION
        ):
            return

        print("All players answered." if complete else "Time is up.")
        self._game.reveal()
        self._broadcast_results(question, index)

    def _broadcast_results(self, question: Question, index: int) -> None:
        """Send per-player results, then the updated leaderboard."""
        snapshot = self._game.snapshot()
        for player in self._registry.snapshot():
            answer = snapshot.answers.get(player.nickname)
            correct = answer is not None and answer.choice == question.correct
            points = (
                calculate_points(answer.elapsed, question.time_limit, correct)
                if answer is not None
                else 0
            )
            total = snapshot.scores.get(player.nickname, 0) + points
            self._game.add_score(player.nickname, points)
            player.connection.send(
                {
                    "type": messages.RESULT,
                    "question_index": index,
                    "correct": correct,
                    "points": points,
                    "total_score": total,
                }
            )

        self._broadcast(
            {
                "type": messages.LEADERBOARD,
                "question_index": index,
                "correct_choice": question.correct,
                "standings": [
                    {"nickname": nickname, "score": score}
                    for nickname, score in self._game.standings()
                ],
            }
        )

    def _finish_game(self, *, terminated: bool = False) -> None:
        """Send final standings, clear the game, and return to the lobby."""
        payload: dict[str, Any] = {
            "type": messages.GAME_OVER,
            "standings": [
                {
                    "nickname": nickname,
                    "score": score,
                    "rank": rank,
                }
                for rank, (nickname, score) in enumerate(
                    self._game.standings(),
                    start=1,
                )
            ],
        }
        if terminated:
            payload["terminated"] = True
            payload["reason"] = "Game terminated by host."
        self._broadcast(payload)
        self._game.return_to_lobby()
        self._broadcast_lobby_update()
        print(
            "Game terminated by host. Back to lobby."
            if terminated
            else "Game over. Back to lobby."
        )

    def _broadcast_lobby_update(self) -> None:
        """Send the current lobby roster to every joined player."""
        players = [player.nickname for player in self._registry.snapshot()]
        self._broadcast({"type": messages.LOBBY_UPDATE, "players": players})

    def _broadcast(self, message: dict[str, Any]) -> None:
        """Send one message to every live player and display (outside locks)."""
        for player in self._registry.snapshot():
            if player.connection.is_closed:
                continue
            player.connection.send(message)
        with self._displays_lock:
            displays = list(self._displays)
        for display in displays:
            if display.is_closed:
                continue
            display.send(message)

    def _on_disconnect(self, connection: ClientConnection) -> None:
        """Remove a closed connection and notify the remaining players."""
        with self._clients_lock:
            self._clients.discard(connection)
        with self._displays_lock:
            self._displays.discard(connection)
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
        self._game.remove_player(player.nickname)
        if self._game.phase is GamePhase.LOBBY:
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
            elif command == "start":
                self.start_game()
            elif command in {"stop", "terminate"}:
                self.terminate_game()
            elif command == "status":
                print(self.status_text())
            else:
                print(f"Unknown command: {command!r}. Type 'help' for commands.")
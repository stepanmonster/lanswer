"""Text-based console client for backend verification without the GUI.

Run with:
    python -m tools.console_client --host 127.0.0.1 --port 5555 --nickname alice

Connects over TCP, handles newline-delimited JSON via ``common.protocol``,
auto-replies ``pong`` to server heartbeats, and lets a tester answer questions
using 1-based choice numbers (converted to 0-based indices on the wire).
"""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
from collections.abc import Callable
from typing import Any

from common import messages
from common.config import DEFAULT_CLIENT_HOST, DEFAULT_PORT, SEND_TIMEOUT
from common.protocol import LineFramer, ProtocolError, send_message

LOGGER = logging.getLogger(__name__)

RECV_CHUNK_BYTES = 4096
JOIN_WAIT_SECONDS = 5.0


def _port(value: str) -> int:
    """argparse type that rejects values outside the TCP port range."""
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid port: {value!r}") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def build_parser() -> argparse.ArgumentParser:
    """Build the console client argument parser."""
    parser = argparse.ArgumentParser(
        prog="python -m tools.console_client",
        description="Run the LANswer console test client.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_CLIENT_HOST,
        help=f"server IP or hostname (default: {DEFAULT_CLIENT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"server TCP port (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--nickname",
        default="",
        help="nickname to register (prompts if omitted)",
    )
    return parser


class ConsoleClient:
    """Interactive terminal client for exercising the LANswer server."""

    def __init__(
        self,
        host: str,
        port: int,
        nickname: str,
        *,
        input_func: Callable[[str], str] = input,
        output_func: Callable[[str], None] = print,
        connect_timeout: float = SEND_TIMEOUT,
    ) -> None:
        self.host = host
        self.port = port
        self.nickname = nickname
        self._input = input_func
        self._output = output_func
        self._connect_timeout = connect_timeout

        self._sock: socket.socket | None = None
        self._framer = LineFramer()
        self._send_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._stop = threading.Event()
        self._joined = threading.Event()
        self._join_failed = False
        self._reader_thread: threading.Thread | None = None

        self._question_index: int | None = None
        self._choices: list[str] = []

        # Single dispatch table mapping server message type -> handler.
        self._handlers: dict[str, Callable[[dict[str, Any]], None]] = {
            messages.JOIN_OK: self._on_join_ok,
            messages.JOIN_ERROR: self._on_join_error,
            messages.LOBBY_UPDATE: self._on_lobby_update,
            messages.QUESTION: self._on_question,
            messages.RESULT: self._on_result,
            messages.LEADERBOARD: self._on_leaderboard,
            messages.GAME_OVER: self._on_game_over,
            messages.PLAYER_LEFT: self._on_player_left,
            messages.PING: self._on_ping,
        }

    def run(self) -> int:
        """Connect, join, read user answers until quit/disconnect, and clean up."""
        nickname = self.nickname.strip()
        if not nickname:
            try:
                nickname = self._input("Nickname: ").strip()
            except EOFError:
                return 1
        self.nickname = nickname

        try:
            # TCP connection with a bounded connect timeout so wrong IPs fail fast.
            sock = socket.create_connection(
                (self.host, self.port),
                timeout=self._connect_timeout,
            )
            sock.settimeout(0.5)
        except OSError as exc:
            self._output(f"Could not connect to {self.host}:{self.port}: {exc}")
            return 1

        self._sock = sock
        self._reader_thread = threading.Thread(
            target=self._read_loop,
            name="console-client-reader",
            daemon=True,
        )
        self._reader_thread.start()

        if not self._send({"type": messages.JOIN, "nickname": nickname}):
            self.close()
            return 1

        if not self._joined.wait(timeout=JOIN_WAIT_SECONDS):
            self._output("Timed out waiting for join response.")
            self.close()
            return 1
        if self._join_failed:
            self.close()
            return 1

        try:
            self._input_loop()
        except KeyboardInterrupt:
            self._output("")
        finally:
            self.close()
        return 0

    def close(self) -> None:
        """Close the socket and stop the reader thread idempotently."""
        if self._stop.is_set() and self._sock is None:
            return
        self._stop.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        thread = self._reader_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _send(self, message: dict[str, Any]) -> bool:
        """Send one framed message under the connection send lock."""
        sock = self._sock
        if sock is None or self._stop.is_set():
            return False
        try:
            # Serialize writes because the reader thread sends pong while main sends answers.
            with self._send_lock:
                if self._sock is None or self._stop.is_set():
                    return False
                send_message(sock, message)
            return True
        except OSError:
            return False

    def _read_loop(self) -> None:
        """Read bytes from the server socket, frame lines, and dispatch messages."""
        disconnected_unexpectedly = False
        try:
            while not self._stop.is_set():
                sock = self._sock
                if sock is None:
                    break
                try:
                    chunk = sock.recv(RECV_CHUNK_BYTES)
                except socket.timeout:
                    continue
                except OSError:
                    disconnected_unexpectedly = not self._stop.is_set()
                    break
                if not chunk:
                    disconnected_unexpectedly = not self._stop.is_set()
                    break

                try:
                    decoded = self._framer.feed(chunk)
                except ProtocolError as exc:
                    LOGGER.warning("Malformed frame from server: %s", exc)
                    decoded = exc.decoded_messages

                for message in decoded:
                    self._dispatch(message)
        finally:
            self._stop.set()
            self._joined.set()
            if disconnected_unexpectedly:
                self._output("Disconnected from server.")

    def _dispatch(self, message: dict[str, Any]) -> None:
        """Route one decoded server message through the dispatch table."""
        msg_type = message.get("type")
        if not isinstance(msg_type, str):
            return
        handler = self._handlers.get(msg_type)
        if handler is None:
            LOGGER.debug("Ignoring unknown message type: %r", msg_type)
            return
        handler(message)

    def _on_join_ok(self, message: dict[str, Any]) -> None:
        nickname = message.get("nickname", self.nickname)
        count = message.get("player_count", "?")
        self._output(f"Joined as {nickname} ({count} player(s) in lobby).")
        self._joined.set()

    def _on_join_error(self, message: dict[str, Any]) -> None:
        reason = message.get("reason", "Unknown error")
        self._output(f"Join rejected: {reason}")
        self._join_failed = True
        self._joined.set()

    def _on_lobby_update(self, message: dict[str, Any]) -> None:
        players = message.get("players", [])
        if isinstance(players, list):
            roster = ", ".join(str(name) for name in players)
            self._output(f"Lobby players ({len(players)}): {roster}")

    def _on_question(self, message: dict[str, Any]) -> None:
        index = message.get("index")
        total = message.get("total")
        text = message.get("text", "")
        choices = message.get("choices", [])
        time_limit = message.get("time_limit", "?")
        if not isinstance(index, int) or not isinstance(choices, list):
            return

        with self._state_lock:
            self._question_index = index
            self._choices = [str(choice) for choice in choices]

        display_num = index + 1
        self._output(f"\nQuestion {display_num}/{total} ({time_limit}s): {text}")
        for idx, choice in enumerate(choices, start=1):
            self._output(f"  {idx}. {choice}")
        self._output(f"Enter choice (1-{len(choices)}) or 'q' to quit:")

    def _on_result(self, message: dict[str, Any]) -> None:
        index = message.get("question_index")
        correct = bool(message.get("correct"))
        points = message.get("points", 0)
        total_score = message.get("total_score", 0)
        q_label = f"Q{index + 1}" if isinstance(index, int) else "Question"
        verdict = "Correct!" if correct else "Incorrect."
        self._output(
            f"Result for {q_label}: {verdict} +{points} pts (total: {total_score})"
        )

    def _on_leaderboard(self, message: dict[str, Any]) -> None:
        correct_choice = message.get("correct_choice")
        standings = message.get("standings", [])
        with self._state_lock:
            choices = list(self._choices)
        if isinstance(correct_choice, int) and 0 <= correct_choice < len(choices):
            self._output(
                f"Correct answer: {correct_choice + 1}. {choices[correct_choice]}"
            )
        self._output("Leaderboard:")
        if isinstance(standings, list):
            for rank, entry in enumerate(standings, start=1):
                if isinstance(entry, dict):
                    self._output(
                        f"  {rank}. {entry.get('nickname')}: {entry.get('score')}"
                    )

    def _on_game_over(self, message: dict[str, Any]) -> None:
        standings = message.get("standings", [])
        self._output("\nGame over! Final standings:")
        if isinstance(standings, list):
            for entry in standings:
                if isinstance(entry, dict):
                    self._output(
                        f"  #{entry.get('rank')} {entry.get('nickname')}: "
                        f"{entry.get('score')}"
                    )

    def _on_player_left(self, message: dict[str, Any]) -> None:
        nickname = message.get("nickname", "Someone")
        reason = message.get("reason", "disconnected")
        self._output(f"{nickname} left ({reason}).")

    def _on_ping(self, _message: dict[str, Any]) -> None:
        self._send({"type": messages.PONG})

    def _input_loop(self) -> None:
        """Read 1-based answer choices or quit commands from the terminal."""
        while not self._stop.is_set():
            try:
                raw = self._input("")
            except EOFError:
                return
            if self._stop.is_set():
                return

            text = raw.strip()
            if not text:
                continue
            if text.lower() in {"q", "quit", "exit"}:
                return
            self._submit_answer(text)

    def _submit_answer(self, raw_choice: str) -> None:
        """Convert a 1-based choice string into a 0-based ``answer`` message."""
        with self._state_lock:
            question_index = self._question_index
            choice_count = len(self._choices)

        if question_index is None or choice_count == 0:
            self._output("No active question yet.")
            return

        try:
            chosen = int(raw_choice)
        except ValueError:
            self._output(
                f"Invalid choice {raw_choice!r}. Enter 1-{choice_count} or 'q' to quit."
            )
            return

        if not 1 <= chosen <= choice_count:
            self._output(
                f"Invalid choice {chosen}. Enter 1-{choice_count} or 'q' to quit."
            )
            return

        self._send(
            {
                "type": messages.ANSWER,
                "question_index": question_index,
                "choice": chosen - 1,
            }
        )


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments and run the console test client."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
    client = ConsoleClient(args.host, args.port, args.nickname)
    return client.run()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

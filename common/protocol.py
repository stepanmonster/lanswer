"""Newline-delimited JSON framing shared by the LANswer server and client.

TCP is a byte stream: a single ``recv()`` may return a partial message,
several messages, or both. This module is the only place that knows that, so
the server and client cannot drift on framing behavior:

- ``encode_message(obj)`` produces one UTF-8 JSON line ending in ``b"\\n"``.
- ``LineFramer.feed(chunk)`` returns complete decoded messages and buffers
  any partial trailing bytes for the next call.
- ``send_message(sock, obj)`` writes the whole line with ``sendall()``.

WHY bytes-first: complete frames are split on ``b"\\n"`` *before* UTF-8
decoding. A multi-byte character that straddles two ``recv()`` chunks is
therefore decoded correctly instead of corrupting the stream.

WHY a size cap: a peer that never sends a newline must not be able to grow
server memory without bound. Oversized frames raise ``ProtocolError``; the
caller decides whether to log, ignore, or close the connection.
"""

from __future__ import annotations

import json
import socket
from typing import Any

from common.config import MAX_MESSAGE_BYTES

NEWLINE = b"\n"


class ProtocolError(Exception):
    """Raised when a peer sends a frame that violates the wire protocol.

    ``decoded_messages`` holds messages that were decoded from the same chunk
    before the offending frame. The server ignores malformed JSON lines and
    keeps serving, so it can still dispatch those valid neighbors instead of
    dropping them.
    """

    def __init__(
        self,
        message: str,
        decoded_messages: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.decoded_messages = decoded_messages or []


class OversizedFrameError(ProtocolError):
    """Raised when a frame or partial buffer exceeds ``max_line_bytes``."""


def encode_message(message: dict[str, Any]) -> bytes:
    """Serialize one message as a UTF-8 JSON line ending with ``b"\\n"``.

    Raises ``ProtocolError`` for values JSON cannot represent (including NaN
    and infinity) or for payloads that exceed ``MAX_MESSAGE_BYTES``.
    """
    if not isinstance(message, dict):
        raise ProtocolError("message must be a JSON object (dict)")

    try:
        payload = json.dumps(
            message,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ProtocolError(f"message is not JSON-serializable: {exc}") from exc

    payload_bytes = payload.encode("utf-8")
    if len(payload_bytes) > MAX_MESSAGE_BYTES:
        raise ProtocolError(
            f"encoded message exceeds {MAX_MESSAGE_BYTES} bytes"
        )
    return payload_bytes + NEWLINE


def send_message(sock: socket.socket, message: dict[str, Any]) -> None:
    """Write a complete message line to a socket.

    ``sendall()`` is required because ``send()`` may write only part of the
    bytes, and a partial line would desynchronize the peer's framer. Callers
    that share a socket between threads must serialize calls with their own
    lock (added in Phase 1.2); this helper only guarantees correct encoding
    and a complete write.
    """
    sock.sendall(encode_message(message))


class LineFramer:
    """Incrementally decode newline-delimited JSON from arbitrary byte chunks.

    One framer belongs to exactly one connection and is used by that
    connection's single reader thread; it is not thread-safe.

    Usage::

        framer = LineFramer()
        for message in framer.feed(chunk):
            handle(message)

    Blank and whitespace-only lines are ignored. A malformed line raises
    ``ProtocolError`` and is discarded; ``ProtocolError.decoded_messages``
    still provides the messages decoded before it, and any complete lines that
    followed the bad frame remain buffered for the next ``feed()`` call.
    """

    def __init__(self, max_line_bytes: int = MAX_MESSAGE_BYTES) -> None:
        if max_line_bytes < 1:
            raise ValueError("max_line_bytes must be at least 1")
        self._max_line_bytes = max_line_bytes
        self._buffer = bytearray()

    def feed(self, chunk: bytes | bytearray) -> list[dict[str, Any]]:
        """Append bytes and return every complete message decoded so far."""
        if not isinstance(chunk, (bytes, bytearray)):
            raise TypeError("chunk must be bytes or bytearray")
        self._buffer.extend(chunk)

        messages: list[dict[str, Any]] = []
        try:
            while True:
                newline_index = self._buffer.find(NEWLINE)
                if newline_index == -1:
                    break
                raw_line = bytes(self._buffer[:newline_index])
                del self._buffer[: newline_index + 1]
                if not raw_line.strip():
                    continue
                messages.append(self._decode_line(raw_line))
        except OversizedFrameError as exc:
            raise OversizedFrameError(
                str(exc), decoded_messages=messages
            ) from exc
        except ProtocolError as exc:
            raise ProtocolError(str(exc), decoded_messages=messages) from exc

        if len(self._buffer) > self._max_line_bytes:
            self._buffer.clear()
            raise OversizedFrameError(
                f"frame exceeds {self._max_line_bytes} bytes without a newline",
                decoded_messages=messages,
            )
        return messages

    def _decode_line(self, raw_line: bytes) -> dict[str, Any]:
        """Decode one complete line as UTF-8 JSON.

        Raises ``ProtocolError`` for oversized, non-UTF-8, malformed, or
        non-object payloads. The line has already been removed from the
        buffer, so the framer remains usable after a caller chooses to
        continue.
        """
        if len(raw_line) > self._max_line_bytes:
            raise OversizedFrameError(
                f"frame exceeds {self._max_line_bytes} bytes"
            )
        try:
            text = raw_line.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProtocolError(f"frame is not valid UTF-8: {exc}") from exc
        try:
            message = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProtocolError(f"frame is not valid JSON: {exc}") from exc
        if not isinstance(message, dict):
            raise ProtocolError("frame must decode to a JSON object")
        return message

    @property
    def pending_bytes(self) -> int:
        """Number of buffered bytes not yet terminated by a newline."""
        return len(self._buffer)

    def reset(self) -> None:
        """Drop any buffered partial frame (used when a connection resets)."""
        self._buffer.clear()

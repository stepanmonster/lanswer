"""Unit tests for the shared newline-delimited JSON framing layer."""

from __future__ import annotations

import json
import unittest

from common.config import MAX_MESSAGE_BYTES
from common.protocol import LineFramer, ProtocolError, encode_message, send_message


class RecordingSocket:
    """Minimal socket stand-in that records what sendall() receives."""

    def __init__(self) -> None:
        self.sent: list[bytes] = []

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)


class EncodeMessageTests(unittest.TestCase):
    def test_encode_message_produces_compact_json_line(self) -> None:
        # Arrange
        message = {"type": "join", "nickname": "alice"}

        # Act
        encoded = encode_message(message)

        # Assert
        self.assertEqual(encoded, b'{"type":"join","nickname":"alice"}\n')

    def test_encode_message_round_trips(self) -> None:
        # Arrange
        message = {"type": "question", "text": "Which transport?", "index": 0}

        # Act
        encoded = encode_message(message)

        # Assert
        self.assertTrue(encoded.endswith(b"\n"))
        self.assertEqual(json.loads(encoded.decode("utf-8")), message)

    def test_encode_message_preserves_unicode_as_utf8(self) -> None:
        # Arrange
        message = {"type": "question", "text": "café 日本"}

        # Act
        encoded = encode_message(message)

        # Assert
        self.assertIn("café 日本".encode("utf-8"), encoded)
        self.assertEqual(json.loads(encoded.decode("utf-8")), message)

    def test_encode_message_rejects_non_object(self) -> None:
        with self.assertRaises(ProtocolError):
            encode_message(["not", "a", "dict"])  # type: ignore[arg-type]

    def test_encode_message_rejects_non_serializable_values(self) -> None:
        for bad_message in ({"value": {1, 2}}, {"value": float("nan")}):
            with self.subTest(bad_message=bad_message):
                with self.assertRaises(ProtocolError):
                    encode_message(bad_message)

    def test_encode_message_rejects_oversized_payload(self) -> None:
        # Arrange
        message = {"type": "question", "text": "x" * MAX_MESSAGE_BYTES}

        # Act / Assert
        with self.assertRaises(ProtocolError):
            encode_message(message)


class SendMessageTests(unittest.TestCase):
    def test_send_message_writes_one_encoded_frame(self) -> None:
        # Arrange
        sock = RecordingSocket()
        message = {"type": "pong"}

        # Act
        send_message(sock, message)  # type: ignore[arg-type]

        # Assert
        self.assertEqual(sock.sent, [encode_message(message)])


class LineFramerTests(unittest.TestCase):
    def test_feed_returns_one_complete_message(self) -> None:
        # Arrange
        framer = LineFramer()
        chunk = encode_message({"type": "pong"})

        # Act
        messages = framer.feed(chunk)

        # Assert
        self.assertEqual(messages, [{"type": "pong"}])
        self.assertEqual(framer.pending_bytes, 0)

    def test_feed_buffers_a_partial_message(self) -> None:
        # Arrange
        framer = LineFramer()

        # Act
        first = framer.feed(b'{"type":"pi')
        second = framer.feed(b'ng"}\n')

        # Assert
        self.assertEqual(first, [])
        self.assertEqual(second, [{"type": "ping"}])
        self.assertEqual(framer.pending_bytes, 0)

    def test_feed_handles_multiple_messages_in_one_chunk(self) -> None:
        # Arrange
        framer = LineFramer()
        chunk = b'{"type":"pong"}\n{"type":"ping"}\n{"type":"game_over"}\n'

        # Act
        messages = framer.feed(chunk)

        # Assert
        self.assertEqual(
            messages,
            [{"type": "pong"}, {"type": "ping"}, {"type": "game_over"}],
        )

    def test_feed_handles_message_split_at_every_byte_boundary(self) -> None:
        # Arrange
        message = {"type": "question", "text": "café 日本"}
        encoded = encode_message(message)

        # Act / Assert
        for split_index in range(1, len(encoded)):
            with self.subTest(split_index=split_index):
                framer = LineFramer()
                received = framer.feed(encoded[:split_index])
                received.extend(framer.feed(encoded[split_index:]))
                self.assertEqual(received, [message])

    def test_feed_handles_one_byte_at_a_time(self) -> None:
        # Arrange
        framer = LineFramer()
        message = {"type": "answer", "question_index": 0, "choice": 2}
        encoded = encode_message(message)

        # Act
        received: list[dict] = []
        for byte in encoded:
            received.extend(framer.feed(bytes([byte])))

        # Assert
        self.assertEqual(received, [message])

    def test_feed_ignores_blank_and_whitespace_lines(self) -> None:
        # Arrange
        framer = LineFramer()
        chunk = b'\n \n\t\n{"type":"pong"}\n\n'

        # Act
        messages = framer.feed(chunk)

        # Assert
        self.assertEqual(messages, [{"type": "pong"}])

    def test_feed_tolerates_crlf_line_endings(self) -> None:
        # Arrange
        framer = LineFramer()

        # Act
        messages = framer.feed(b'{"type":"pong"}\r\n')

        # Assert
        self.assertEqual(messages, [{"type": "pong"}])

    def test_feed_accepts_bytearray_chunk(self) -> None:
        # Arrange
        framer = LineFramer()
        chunk = bytearray(b'{"type":"pong"}\n')

        # Act
        messages = framer.feed(chunk)

        # Assert
        self.assertEqual(messages, [{"type": "pong"}])

    def test_feed_rejects_non_bytes_chunk(self) -> None:
        framer = LineFramer()

        with self.assertRaises(TypeError):
            framer.feed("not bytes")  # type: ignore[arg-type]

    def test_feed_raises_on_malformed_json_and_recovers(self) -> None:
        # Arrange
        framer = LineFramer()

        # Act / Assert
        with self.assertRaises(ProtocolError):
            framer.feed(b"not json\n")
        self.assertEqual(framer.pending_bytes, 0)
        self.assertEqual(framer.feed(b'{"type":"pong"}\n'), [{"type": "pong"}])

    def test_feed_keeps_valid_messages_before_a_malformed_line(self) -> None:
        # Arrange
        framer = LineFramer()
        chunk = b'{"type":"pong"}\nnot json\n{"type":"ping"}\n'

        # Act
        with self.assertRaises(ProtocolError) as context:
            framer.feed(chunk)

        # Assert
        self.assertEqual(context.exception.decoded_messages, [{"type": "pong"}])
        self.assertEqual(framer.feed(b""), [{"type": "ping"}])

    def test_feed_raises_on_invalid_utf8_and_recovers(self) -> None:
        # Arrange
        framer = LineFramer()

        # Act / Assert
        with self.assertRaises(ProtocolError):
            framer.feed(b"\xff\xfe\n")
        self.assertEqual(framer.feed(b'{"type":"pong"}\n'), [{"type": "pong"}])

    def test_feed_raises_on_non_object_json(self) -> None:
        for payload in (b"[1,2,3]\n", b'"hello"\n', b"null\n"):
            with self.subTest(payload=payload):
                framer = LineFramer()
                with self.assertRaises(ProtocolError):
                    framer.feed(payload)

    def test_feed_raises_on_oversized_partial_line_and_clears_buffer(self) -> None:
        # Arrange
        framer = LineFramer(max_line_bytes=8)

        # Act / Assert
        with self.assertRaises(ProtocolError):
            framer.feed(b"x" * 9)
        self.assertEqual(framer.pending_bytes, 0)
        self.assertEqual(framer.feed(b'{"a":1}\n'), [{"a": 1}])

    def test_feed_raises_on_oversized_complete_line(self) -> None:
        # Arrange
        framer = LineFramer(max_line_bytes=6)

        # Act / Assert
        with self.assertRaises(ProtocolError):
            framer.feed(b'{"a":1}\n')

    def test_feed_accepts_line_exactly_at_the_limit(self) -> None:
        # Arrange
        framer = LineFramer(max_line_bytes=7)

        # Act
        messages = framer.feed(b'{"a":1}\n')

        # Assert
        self.assertEqual(messages, [{"a": 1}])

    def test_reset_discards_a_partial_frame(self) -> None:
        # Arrange
        framer = LineFramer()
        framer.feed(b'{"type":"pi')

        # Act
        framer.reset()

        # Assert
        self.assertEqual(framer.pending_bytes, 0)
        self.assertEqual(framer.feed(b'{"type":"pong"}\n'), [{"type": "pong"}])

    def test_framer_rejects_non_positive_max_line_bytes(self) -> None:
        with self.assertRaises(ValueError):
            LineFramer(max_line_bytes=0)


if __name__ == "__main__":
    unittest.main()

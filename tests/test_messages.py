"""Unit tests for shared message types and inbound validation."""

from __future__ import annotations

import unittest

from common.config import MAX_NICKNAME_LEN
from common.messages import (
    ANSWER,
    JOIN,
    MessageError,
    nickname_error,
    parse_answer,
    parse_join,
)


class NicknameValidationTests(unittest.TestCase):
    def test_accepts_normal_unicode_and_exact_length_limit(self) -> None:
        valid = ("alice", "  alice  ", "café", "日本", "a" * MAX_NICKNAME_LEN)
        for nickname in valid:
            with self.subTest(nickname=nickname):
                self.assertIsNone(nickname_error(nickname))

    def test_rejects_empty_oversized_and_non_string(self) -> None:
        invalid = ("", "   ", "a" * (MAX_NICKNAME_LEN + 1), None, 123)
        for nickname in invalid:
            with self.subTest(nickname=nickname):
                self.assertIsNotNone(nickname_error(nickname))

    def test_rejects_control_and_line_separator_characters(self) -> None:
        invalid = ("ali\x00ce", "ali\nce", "a\tb", "a\u2028b")
        for nickname in invalid:
            with self.subTest(nickname=nickname):
                self.assertIsNotNone(nickname_error(nickname))


class ParseJoinTests(unittest.TestCase):
    def test_returns_trimmed_nickname_and_ignores_extra_fields(self) -> None:
        message = {"type": JOIN, "nickname": "  alice  ", "future": True}
        self.assertEqual(parse_join(message), "alice")

    def test_rejects_non_object_missing_type_and_wrong_type(self) -> None:
        invalid = (
            [],
            {},
            {"nickname": "alice"},
            {"type": ANSWER, "nickname": "alice"},
        )
        for message in invalid:
            with self.subTest(message=message):
                with self.assertRaises(MessageError):
                    parse_join(message)

    def test_rejects_missing_or_invalid_nickname(self) -> None:
        invalid = (
            {"type": JOIN},
            {"type": JOIN, "nickname": None},
            {"type": JOIN, "nickname": ""},
            {"type": JOIN, "nickname": "a" * (MAX_NICKNAME_LEN + 1)},
            {"type": JOIN, "nickname": "bad\x00name"},
        )
        for message in invalid:
            with self.subTest(message=message):
                with self.assertRaises(MessageError):
                    parse_join(message)

    def test_reports_specific_reason_for_empty_nickname(self) -> None:
        with self.assertRaises(MessageError) as caught:
            parse_join({"type": JOIN, "nickname": ""})
        self.assertEqual(str(caught.exception), "Nickname must not be empty")


class ParseAnswerTests(unittest.TestCase):
    def test_returns_choice_for_the_current_question(self) -> None:
        message = {"type": ANSWER, "question_index": 2, "choice": 1}
        self.assertEqual(
            parse_answer(message, expected_index=2, choice_count=4),
            1,
        )

    def test_rejects_stale_question_index(self) -> None:
        message = {"type": ANSWER, "question_index": 1, "choice": 0}
        with self.assertRaises(MessageError):
            parse_answer(message, expected_index=2, choice_count=4)

    def test_rejects_out_of_range_choice(self) -> None:
        for choice in (-1, 4):
            with self.subTest(choice=choice):
                message = {"type": ANSWER, "question_index": 0, "choice": choice}
                with self.assertRaises(MessageError):
                    parse_answer(message, expected_index=0, choice_count=4)

    def test_rejects_wrong_field_types(self) -> None:
        cases = (
            ("question_index", True),
            ("question_index", "0"),
            ("choice", False),
            ("choice", 1.0),
            ("choice", "1"),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                message = {"type": ANSWER, "question_index": 0, "choice": 0}
                message[field] = value
                with self.assertRaises(MessageError):
                    parse_answer(message, expected_index=0, choice_count=4)

    def test_rejects_missing_fields_non_object_and_wrong_type(self) -> None:
        invalid = (
            {"type": ANSWER},
            {"type": ANSWER, "question_index": 0},
            {"type": ANSWER, "choice": 0},
            {"question_index": 0, "choice": 0},
            {"type": JOIN, "question_index": 0, "choice": 0},
        )
        for message in invalid:
            with self.subTest(message=message):
                with self.assertRaises(MessageError):
                    parse_answer(message, expected_index=0, choice_count=4)

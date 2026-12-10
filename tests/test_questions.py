"""Tests for question-bank schema validation and demo data loading."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from common.config import (
    DEFAULT_QUESTIONS_PATH,
    MAX_TIME_LIMIT,
    MIN_TIME_LIMIT,
)
from server.questions import (
    Question,
    QuestionBankError,
    load_questions,
    parse_questions,
)


def valid_bank(**overrides: object) -> dict[str, object]:
    question: dict[str, object] = {
        "text": "What is a socket?",
        "choices": ["An endpoint", "A cable"],
        "correct": 0,
        "time_limit": 10,
    }
    question.update(overrides)
    return {"questions": [question]}


class ParseQuestionsTests(unittest.TestCase):
    def test_parses_and_trims_a_valid_question(self) -> None:
        questions = parse_questions(
            {
                "questions": [
                    {
                        "text": "  What is TCP?  ",
                        "choices": ["  A protocol  ", "A cable  "],
                        "correct": 0,
                        "time_limit": 15,
                    }
                ]
            }
        )

        self.assertEqual(
            questions,
            [
                Question(
                    text="What is TCP?",
                    choices=("A protocol", "A cable"),
                    correct=0,
                    time_limit=15,
                )
            ],
        )

    def test_accepts_two_and_four_choices(self) -> None:
        for count in (2, 4):
            with self.subTest(count=count):
                choices = [f"Choice {index}" for index in range(count)]
                questions = parse_questions(
                    valid_bank(choices=choices, correct=count - 1)
                )
                self.assertEqual(len(questions[0].choices), count)

    def test_rejects_invalid_top_level_payloads(self) -> None:
        cases = [
            (None, "must be a JSON object"),
            ([], "must be a JSON object"),
            ({}, "must contain a 'questions' list"),
            ({"questions": "not a list"}, "must contain a 'questions' list"),
            ({"questions": []}, "at least one question"),
        ]
        for payload, reason in cases:
            with self.subTest(payload=payload):
                with self.assertRaises(QuestionBankError) as caught:
                    parse_questions(payload)
                self.assertIn(reason, str(caught.exception))

    def test_rejects_invalid_question_fields(self) -> None:
        cases = [
            ({"questions": ["not an object"]}, "questions[0] must be an object"),
            (valid_bank(text=None), "questions[0].text must be a string"),
            (valid_bank(text="   "), "questions[0].text must not be empty"),
            (valid_bank(choices="A,B"), "questions[0].choices must be a list"),
            (valid_bank(choices=["Only one"]), "must contain 2-4 items"),
            (
                valid_bank(choices=["A", "B", "C", "D", "E"]),
                "must contain 2-4 items",
            ),
            (
                valid_bank(choices=["A", 2]),
                "questions[0].choices[1] must be a string",
            ),
            (
                valid_bank(choices=["A", "  "]),
                "questions[0].choices[1] must not be empty",
            ),
            (valid_bank(correct=None), "questions[0].correct must be an integer"),
            (valid_bank(correct=True), "questions[0].correct must be an integer"),
            (valid_bank(correct=2), "questions[0].correct must be between 0 and 1"),
            (valid_bank(correct=-1), "questions[0].correct must be between 0 and 1"),
            (valid_bank(time_limit=None), "questions[0].time_limit must be an integer"),
            (valid_bank(time_limit=10.0), "questions[0].time_limit must be an integer"),
            (
                valid_bank(time_limit=MIN_TIME_LIMIT - 1),
                f"between {MIN_TIME_LIMIT} and {MAX_TIME_LIMIT}",
            ),
            (
                valid_bank(time_limit=MAX_TIME_LIMIT + 1),
                f"between {MIN_TIME_LIMIT} and {MAX_TIME_LIMIT}",
            ),
        ]
        for payload, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaises(QuestionBankError) as caught:
                    parse_questions(payload)
                self.assertIn(reason, str(caught.exception))


class LoadQuestionsTests(unittest.TestCase):
    def test_loads_and_validates_the_demo_bank(self) -> None:
        questions = load_questions(DEFAULT_QUESTIONS_PATH)

        self.assertEqual(len(questions), 10)
        for question in questions:
            self.assertGreaterEqual(len(question.choices), 2)
            self.assertLessEqual(len(question.choices), 4)
            self.assertIn(question.correct, range(len(question.choices)))
            self.assertGreaterEqual(question.time_limit, MIN_TIME_LIMIT)
            self.assertLessEqual(question.time_limit, MAX_TIME_LIMIT)

    def test_loads_a_bank_from_disk(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "questions.json"
            path.write_text(json.dumps(valid_bank()), encoding="utf-8")

            questions = load_questions(path)

        self.assertEqual(questions[0].text, "What is a socket?")

    def test_missing_file_has_an_actionable_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.json"

            with self.assertRaises(QuestionBankError) as caught:
                load_questions(path)

        message = str(caught.exception)
        self.assertIn("Could not read question bank", message)
        self.assertIn(str(path), message)

    def test_invalid_json_includes_position(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("{", encoding="utf-8")

            with self.assertRaises(QuestionBankError) as caught:
                load_questions(path)

        message = str(caught.exception)
        self.assertIn("not valid JSON", message)
        self.assertIn("line 1", message)

    def test_non_utf8_file_has_a_clear_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "binary.json"
            path.write_bytes(b"\xff")

            with self.assertRaises(QuestionBankError) as caught:
                load_questions(path)

        self.assertIn("not valid UTF-8", str(caught.exception))

"""Load and validate the question bank used by the game loop.

The bank is a JSON object with a non-empty ``questions`` list. Validation is
strict and index-aware so a bad file fails at startup with a message that
points at the exact field instead of crashing mid-game.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from common.config import MAX_TIME_LIMIT, MIN_TIME_LIMIT

MIN_CHOICES = 2
MAX_CHOICES = 4


class QuestionBankError(Exception):
    """The question bank is missing, unreadable, or does not match the schema."""


@dataclass(frozen=True)
class Question:
    """One validated multiple-choice question."""

    text: str
    choices: tuple[str, ...]
    correct: int
    time_limit: int


def load_questions(path: str | Path) -> list[Question]:
    """Read and validate a question bank from ``path``."""
    bank_path = Path(path)
    try:
        with bank_path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
    except OSError as exc:
        raise QuestionBankError(
            f"Could not read question bank {bank_path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise QuestionBankError(
            f"Question bank {bank_path} is not valid JSON "
            f"(line {exc.lineno}, column {exc.colno})"
        ) from exc
    except UnicodeDecodeError as exc:
        raise QuestionBankError(
            f"Question bank {bank_path} is not valid UTF-8: {exc}"
        ) from exc
    return parse_questions(payload)


def parse_questions(payload: object) -> list[Question]:
    """Validate an already-decoded question-bank object."""
    if not isinstance(payload, dict):
        raise QuestionBankError("Question bank must be a JSON object")
    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, list):
        raise QuestionBankError("Question bank must contain a 'questions' list")
    if not raw_questions:
        raise QuestionBankError("Question bank must contain at least one question")
    return [
        _parse_question(raw_question, index)
        for index, raw_question in enumerate(raw_questions)
    ]


def _parse_question(raw: object, index: int) -> Question:
    where = f"questions[{index}]"
    if not isinstance(raw, dict):
        raise QuestionBankError(f"{where} must be an object")

    text = _required_text(raw.get("text"), f"{where}.text")

    raw_choices = raw.get("choices")
    if not isinstance(raw_choices, list):
        raise QuestionBankError(f"{where}.choices must be a list")
    if not MIN_CHOICES <= len(raw_choices) <= MAX_CHOICES:
        raise QuestionBankError(
            f"{where}.choices must contain {MIN_CHOICES}-{MAX_CHOICES} items"
        )
    choices = tuple(
        _required_text(choice, f"{where}.choices[{choice_index}]")
        for choice_index, choice in enumerate(raw_choices)
    )

    correct = raw.get("correct")
    if isinstance(correct, bool) or not isinstance(correct, int):
        raise QuestionBankError(f"{where}.correct must be an integer")
    if not 0 <= correct < len(choices):
        raise QuestionBankError(
            f"{where}.correct must be between 0 and {len(choices) - 1}"
        )

    time_limit = raw.get("time_limit")
    if isinstance(time_limit, bool) or not isinstance(time_limit, int):
        raise QuestionBankError(f"{where}.time_limit must be an integer")
    if not MIN_TIME_LIMIT <= time_limit <= MAX_TIME_LIMIT:
        raise QuestionBankError(
            f"{where}.time_limit must be between "
            f"{MIN_TIME_LIMIT} and {MAX_TIME_LIMIT} seconds"
        )

    return Question(
        text=text,
        choices=choices,
        correct=correct,
        time_limit=time_limit,
    )


def _required_text(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise QuestionBankError(f"{where} must be a string")
    trimmed = value.strip()
    if not trimmed:
        raise QuestionBankError(f"{where} must not be empty")
    return trimmed

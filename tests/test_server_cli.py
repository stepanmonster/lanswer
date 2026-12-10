"""CLI fail-fast tests for invalid question banks."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class QuestionBankCliTests(unittest.TestCase):
    def test_invalid_question_bank_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bank_path = Path(temp) / "questions.json"
            bank_path.write_text("{not valid json", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(PROJECT_ROOT / "server.py"),
                    "--questions",
                    str(bank_path),
                ],
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                timeout=30,
            )

        self.assertEqual(result.returncode, 2)
        self.assertIn("Question bank error", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

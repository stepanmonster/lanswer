"""Table-driven tests for the pure scoring function."""

from __future__ import annotations

import unittest

from server.scoring import calculate_points


class ScoringTests(unittest.TestCase):
    def test_points_follow_the_speed_formula(self) -> None:
        cases = [
            (0.0, 15.0, True, 1000),
            (3.0, 15.0, True, 820),
            (7.5, 15.0, True, 550),
            (15.0, 15.0, True, 100),
            (15.001, 15.0, True, 0),
            (0.0, 15.0, False, 0),
            (7.5, 15.0, False, 0),
            (-1.0, 15.0, True, 1000),
        ]
        for elapsed, limit, correct, expected in cases:
            with self.subTest(elapsed=elapsed, correct=correct):
                self.assertEqual(
                    calculate_points(elapsed, limit, correct),
                    expected,
                )

    def test_rejects_non_positive_time_limit_for_correct_answers(self) -> None:
        for limit in (0, -1):
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    calculate_points(0.0, limit, True)

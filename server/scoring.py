"""Pure server-side scoring for accepted answers."""

from __future__ import annotations

from common.config import SCORE_MAX, SCORE_MIN_CORRECT


def calculate_points(
    elapsed_seconds: float,
    time_limit: float,
    correct: bool,
) -> int:
    """Return points for one answer.

    Correct answers earn a 100-point floor plus up to 900 points for speed.
    Answers after the deadline and wrong answers earn zero. Negative elapsed
    values are clamped to the start of the round.
    """
    if not correct:
        return 0
    if time_limit <= 0:
        raise ValueError("time_limit must be positive")
    if elapsed_seconds > time_limit:
        return 0

    elapsed = max(0.0, elapsed_seconds)
    remaining_fraction = (time_limit - elapsed) / time_limit
    speed_bonus = round((SCORE_MAX - SCORE_MIN_CORRECT) * remaining_fraction)
    return SCORE_MIN_CORRECT + speed_bonus

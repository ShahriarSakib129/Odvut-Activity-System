"""Scoring consistency: the website and the Activity Bot MUST compute the exact
same Activity Score. If they ever diverge, the leaderboard and /top would
disagree."""
import random
from activity_web.app import score
from activity_bot.bot import calculate_score

# The original constants (kept in sync across both modules).
CAP_DAYS, CAP_HOURS, CAP_MSG = 20, 20, 500


def _row(active_days, seconds, messages):
    return {
        "active_days": active_days,
        "activity_time_seconds": seconds,
        "message_count": messages,
    }


def test_scoring_identical_across_modules():
    random.seed(42)
    for _ in range(500):
        days = random.randint(0, 40)            # beyond cap on purpose
        seconds = random.randint(0, 80 * 3600)  # beyond cap on purpose
        messages = random.randint(0, 1200)      # beyond cap on purpose
        row = _row(days, seconds, messages)
        web = score(row)
        bot = calculate_score(row)
        assert web == bot, f"score mismatch: web={web} bot={bot} row={row}"


def test_scoring_caps_and_weights():
    # 20 days, 20h, 500 messages => perfect 100.00
    assert score(_row(20, 20 * 3600, 500)) == 100.0
    # Zero activity => 0.00
    assert score(_row(0, 0, 0)) == 0.0
    # Over-cap should still cap at 100
    assert score(_row(999, 999 * 3600, 99999)) == 100.0
    # A mid sample matches manual calc
    row = _row(10, 5 * 3600, 250)
    expected = round(
        (10 / CAP_DAYS * 100) * 0.40
        + (5 / CAP_HOURS * 100) * 0.35
        + (250 / CAP_MSG * 100) * 0.25,
        2,
    )
    assert score(row) == expected

"""Pure statistics calculations for the SF SpeedRun dashboard.

No AppKit, no SQLite — every function here takes plain values and returns
plain values so the whole module is testable without launching anything.

Metric definitions (fixed by the product spec — keep consistent everywhere):
  word_count          whitespace-delimited words in the final inserted text
  dictation_wpm       word_count / (recording_seconds / 60)
  average_wpm         total successful words / total successful recording minutes
  time_saved_minutes  max(0, word_count / typing_baseline_wpm - recording_seconds / 60)
  usage day           a local calendar day with >= 1 successful dictation
  current streak      consecutive usage days ending today, or ending yesterday
                      if the user has not dictated today
"""
from datetime import date, timedelta

DEFAULT_TYPING_WPM = 40.0


def word_count(text: str) -> int:
    return len(text.split())


def qualifies(sample_count: int, min_seconds: float, sample_rate: int) -> bool:
    """A recording shorter than the configured minimum never becomes a
    dictation — no paste, no history, no effect on statistics."""
    return sample_count >= min_seconds * sample_rate


def dictation_wpm(words: int, recording_seconds: float) -> float:
    if recording_seconds <= 0:
        return 0.0
    return words / (recording_seconds / 60.0)


def average_wpm(total_words: int, total_recording_seconds: float) -> float:
    """Weighted average: total words over total minutes — NOT a mean of per-
    dictation WPMs, which would let two-word bursts distort the number."""
    if total_recording_seconds <= 0:
        return 0.0
    return total_words / (total_recording_seconds / 60.0)


def time_saved_minutes(
    words: int, recording_seconds: float, typing_wpm: float = DEFAULT_TYPING_WPM
) -> float:
    if typing_wpm <= 0:
        return 0.0
    return max(0.0, words / typing_wpm - recording_seconds / 60.0)


def current_streak(usage_days: set[date], today: date) -> int:
    """Consecutive usage days ending today — or ending yesterday if the user
    hasn't dictated yet today (this morning's zero shouldn't kill the streak)."""
    if today in usage_days:
        anchor = today
    elif today - timedelta(days=1) in usage_days:
        anchor = today - timedelta(days=1)
    else:
        return 0
    streak = 0
    day = anchor
    while day in usage_days:
        streak += 1
        day -= timedelta(days=1)
    return streak


def daily_series(day_totals: dict[date, int], today: date, days: int = 14) -> list[tuple[date, int]]:
    """Word totals for the trailing `days` calendar days ending today,
    oldest first, with empty days included as zero."""
    start = today - timedelta(days=days - 1)
    return [
        (start + timedelta(days=i), day_totals.get(start + timedelta(days=i), 0))
        for i in range(days)
    ]


def format_duration(minutes: float) -> str:
    """Human form for the Time Saved card: '47 min', '3.2 hr'."""
    if minutes < 1:
        return f"{int(round(minutes * 60))} sec"
    if minutes < 60:
        return f"{int(round(minutes))} min"
    return f"{minutes / 60.0:.1f} hr"

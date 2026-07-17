"""Statistics math: WPM, weighted average, time saved, streaks, daily series.
Run with: python -m unittest discover tests
"""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flowlocal import stats


class WordCountTests(unittest.TestCase):
    def test_whitespace_delimited(self):
        self.assertEqual(stats.word_count("hello world"), 2)
        self.assertEqual(stats.word_count("  spaced   out\ttabs\nnewlines  "), 4)
        self.assertEqual(stats.word_count(""), 0)
        self.assertEqual(stats.word_count("one"), 1)
        # punctuation sticks to its word — still whitespace-delimited
        self.assertEqual(stats.word_count("Well, that's three."), 3)


class WpmTests(unittest.TestCase):
    def test_dictation_wpm(self):
        # 30 words in 30 seconds = 60 WPM
        self.assertAlmostEqual(stats.dictation_wpm(30, 30.0), 60.0)
        # 10 words in 5 seconds = 120 WPM
        self.assertAlmostEqual(stats.dictation_wpm(10, 5.0), 120.0)

    def test_zero_duration_is_zero_not_crash(self):
        self.assertEqual(stats.dictation_wpm(10, 0.0), 0.0)
        self.assertEqual(stats.dictation_wpm(10, -1.0), 0.0)

    def test_average_wpm_is_weighted(self):
        # 100 words in 60s and 2 words in 1s:
        # weighted = 102 words / 61s = ~100.3 WPM — NOT the 110 a naive
        # mean of per-dictation WPMs (100 and 120) would claim.
        total_words, total_seconds = 102, 61.0
        self.assertAlmostEqual(
            stats.average_wpm(total_words, total_seconds), 102 / (61 / 60), places=5
        )

    def test_average_wpm_empty_history(self):
        self.assertEqual(stats.average_wpm(0, 0.0), 0.0)


class TimeSavedTests(unittest.TestCase):
    def test_basic_saving(self):
        # 80 words at 40 WPM typing = 2 min typing; spoken in 30 s => saved 1.5 min
        self.assertAlmostEqual(stats.time_saved_minutes(80, 30.0, 40.0), 1.5)

    def test_never_negative(self):
        # 2 words typed in 3 s vs spoken over 60 s -> clamped at zero
        self.assertEqual(stats.time_saved_minutes(2, 60.0, 40.0), 0.0)

    def test_default_baseline_is_40(self):
        self.assertAlmostEqual(stats.time_saved_minutes(40, 0.0), 1.0)

    def test_invalid_baseline(self):
        self.assertEqual(stats.time_saved_minutes(100, 10.0, 0.0), 0.0)


class StreakTests(unittest.TestCase):
    today = date(2026, 7, 16)

    def d(self, *offsets):
        from datetime import timedelta

        return {self.today - timedelta(days=o) for o in offsets}

    def test_no_usage(self):
        self.assertEqual(stats.current_streak(set(), self.today), 0)

    def test_streak_ending_today(self):
        self.assertEqual(stats.current_streak(self.d(0, 1, 2), self.today), 3)

    def test_streak_ending_yesterday_still_counts(self):
        # hasn't dictated *yet* today — streak survives the morning
        self.assertEqual(stats.current_streak(self.d(1, 2, 3), self.today), 3)

    def test_gap_breaks_streak(self):
        self.assertEqual(stats.current_streak(self.d(0, 2, 3), self.today), 1)

    def test_usage_two_days_ago_is_broken(self):
        self.assertEqual(stats.current_streak(self.d(2, 3, 4), self.today), 0)

    def test_single_day(self):
        self.assertEqual(stats.current_streak(self.d(0), self.today), 1)


class DailySeriesTests(unittest.TestCase):
    today = date(2026, 7, 16)

    def test_fourteen_days_with_zero_fill(self):
        totals = {date(2026, 7, 16): 120, date(2026, 7, 10): 40}
        series = stats.daily_series(totals, self.today, days=14)
        self.assertEqual(len(series), 14)
        self.assertEqual(series[0][0], date(2026, 7, 3))  # oldest first
        self.assertEqual(series[-1], (date(2026, 7, 16), 120))
        self.assertEqual(dict(series)[date(2026, 7, 10)], 40)
        # every other day present and zero
        self.assertEqual(sum(v for _, v in series), 160)

    def test_days_outside_window_excluded(self):
        totals = {date(2026, 6, 1): 999}
        series = stats.daily_series(totals, self.today, days=14)
        self.assertEqual(sum(v for _, v in series), 0)


class QualifiesTests(unittest.TestCase):
    """Recordings below the minimum duration must never count."""

    def test_too_short_is_rejected(self):
        self.assertFalse(stats.qualifies(1000, 0.25, 16000))  # 62 ms

    def test_long_enough_passes(self):
        self.assertTrue(stats.qualifies(8000, 0.25, 16000))  # 500 ms

    def test_boundary(self):
        self.assertTrue(stats.qualifies(4000, 0.25, 16000))  # exactly 250 ms
        self.assertFalse(stats.qualifies(3999, 0.25, 16000))


if __name__ == "__main__":
    unittest.main()

"""Dictionary replacement semantics inside the Cleaner: word/phrase boundaries,
longer-phrase priority, and no re-matching inside replacement text.
Run with: python -m unittest discover tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flowlocal.cleanup import Cleaner


def clean(dictionary, text, fillers=()):
    return Cleaner(list(fillers), dictionary).clean(text)


class BoundaryTests(unittest.TestCase):
    def test_whole_word_replaced(self):
        self.assertEqual(clean({"a pie": "API"}, "call a pie now"), "Call API now")

    def test_never_inside_a_larger_word(self):
        # 'a pie' must not fire inside 'apiece'; 'pie' alone untouched
        self.assertEqual(clean({"pie": "PIE"}, "an apiece bargain"), "An apiece bargain")
        self.assertEqual(clean({"um": "!!"}, "summer plans"), "Summer plans")

    def test_case_insensitive_matching(self):
        self.assertEqual(clean({"wispr flow": "Wispr Flow"}, "WISPR FLOW is neat"), "Wispr Flow is neat")

    def test_punctuation_adjacent_matches(self):
        self.assertEqual(clean({"a pie": "API"}, "we love a pie."), "We love API.")

    def test_hyphenated_words_protected(self):
        # boundary treats '-' as a word char, so 'um' inside 'umbrella-adjacent' stays
        self.assertEqual(
            clean({"um": "!!"}, "the summit was umbrella-adjacent."),
            "The summit was umbrella-adjacent.",
        )


class PriorityTests(unittest.TestCase):
    def test_longer_phrase_wins_over_shorter_overlap(self):
        d = {"flow": "FLOW-SHORT", "wispr flow": "Wispr Flow"}
        self.assertEqual(clean(d, "i use wispr flow daily"), "I use Wispr Flow daily")

    def test_shorter_entry_still_works_alone(self):
        d = {"flow": "Flow™", "wispr flow": "Wispr Flow"}
        self.assertEqual(clean(d, "go with the flow"), "Go with the Flow™")

    def test_no_rematch_inside_replacement(self):
        # after 'wispr flow' -> 'Wispr Flow', the shorter 'flow' entry must NOT
        # fire again inside the replacement text
        d = {"wispr flow": "Wispr Flow", "flow": "FlowLocal"}
        self.assertEqual(clean(d, "try wispr flow"), "Try Wispr Flow")

    def test_replacement_containing_other_key(self):
        d = {"sf": "SF SpeedRun", "speed run": "SpeedRun"}
        self.assertEqual(clean(d, "open sf today"), "Open SF SpeedRun today")


class CombinedWithFillersTests(unittest.TestCase):
    def test_fillers_removed_then_dictionary_applied(self):
        self.assertEqual(
            clean({"a pie": "API"}, "um, ship a pie, uh, tonight", fillers=["um", "uh"]),
            "Ship API, tonight",
        )


if __name__ == "__main__":
    unittest.main()

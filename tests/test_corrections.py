"""Correction detection: pasted text vs edited field text -> dictionary suggestion.
Run with: python -m unittest discover tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flowlocal.corrections import find_correction


class FindCorrectionTests(unittest.TestCase):
    def test_unedited_text_is_no_suggestion(self):
        t = "Send it to Evan Hinesman today."
        self.assertIsNone(find_correction(t, t))
        self.assertIsNone(find_correction(t, f"Earlier notes.\n{t}\nMore notes."))

    def test_single_word_fix(self):
        self.assertEqual(
            find_correction(
                "Send it to Evan Heinsman today.",
                "Send it to Evan Hinesman today.",
            ),
            ("Heinsman", "Hinesman"),
        )

    def test_case_only_fix_is_valid(self):
        self.assertEqual(
            find_correction("call the api endpoint", "call the API endpoint"),
            ("api", "API"),
        )

    def test_two_word_phrase_fix(self):
        self.assertEqual(
            find_correction(
                "we use wisper floe every day",
                "we use Wispr Flow every day",
            ),
            ("wisper floe", "Wispr Flow"),
        )

    def test_pasted_text_embedded_in_larger_document(self):
        doc = (
            "Meeting notes from Tuesday.\n\n"
            "Send the report to Evan Hinesman today.\n\n"
            "Next steps: follow up Friday."
        )
        self.assertEqual(
            find_correction("Send the report to Evan Heinsman today.", doc),
            ("Heinsman", "Hinesman"),
        )

    def test_punctuation_stripped_from_suggestion(self):
        self.assertEqual(
            find_correction("Ask for evan heinsman, please.", "Ask for Evan Hinesman, please."),
            ("evan heinsman", "Evan Hinesman"),
        )

    def test_multiple_edits_rejected(self):
        self.assertIsNone(
            find_correction(
                "the quick brown fox jumps over the lazy dog",
                "the slow brown fox jumps over the sleepy dog",
            )
        )

    def test_deletion_rejected(self):
        self.assertIsNone(
            find_correction("please send the full report", "please send the report")
        )

    def test_interior_insertion_rejected(self):
        self.assertIsNone(
            find_correction("send the report", "send the quarterly full report today maybe")
        )

    def test_long_phrase_rejected(self):
        self.assertIsNone(
            find_correction(
                "alpha beta gamma delta epsilon zeta",
                "one two three four five six",
            )
        )

    def test_rewrite_rejected(self):
        self.assertIsNone(
            find_correction(
                "schedule the claims review for tuesday",
                "we should probably meet about claims sometime next week instead",
            )
        )

    def test_punctuation_only_change_rejected(self):
        self.assertIsNone(find_correction("hello world.", "hello world!"))

    def test_empty_inputs(self):
        self.assertIsNone(find_correction("", "something"))
        self.assertIsNone(find_correction("something", ""))

    def test_huge_document_bails_out(self):
        # Dictating into a large document: the field text is the whole document.
        # The diff would be quadratic and the result meaningless — must bail.
        doc = "lorem ipsum dolor sit amet " * 500
        self.assertIsNone(find_correction("send the report to evan", doc))

    def test_moderate_surrounding_text_still_works(self):
        # Under the extra-words cap, embedded corrections keep working.
        before = "word " * 40
        after = "word " * 40
        self.assertEqual(
            find_correction(
                "Send it to Evan Heinsman today.",
                f"{before}Send it to Evan Hinesman today. {after}",
            ),
            ("Heinsman", "Hinesman"),
        )


if __name__ == "__main__":
    unittest.main()

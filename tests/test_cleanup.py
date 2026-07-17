"""Original cleanup cases. Run directly (python3 tests/test_cleanup.py) for the
script-style report, or via python -m unittest discover tests."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flowlocal.cleanup import Cleaner
from flowlocal.settings import load_config, load_dictionary

cleaner = Cleaner(load_config()["remove_fillers"], load_dictionary())

CASES = [
    # filler words stripped, sentence still reads
    ("Um, so I think, uh, we should ship it.", "So I think, we should ship it."),
    # fillers inside real words are untouched; dictionary applies
    ("this is about wispr flow and summer plans.", "This is about Wispr Flow and summer plans."),
    # leading filler with ellipsis
    ("Uh... hello?", "Hello?"),
    # 'um' inside hyphenated word survives
    ("The summit was umbrella-adjacent.", "The summit was umbrella-adjacent."),
    # dictionary fixes a misheard name, capitalizes first letter
    ("send it to evan heinsman today", "Send it to Evan Hinesman today"),
    # nothing but filler -> empty (app skips pasting empty text)
    ("  hmm.  ", ""),
    # double-space and space-before-punctuation artifacts
    ("hello ,  world .", "Hello, world."),
]


class CleanupCases(unittest.TestCase):
    def test_cases(self):
        for raw, want in CASES:
            with self.subTest(raw=raw):
                self.assertEqual(cleaner.clean(raw), want)


class SentenceStartCasing(unittest.TestCase):
    """Sentence capitalization must not clobber a dictionary replacement whose
    deliberate casing starts lowercase (regression: 'iphone' -> 'IPhone')."""

    def test_lowercase_leading_replacement_survives_at_sentence_start(self):
        c = Cleaner([], {"iphone": "iPhone", "ffmpeg": "ffmpeg"})
        self.assertEqual(c.clean("iphone is great"), "iPhone is great")
        self.assertEqual(c.clean("ffmpeg decodes it"), "ffmpeg decodes it")

    def test_replacement_mid_sentence_unchanged(self):
        c = Cleaner([], {"iphone": "iPhone"})
        self.assertEqual(c.clean("my iphone is great"), "My iPhone is great")

    def test_plain_capitalization_still_applies(self):
        c = Cleaner([], {"iphone": "iPhone"})
        self.assertEqual(c.clean("hello world"), "Hello world")

    def test_uppercase_replacement_at_start_still_works(self):
        c = Cleaner([], {"wispr flow": "Wispr Flow"})
        self.assertEqual(c.clean("wispr flow rocks"), "Wispr Flow rocks")

    def test_leading_filler_then_lowercase_replacement(self):
        c = Cleaner(["um"], {"iphone": "iPhone"})
        self.assertEqual(c.clean("um, iphone is great"), "iPhone is great")


if __name__ == "__main__":
    failed = 0
    for raw, want in CASES:
        got = cleaner.clean(raw)
        status = "PASS" if got == want else "FAIL"
        failed += status == "FAIL"
        print(f"{status}: {raw!r} -> {got!r}" + ("" if status == "PASS" else f"  (wanted {want!r})"))
    print(f"\n{len(CASES) - failed}/{len(CASES)} passed")
    sys.exit(1 if failed else 0)

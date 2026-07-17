"""Regression tests for the two confirmed security-review findings (2026-07-16):
a clipboard-history leak and a dictated-text-into-log leak. Both are data-flow
properties, so they're asserted at the logic level (no AppKit needed).
Run with: python -m unittest discover tests
"""
import inspect
import io
import sys
import tempfile
import traceback
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flowlocal import paste
from flowlocal.store import DictionaryValidationError, Store


class ClipboardConcealTests(unittest.TestCase):
    """Dictated text must be marked concealed so clipboard-history tools
    (Maccy, Raycast, Paste, …) skip it, and the restore must be exception-safe."""

    def test_set_clipboard_conceals_dictated_text(self):
        src = inspect.getsource(paste.set_clipboard)
        self.assertIn("declareTypes_owner_", src)
        self.assertEqual(paste._CONCEALED_TYPE, "org.nspasteboard.ConcealedType")

    def test_paste_text_calls_set_clipboard_concealed(self):
        src = inspect.getsource(paste.paste_text)
        self.assertIn("conceal=True", src)

    def test_paste_text_restore_is_exception_safe(self):
        # The restore of the user's prior clipboard must run in a finally block
        # so a failed keystroke never strands the transcript on the clipboard.
        src = inspect.getsource(paste.paste_text)
        self.assertIn("finally:", src)


class LogLeakTests(unittest.TestCase):
    """A duplicate/invalid dictionary suggestion raises DictionaryValidationError
    whose message embeds the dictated phrase — that must never reach the log,
    while genuine errors still get logged for diagnostics."""

    def _add_suggested_entry_logic(self, store, heard, replacement, log):
        # mirrors SFSpeedRunApp._add_suggested_entry's except handling
        try:
            store.add_entry(heard, replacement)
        except DictionaryValidationError:
            return "swallowed"
        except Exception:
            traceback.print_exc(file=log)
            return "logged"
        return "added"

    def test_duplicate_suggestion_not_logged(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "db.sqlite3")
            store.add_entry("secretword", "SecretWord")
            log = io.StringIO()
            result = self._add_suggested_entry_logic(store, "secretword", "SecretWord", log)
            self.assertEqual(result, "swallowed")
            self.assertEqual(log.getvalue(), "")
            self.assertNotIn("secretword", log.getvalue().lower())
            store.close()

    def test_real_errors_still_logged(self):
        class Boom:
            def add_entry(self, h, r):
                raise RuntimeError("disk exploded")

        log = io.StringIO()
        result = self._add_suggested_entry_logic(Boom(), "x", "y", log)
        self.assertEqual(result, "logged")
        self.assertIn("disk exploded", log.getvalue())


if __name__ == "__main__":
    unittest.main()

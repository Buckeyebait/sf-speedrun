"""SQLite store: initialization, migration, dictation history, dictionary CRUD.
Run with: python -m unittest discover tests
"""
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flowlocal.store import SCHEMA_VERSION, DictionaryValidationError, Store


class StoreInitTests(unittest.TestCase):
    def test_fresh_database_reaches_current_schema(self):
        store = Store(":memory:")
        self.assertEqual(store.schema_version, SCHEMA_VERSION)
        store.close()

    def test_data_survives_reopen_and_remigration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sqlite3"
            store = Store(path)
            store.add_dictation("hello world", 2, 1.5, 80.0, 0.4, "push_to_talk")
            store.close()
            # Reopening runs _migrate again — must be a no-op, not a wipe.
            store2 = Store(path)
            self.assertEqual(store2.schema_version, SCHEMA_VERSION)
            self.assertEqual(len(store2.recent_dictations()), 1)
            store2.close()

    def test_failed_migration_rolls_back_cleanly(self):
        """A migration that dies partway must leave no trace, so the next
        launch can migrate again instead of hitting 'table already exists'."""
        from flowlocal import store as store_mod

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "partial.sqlite3"
            broken = store_mod.MIGRATIONS[0] + "; CREATE TABLE oops (nonsense syntax!!"
            original = store_mod.MIGRATIONS[0]
            store_mod.MIGRATIONS[0] = broken
            try:
                with self.assertRaises(sqlite3.OperationalError):
                    Store(path)
            finally:
                store_mod.MIGRATIONS[0] = original
            # retry with the fixed migration: must succeed, not "already exists"
            store = Store(path)
            self.assertEqual(store.schema_version, SCHEMA_VERSION)
            store.close()

    def test_newer_schema_is_refused_not_destroyed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "future.sqlite3"
            conn = sqlite3.connect(path)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 5}")
            conn.commit()
            conn.close()
            with self.assertRaises(RuntimeError):
                Store(path)

    def test_mode_is_constrained(self):
        store = Store(":memory:")
        with self.assertRaises(sqlite3.IntegrityError):
            store.add_dictation("x", 1, 1.0, 60.0, 0.1, "telepathy")
        store.close()


class DictationHistoryTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def tearDown(self):
        self.store.close()

    def add(self, text="hello world", words=2, seconds=1.0, when=None):
        return self.store.add_dictation(
            text, words, seconds, words / (seconds / 60), 0.3, "push_to_talk", created_at=when
        )

    def test_add_and_recent_order(self):
        self.add(text="first")
        self.add(text="second")
        recent = self.store.recent_dictations()
        self.assertEqual([r["transcript"] for r in recent], ["second", "first"])

    def test_totals(self):
        self.add(words=10, seconds=5.0)
        self.add(words=20, seconds=10.0)
        words, seconds = self.store.totals()
        self.assertEqual(words, 30)
        self.assertAlmostEqual(seconds, 15.0)

    def test_totals_empty(self):
        self.assertEqual(self.store.totals(), (0, 0.0))

    def test_only_recorded_dictations_affect_statistics(self):
        """Cancelled/failed/too-short recordings never reach add_dictation —
        the store must reflect exactly what was added and nothing else."""
        self.add(words=5, seconds=2.0)
        # (a cancelled recording adds nothing)
        words, _ = self.store.totals()
        self.assertEqual(words, 5)
        self.assertEqual(len(self.store.recent_dictations()), 1)

    def test_delete_single(self):
        keep = self.add(text="keep")
        drop = self.add(text="drop")
        self.store.delete_dictation(drop)
        recent = self.store.recent_dictations()
        self.assertEqual([r["id"] for r in recent], [keep])

    def test_delete_all_history(self):
        self.add()
        self.add()
        self.store.delete_all_history()
        self.assertEqual(self.store.totals(), (0, 0.0))
        self.assertEqual(self.store.recent_dictations(), [])

    def test_usage_days_and_day_totals(self):
        self.add(words=10, when=datetime(2026, 7, 15, 9, 0))
        self.add(words=5, when=datetime(2026, 7, 15, 18, 0))
        self.add(words=7, when=datetime(2026, 7, 16, 8, 0))
        self.assertEqual(self.store.usage_days(), {date(2026, 7, 15), date(2026, 7, 16)})
        totals = self.store.day_totals()
        self.assertEqual(totals[date(2026, 7, 15)], 15)
        self.assertEqual(totals[date(2026, 7, 16)], 7)

    def test_day_totals_since_bounds_the_scan(self):
        self.add(words=10, when=datetime(2026, 7, 1, 9, 0))
        self.add(words=5, when=datetime(2026, 7, 15, 18, 0))
        self.add(words=7, when=datetime(2026, 7, 16, 8, 0))
        totals = self.store.day_totals(since=date(2026, 7, 15))
        self.assertEqual(totals, {date(2026, 7, 15): 5, date(2026, 7, 16): 7})

    def test_summary_matches_python_side_metrics(self):
        """The dashboard's SQL aggregate must agree with the tested pure-Python
        metric definitions, including the per-dictation zero clamp."""
        from flowlocal import stats

        typing_wpm = 40.0
        # (words, seconds): the second entry SAVES nothing (slower than typing)
        # and must be clamped at zero per-dictation, not netted against others.
        rows = [(100, 30.0), (2, 120.0), (40, 12.5)]
        for words, seconds in rows:
            self.add(words=words, seconds=seconds)
        s = self.store.summary(typing_wpm)
        self.assertEqual(s["count"], 3)
        self.assertEqual(s["words"], 142)
        self.assertAlmostEqual(s["seconds"], 162.5)
        expected_saved = sum(
            stats.time_saved_minutes(w, sec, typing_wpm) for w, sec in rows
        )
        self.assertGreater(expected_saved, 0)
        self.assertAlmostEqual(s["saved_minutes"], expected_saved, places=9)

    def test_summary_empty(self):
        s = self.store.summary(40.0)
        self.assertEqual(
            s, {"count": 0, "words": 0, "seconds": 0.0, "saved_minutes": 0.0}
        )


class DictionaryCrudTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def tearDown(self):
        self.store.close()

    def test_add_and_list(self):
        self.store.add_entry("a pie", "API")
        entries = self.store.dictionary_entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["heard"], "a pie")
        self.assertEqual(entries[0]["replacement"], "API")

    def test_case_insensitive_duplicate_rejected(self):
        self.store.add_entry("Wispr Flow", "Wispr Flow")
        with self.assertRaises(DictionaryValidationError):
            self.store.add_entry("wispr flow", "something else")

    def test_non_ascii_duplicate_rejected(self):
        # SQLite's NOCASE only folds ASCII — the store must catch these too
        self.store.add_entry("café", "Cafe")
        with self.assertRaises(DictionaryValidationError):
            self.store.add_entry("CAFÉ", "collision")

    def test_update(self):
        entry_id = self.store.add_entry("evan heinsman", "Evan Hinesman")
        self.store.update_entry(entry_id, "evan heinsman", "Evan H. Hinesman")
        self.assertEqual(
            self.store.dictionary_as_dict()["evan heinsman"], "Evan H. Hinesman"
        )

    def test_update_into_duplicate_rejected(self):
        self.store.add_entry("a pie", "API")
        other = self.store.add_entry("gooey", "GUI")
        with self.assertRaises(DictionaryValidationError):
            self.store.update_entry(other, "A PIE", "collision")

    def test_update_missing_entry(self):
        with self.assertRaises(DictionaryValidationError):
            self.store.update_entry(9999, "ghost", "entry")

    def test_delete(self):
        entry_id = self.store.add_entry("a pie", "API")
        self.store.delete_entry(entry_id)
        self.assertEqual(self.store.dictionary_entries(), [])

    def test_blank_fields_rejected(self):
        for heard, repl in [("", "x"), ("x", ""), ("   ", "x"), ("x", "   ")]:
            with self.assertRaises(DictionaryValidationError):
                self.store.add_entry(heard, repl)

    def test_sixty_char_limit(self):
        self.store.add_entry("a" * 60, "fine")
        with self.assertRaises(DictionaryValidationError):
            self.store.add_entry("b" * 61, "too long")
        with self.assertRaises(DictionaryValidationError):
            self.store.add_entry("fine2", "c" * 61)

    def test_search(self):
        self.store.add_entry("a pie", "API")
        self.store.add_entry("gooey", "GUI")
        hits = self.store.dictionary_entries("pie")
        self.assertEqual([e["heard"] for e in hits], ["a pie"])
        # search matches replacements too
        hits = self.store.dictionary_entries("GUI")
        self.assertEqual([e["heard"] for e in hits], ["gooey"])

    def test_search_treats_like_wildcards_literally(self):
        self.store.add_entry("a pie", "API")
        self.store.add_entry("under_score", "underscore")
        self.store.add_entry("100%", "one hundred percent")
        self.assertEqual(
            [e["heard"] for e in self.store.dictionary_entries("_")], ["under_score"]
        )
        self.assertEqual(
            [e["heard"] for e in self.store.dictionary_entries("%")], ["100%"]
        )

    def test_export_roundtrip(self):
        import json

        self.store.add_entry("a pie", "API")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "export.json"
            self.store.export_dictionary(out)
            self.assertEqual(json.loads(out.read_text()), {"a pie": "API"})


if __name__ == "__main__":
    unittest.main()

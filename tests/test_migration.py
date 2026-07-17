"""First-launch migration: legacy config.json -> Settings, dictionary.json -> SQLite.
Run with: python -m unittest discover tests
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flowlocal.settings import DEFAULTS, Settings
from flowlocal.store import Store


class SettingsMigrationTests(unittest.TestCase):
    def make(self, legacy: dict | None, existing: dict | None = None):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        legacy_path = base / "config.json"
        settings_path = base / "settings.json"
        if legacy is not None:
            legacy_path.write_text(json.dumps(legacy))
        if existing is not None:
            settings_path.write_text(json.dumps(existing))
        return Settings(path=settings_path, legacy_config=legacy_path), settings_path

    def tearDown(self):
        self.tmp.cleanup()

    def test_legacy_values_imported_on_first_launch(self):
        s, path = self.make(
            {
                "hotkey": "f19",
                "model": "some/model",
                "restore_clipboard": False,
                "sounds": False,
                "min_seconds": 0.5,
                "remove_fillers": ["um", "uh"],
            }
        )
        self.assertEqual(s["hotkey"], "f19")
        self.assertEqual(s["model"], "some/model")
        self.assertFalse(s["restore_clipboard"])
        self.assertFalse(s["sounds"])
        self.assertEqual(s["min_seconds"], 0.5)
        # legacy filler LIST becomes word list + enabled flag
        self.assertEqual(s["filler_words"], ["um", "uh"])
        self.assertTrue(s["remove_fillers"])
        # and the imported settings were persisted to the new location
        self.assertTrue(path.exists())
        self.assertEqual(json.loads(path.read_text())["hotkey"], "f19")

    def test_empty_legacy_filler_list_disables_removal(self):
        s, _ = self.make({"remove_fillers": []})
        self.assertFalse(s["remove_fillers"])

    def test_defaults_when_no_legacy_config(self):
        s, path = self.make(None)
        self.assertEqual(s.data["hotkey"], DEFAULTS["hotkey"])
        self.assertTrue(path.exists())

    def test_existing_settings_win_over_legacy(self):
        s, _ = self.make({"hotkey": "f19"}, existing={"hotkey": "cmd_r"})
        self.assertEqual(s["hotkey"], "cmd_r")

    def test_unknown_keys_in_settings_file_ignored(self):
        s, _ = self.make(None, existing={"hotkey": "f18", "evil_key": True})
        self.assertEqual(s["hotkey"], "f18")
        self.assertNotIn("evil_key", s.data)

    def test_corrupt_settings_file_falls_back_to_defaults(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        settings_path = base / "settings.json"
        settings_path.write_text("{not json")
        s = Settings(path=settings_path, legacy_config=base / "missing.json")
        self.assertEqual(s["hotkey"], DEFAULTS["hotkey"])

    def test_active_fillers_respects_toggle(self):
        s, _ = self.make(None)
        s.set("filler_words", ["um"])
        s.set("remove_fillers", False)
        self.assertEqual(s.active_fillers, [])
        s.set("remove_fillers", True)
        self.assertEqual(s.active_fillers, ["um"])


class DictionaryImportTests(unittest.TestCase):
    def test_import_from_json(self):
        store = Store(":memory:")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "dictionary.json"
            src.write_text(json.dumps({"wispr flow": "Wispr Flow", "a pie": "API"}))
            imported = store.import_dictionary_json(src)
        self.assertEqual(imported, 2)
        self.assertEqual(
            store.dictionary_as_dict(), {"wispr flow": "Wispr Flow", "a pie": "API"}
        )
        store.close()

    def test_import_skips_collisions_and_junk(self):
        store = Store(":memory:")
        store.add_entry("A Pie", "API")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "dictionary.json"
            src.write_text(json.dumps({"a pie": "collision", "ok": "fine", "bad": 42}))
            imported = store.import_dictionary_json(src)
        self.assertEqual(imported, 1)  # only 'ok'
        self.assertEqual(store.dictionary_as_dict()["A Pie"], "API")
        store.close()

    def test_import_missing_or_corrupt_file(self):
        store = Store(":memory:")
        self.assertEqual(store.import_dictionary_json("/nonexistent/dictionary.json"), 0)
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{broken")
            self.assertEqual(store.import_dictionary_json(bad), 0)
        store.close()


if __name__ == "__main__":
    unittest.main()

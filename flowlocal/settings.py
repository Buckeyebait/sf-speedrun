"""Settings for SF SpeedRun.

Canonical store: ~/Library/Application Support/SF SpeedRun/settings.json.
On first launch, values are imported from the legacy FlowLocal config.json in
the project root so existing behavior is preserved.

The legacy load_config()/load_dictionary() helpers remain for the original
cleanup tests and the --check pipeline probe.
"""
import json
from pathlib import Path

from . import paths

PROJECT_ROOT = paths.PROJECT_ROOT

DEFAULT_FILLERS = ["um", "umm", "uhm", "uh", "uhh", "er", "erm", "mhm", "hmm"]

DEFAULTS = {
    "hotkey": "alt_r",              # push-to-talk: hold to record
    "handsfree_hotkey": "cmd_r",    # tap to start, tap again to stop
    "model": "mlx-community/parakeet-tdt-0.6b-v3",
    "remove_fillers": True,
    "filler_words": DEFAULT_FILLERS,
    "restore_clipboard": True,
    "sounds": True,
    "min_seconds": 0.25,
    "max_seconds": 300.0,           # auto-stop cap: a forgotten hands-free session
                                    # must not record (and then transcribe) forever
    "typing_wpm": 40.0,             # typing-speed baseline for time-saved
    "save_history": True,
    "suggest_corrections": True,    # offer dictionary entries when a dictation is edited
}


class Settings:
    """Dict-style settings with persistence. `path` is injectable for tests."""

    def __init__(self, path: Path | None = None, legacy_config: Path | None = None):
        self._path = path if path is not None else paths.settings_path()
        self.data = dict(DEFAULTS)
        if self._path.exists():
            self._load()
        else:
            self._import_legacy(
                legacy_config if legacy_config is not None else paths.legacy_config_path()
            )
            self.save()

    def _load(self):
        try:
            stored = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return  # unreadable settings file -> run on defaults, don't crash
        self.data.update({k: v for k, v in stored.items() if k in DEFAULTS})

    def _import_legacy(self, legacy_path: Path):
        """Map the old FlowLocal config.json onto the new keys."""
        if not legacy_path.exists():
            return
        try:
            old = json.loads(legacy_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        for key in ("hotkey", "model", "restore_clipboard", "sounds", "min_seconds"):
            if key in old:
                self.data[key] = old[key]
        # Old format: remove_fillers was the word list itself.
        legacy_fillers = old.get("remove_fillers")
        if isinstance(legacy_fillers, list):
            self.data["filler_words"] = legacy_fillers
            self.data["remove_fillers"] = bool(legacy_fillers)

    def save(self):
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
        except OSError:
            pass  # read-only disk shouldn't take down dictation

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value
        self.save()

    @property
    def active_fillers(self) -> list[str]:
        return self.data["filler_words"] if self.data["remove_fillers"] else []


# -- legacy helpers (original tests + --check probe) ---------------------------

LEGACY_DEFAULTS = {
    "hotkey": "alt_r",
    "model": "mlx-community/parakeet-tdt-0.6b-v3",
    "remove_fillers": DEFAULT_FILLERS,
    "restore_clipboard": True,
    "sounds": True,
    "min_seconds": 0.25,
}


def load_config() -> dict:
    config = dict(LEGACY_DEFAULTS)
    path = PROJECT_ROOT / "config.json"
    if path.exists():
        config.update(json.loads(path.read_text()))
    return config


def load_dictionary() -> dict:
    path = PROJECT_ROOT / "dictionary.json"
    if path.exists():
        return json.loads(path.read_text())
    return {}

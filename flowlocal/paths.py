"""Canonical on-disk locations for SF SpeedRun.

Everything the app persists lives under one Application Support directory so
"local-first" is auditable at a glance: one folder, one database, one log.
"""
import os
from pathlib import Path

APP_NAME = "SF SpeedRun"
BUNDLE_ID = "com.evanhinesman.sfspeedrun"

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def bundled_resource(*parts) -> Path:
    """Location of a file this app ships (logo, vendored ffmpeg) — inside a
    py2app bundle (alias or standalone) that's Contents/Resources, found via
    RESOURCEPATH, which py2app's boot process always sets before any app code
    runs. Outside a bundle (dev `python -m flowlocal`) it's the project's
    assets/ directory."""
    resource_path = os.environ.get("RESOURCEPATH")
    base = Path(resource_path) if resource_path else PROJECT_ROOT / "assets"
    return base.joinpath(*parts)


def app_support_dir() -> Path:
    d = Path.home() / "Library" / "Application Support" / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return app_support_dir() / "sfspeedrun.sqlite3"


def settings_path() -> Path:
    return app_support_dir() / "settings.json"


def log_path() -> Path:
    return Path.home() / "Library" / "Logs" / f"{APP_NAME}.log"


# Legacy FlowLocal locations, checked once on first launch for migration.
def legacy_config_path() -> Path:
    return PROJECT_ROOT / "config.json"


def legacy_dictionary_path() -> Path:
    return PROJECT_ROOT / "dictionary.json"

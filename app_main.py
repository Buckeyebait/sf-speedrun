"""Entry point for the py2app bundle. Kept tiny so py2app's dependency analysis
stays simple; the real work is in the flowlocal package (referenced in place via
py2app alias mode)."""
import builtins
import os
import sys
from pathlib import Path

# A GUI-launched app inherits no shell locale, so Python's default text encoding
# falls back to ASCII — and third-party libs (parakeet_mlx) call open() on UTF-8
# model configs and crash. PYTHONUTF8 via LSEnvironment doesn't reach py2app's
# embedded interpreter, and os.environ is too late to change the default. So force
# text-mode open() to UTF-8 process-wide, before anything else imports.
_orig_open = builtins.open


def _utf8_open(file, mode="r", buffering=-1, encoding=None, *args, **kwargs):
    if "b" not in mode and encoding is None:
        encoding = "utf-8"
    return _orig_open(file, mode, buffering, encoding, *args, **kwargs)


builtins.open = _utf8_open

# LaunchServices hands bundled apps a minimal PATH. parakeet-mlx shells out to
# `ffmpeg` for every transcription (it has no fallback decoder — verified in
# parakeet_mlx/audio.py), so a working ffmpeg must be reachable from this
# process's PATH. We bundle a self-contained, dylib-vendored ffmpeg under
# Contents/Resources/ffmpeg/bin (see assets/ffmpeg) so a recipient with no
# Homebrew still works. RESOURCEPATH is set by py2app's own boot process
# before this script runs, so it's the reliable way to find Resources —
# never guess the layout from __file__.
_resource_path = os.environ.get("RESOURCEPATH")
if _resource_path:
    _bundled_ffmpeg = str(Path(_resource_path) / "ffmpeg" / "bin")
    os.environ["PATH"] = (
        f"/opt/homebrew/bin:/usr/local/bin:{os.environ.get('PATH', '')}:{_bundled_ffmpeg}"
    )
else:
    os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + os.environ.get("PATH", "")

# A bundled app has no terminal, so send stdout/stderr to a log we can inspect.
# Rotate at launch when it grows past a cap — it's append-only otherwise, and a
# recurring traceback could grow it without bound.
_LOG_MAX_BYTES = 5 * 1024 * 1024
_log = Path.home() / "Library" / "Logs" / "SF SpeedRun.log"
_log.parent.mkdir(parents=True, exist_ok=True)
try:
    if _log.exists() and _log.stat().st_size > _LOG_MAX_BYTES:
        _log.replace(_log.with_suffix(".log.old"))  # keep one previous log
except OSError:
    pass
sys.stdout = sys.stderr = _utf8_open(_log, "a", buffering=1)

from flowlocal.app import SFSpeedRunApp

SFSpeedRunApp().run()

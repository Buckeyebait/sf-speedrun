"""py2app build config, shared by two build modes (see build_app.sh):

  ALIAS mode (`py2app -A`, the default) — references this venv's packages in
  place instead of copying them. Fast rebuilds for day-to-day dev, but the
  resulting .app hardcodes this Mac's file paths and only runs here.

  STANDALONE mode (`py2app`, via `./build_app.sh --standalone`) — copies
  Python + every dependency (numpy, mlx, scipy, numba, parakeet-mlx, …) into
  the bundle. Slower to build (~5-10 min) and ~700MB+, but the result is a
  real distributable: it runs on any Apple Silicon Mac with no Python,
  Homebrew, or setup step. This is what you'd send someone.

Both modes bundle the same resources: the icon, the sidebar logo, and a
self-contained vendored ffmpeg (assets/ffmpeg/ — see docs/vendor_ffmpeg.py)
so a recipient never needs Homebrew's ffmpeg either.

Either mode: the app's main executable is a Mach-O owned by SF SpeedRun.app,
so macOS attributes Microphone / Accessibility / Input Monitoring to
*SF SpeedRun*, not to 'python3.13' — granting them can't leak to any other
Python process. Caveat: with an ad-hoc signature TCC pins grants to the exact
build (cdhash), so after a rebuild the grants may need to be toggled off/on in
Privacy & Security — see the README."""
import glob
import sys
import zlib

from setuptools import setup

# py2app's standalone build tries to copy zlib's compiled .so alongside the
# bundled Python archive (so zipimport can decompress it at runtime). uv's
# Python distribution compiles zlib directly into the interpreter instead of
# as a separate loadable module, so zlib.__file__ doesn't exist and py2app
# crashes trying to read it. This is harmless to skip: a builtin module is
# resolved by the interpreter itself before any file lookup ever runs, so the
# bundled app never actually needs a standalone zlib.so — give py2app a
# throwaway path to "copy" instead of erroring.
if not hasattr(zlib, "__file__"):
    zlib.__file__ = __file__  # any real, readable file satisfies copy_file()

FFMPEG_LIB_FILES = sorted(glob.glob("assets/ffmpeg/lib/*.dylib"))

# mlx.core (the compiled MLX extension) is a PEP 420 namespace-package member
# with no __init__.py, which py2app's legacy package-bundling machinery can't
# handle (tried; it crashes with "No module named 'mlx'") — so instead of
# `packages`, its native sidecar files (libmlx.dylib, libjaccl.dylib, and the
# ~150MB compiled Metal shader library mlx.metallib) are copied explicitly to
# where mlx.core.so's single LC_RPATH entry (@loader_path/lib, verified via
# `otool -l`) actually looks: alongside it, wherever py2app places compiled
# extension modules (lib/python3.13/lib-dynload/<pkg>/).
_mlx_lib_dir = f"{sys.prefix}/lib/python3.13/site-packages/mlx/lib"
MLX_LIB_FILES = [
    f"{_mlx_lib_dir}/{name}" for name in ("libmlx.dylib", "libjaccl.dylib", "mlx.metallib")
]

DATA_FILES = [
    ("ffmpeg/bin", ["assets/ffmpeg/bin/ffmpeg"]),
    ("ffmpeg/lib", FFMPEG_LIB_FILES),
    ("lib/python3.13/lib-dynload/mlx/lib", MLX_LIB_FILES),
    (".", ["assets/logo.png"]),
]

setup(
    app=["app_main.py"],
    name="SF SpeedRun",
    data_files=DATA_FILES,
    options={
        "py2app": {
            "argv_emulation": False,
            "iconfile": "assets/SFSpeedRun.icns",
            # pynput selects its platform backend with a dynamic
            # importlib.import_module('._darwin', package) call (see
            # pynput/_util/__init__.py) — invisible to py2app's static
            # dependency scanner in a standalone build, so it has to be
            # listed explicitly or the app crashes on the first hotkey call.
            "includes": [
                "pynput.mouse._darwin",
                "pynput.keyboard._darwin",
                "pynput._util.darwin",
                # mlx is a PEP 420 namespace package (no __init__.py); its
                # compiled mlx.core.so extension imports this pure-Python
                # helper module internally from C code, invisible to static
                # source scanning the same way the pynput imports above are.
                "mlx._reprlib_fix",
            ],
            # sounddevice resolves its native libportaudio.dylib via the
            # SEPARATE top-level package `_sounddevice_data` (not a data file
            # inside the sounddevice module itself — see sounddevice.py's
            # `next(iter(_sounddevice_data.__path__))` lookup), and dlopen()s
            # it directly. py2app's default standalone layout compresses
            # site-packages into a zip archive — dlopen can't load a library
            # from inside a zip, and __path__ isn't real once zipped either —
            # so both packages must be kept as real, uncompressed files.
            "packages": ["sounddevice", "_sounddevice_data"],
            "plist": {
                "CFBundleName": "SF SpeedRun",
                "CFBundleDisplayName": "SF SpeedRun",
                "CFBundleIdentifier": "com.evanhinesman.sfspeedrun",
                "CFBundleVersion": "0.3.0",
                "CFBundleShortVersionString": "0.3.0",
                "LSUIElement": True,
                "LSMinimumSystemVersion": "12.0",
                "NSMicrophoneUsageDescription": "SF SpeedRun transcribes your speech to text locally, on-device. Audio never leaves this Mac.",
                "NSHighResolutionCapable": True,
                # A GUI-launched app inherits no shell locale, so Python's default
                # text encoding falls back to ASCII and chokes on non-ASCII bytes in
                # model config files. Force UTF-8. PATH itself is finished in
                # app_main.py (it needs RESOURCEPATH, only known at runtime).
                "LSEnvironment": {
                    "PYTHONUTF8": "1",
                    "PYTHONIOENCODING": "utf-8",
                    "LANG": "en_US.UTF-8",
                    "LC_ALL": "en_US.UTF-8",
                },
            },
        }
    },
    setup_requires=["py2app"],
)

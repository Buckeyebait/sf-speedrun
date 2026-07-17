#!/usr/bin/env bash
# Builds "SF SpeedRun.app" via py2app.
#
#   ./build_app.sh                 ALIAS mode (default) — fast rebuild for dev.
#                                   References this venv in place; the .app only
#                                   runs on this Mac, in this folder.
#   ./build_app.sh --standalone    STANDALONE mode — the distributable build.
#                                   Bundles Python + every dependency into the
#                                   .app (~5-10 min, 700MB+). This is what you
#                                   send someone; it needs nothing preinstalled
#                                   but macOS itself (Apple Silicon).
#
# Either mode: the resulting bundle's main executable is a Mach-O owned by
# SF SpeedRun.app with Python embedded — so macOS attributes Microphone /
# Input Monitoring / Accessibility to SF SpeedRun itself, NOT to 'python3.13'.
set -euo pipefail
cd "$(dirname "$0")"

MODE="alias"
if [ "${1:-}" = "--standalone" ]; then
    MODE="standalone"
fi

VENV_PY="$(pwd)/.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
    echo "No .venv found — run ./setup.sh first." >&2
    exit 1
fi

if [ ! -f assets/ffmpeg/bin/ffmpeg ]; then
    echo "==> Vendoring ffmpeg (self-contained copy, no Homebrew dependency)…"
    python3 scripts/vendor_ffmpeg.py assets/ffmpeg
fi

echo "==> Ensuring py2app is installed…"
if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$VENV_PY" py2app
else
    "$VENV_PY" -m pip install py2app
fi

rm -rf build dist
if [ "$MODE" = "standalone" ]; then
    echo "==> Building SF SpeedRun.app (standalone — this takes a few minutes)…"
    "$VENV_PY" setup_py2app.py py2app
else
    echo "==> Building SF SpeedRun.app (py2app alias mode)…"
    "$VENV_PY" setup_py2app.py py2app -A
fi

# The bundled ffmpeg must stay executable — some copy paths don't preserve it.
chmod +x "dist/SF SpeedRun.app/Contents/Resources/ffmpeg/bin/ffmpeg"

echo "==> Code-signing (ad-hoc, stable identity for TCC)…"
codesign --force --deep --sign - "dist/SF SpeedRun.app"

rm -rf "SF SpeedRun.app"
mv "dist/SF SpeedRun.app" "SF SpeedRun.app"
rm -rf build dist

echo ""
echo "Built ($MODE): $(pwd)/SF SpeedRun.app"
if [ "$MODE" = "standalone" ]; then
    du -sh "SF SpeedRun.app"
    echo "This copy is self-contained — zip it and send it to anyone with an"
    echo "Apple Silicon Mac. First launch needs internet (one-time ~2GB model"
    echo "download) unless you also send them your model cache."
else
    echo "Launch it by double-clicking in Finder, or:  open \"SF SpeedRun.app\""
fi
echo "Logs:  ~/Library/Logs/SF\\ SpeedRun.log"
echo ""
echo "Permission prompts should now say \"SF SpeedRun\" — not python3.13."
echo "NOTE: rebuilding changes the ad-hoc signature. If hotkeys/paste stop"
echo "working, toggle SF SpeedRun off/on under Privacy & Security -> Input"
echo "Monitoring and Accessibility, then relaunch."

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "==> SF SpeedRun setup"

# ffmpeg — parakeet-mlx uses it to decode audio
if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "==> Installing ffmpeg (via Homebrew)…"
    NONINTERACTIVE=1 brew install ffmpeg
fi

# Python 3.13 venv — MLX doesn't ship wheels for 3.14 yet; uv fetches 3.13 on demand
if command -v uv >/dev/null 2>&1; then
    echo "==> Creating Python 3.13 venv with uv…"
    uv venv --python 3.13 --clear .venv
    echo "==> Installing dependencies…"
    uv pip install --python .venv/bin/python -r requirements.txt
else
    echo "==> uv not found; falling back to system python3…"
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
fi

echo "==> Pre-downloading the speech model (one-time, ~600 MB)…"
.venv/bin/python -c "from parakeet_mlx import from_pretrained; import json, pathlib; cfg = json.loads(pathlib.Path('config.json').read_text()); from_pretrained(cfg['model']); print('Model cached.')"

echo ""
echo "Setup complete."
echo "  1. Sanity check:   ./run.sh --check   (grants the mic permission)"
echo "  2. Run the app:    ./run.sh           (grant Accessibility + Input Monitoring when asked)"

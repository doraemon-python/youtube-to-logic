#!/usr/bin/env bash
# Single-venv setup (Python 3.12): separation + MuScriptor + AAF in one environment.
set -euo pipefail
cd "$(dirname "$0")"

command -v uv >/dev/null || { echo "uv が必要です: brew install uv"; exit 1; }
command -v ffmpeg >/dev/null || { echo "ffmpeg が必要です: brew install ffmpeg"; exit 1; }

if [ ! -x .venv/bin/python ]; then
  uv venv --python 3.12 .venv
fi
uv pip install --python .venv/bin/python -e .

.venv/bin/python - <<'PY'
import torch
print("torch", torch.__version__, "| MPS:", torch.backends.mps.is_available())
import audio_separator.separator, muscriptor, aaf2, soundfile  # noqa: F401
print("imports OK: audio-separator / muscriptor / pyaaf2")
PY

echo
echo "セットアップ完了:"
echo "  ./run.sh \"https://www.youtube.com/watch?v=...\""
echo "初回実行時に BS-RoFormer / HTDemucs_ft / MuScriptor(medium) のウェイトが自動DLされます"
echo "(MuScriptor は事前に `uvx hf auth login` + ライセンス承諾が必要です: https://huggingface.co/MuScriptor/muscriptor-medium )"

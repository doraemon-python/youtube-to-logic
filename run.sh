#!/usr/bin/env bash
# One-shot entry point: YouTube URL -> stems + MIDI + Logic-importable AAF/MIDI project.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/yt2logic ]; then
  echo "環境が未構築です。setup を実行します ..."
  ./setup.sh
fi
exec .venv/bin/yt2logic "$@"

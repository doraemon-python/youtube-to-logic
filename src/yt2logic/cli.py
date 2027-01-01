"""yt2logic: YouTube URL -> separation -> MIDI -> Logic project (MIDI+AAF), one shot."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .pipeline import run


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="yt2logic",
        description="YouTube URL (または音声ファイル) -> ステム分離 + MIDI + Logic用AAF/MIDI を一発生成")
    p.add_argument("source", help="YouTube URL またはローカル音声/動画ファイル")
    p.add_argument("-o", "--output-dir", type=Path, default=None, help="出力フォルダ (既定: 曲名)")
    p.add_argument("--max-seconds", type=float, default=None, help="先頭N秒のみ (テスト用)")
    p.add_argument("--open-logic", action="store_true", help="完了後に Logic Pro でMIDIを開く")
    p.add_argument("--with-vocal-midi", action="store_true",
                   help="ボーカルもMIDIトラックとして出力する (既定では音声ステムのみ)")
    args = p.parse_args(argv)
    try:
        run(args.source, out_dir=args.output_dir,
            max_seconds=args.max_seconds, open_logic=args.open_logic,
            with_vocal_midi=args.with_vocal_midi)
    except Exception as e:  # noqa: BLE001
        print(f"エラー: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

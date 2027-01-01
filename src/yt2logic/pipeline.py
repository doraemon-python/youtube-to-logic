"""Linear pipeline: source -> mix.wav -> stems -> MIDI + AAF."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from . import download as dl
from .aaf_export import build_aaf
from .separate import separate_mix
from .transcribe import merge_missing_instruments, read_offset_s, remove_track, transcribe


def slugify(title: str) -> str:
    s = re.sub(r"[^\w\- ]+", "", title or "", flags=re.UNICODE).strip()
    return re.sub(r"\s+", "_", s)[:80].strip("_") or "track"


def _to_wav(src: Path, dst: Path) -> Path:
    """Normalize any local audio/video file to 44.1 kHz stereo WAV via ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg が必要です: brew install ffmpeg")
    dst.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-y", "-i", str(src), "-ar", "44100", "-ac", "2", str(dst)],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 変換失敗: {proc.stderr[-1500:]}")
    return dst


def _shift_head(path: Path, offset_s: float) -> None:
    """Shift audio content by offset_s seconds (pad silence if positive,
    trim head if negative), in place. Used to compensate MuScriptor's
    bar-alignment delay so stems align with MIDI playback in DAWs that
    ignore the bar_offset marker."""
    if not offset_s:
        return
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(str(path), always_2d=True, dtype="float32")
    n = int(round(offset_s * sr))
    if n > 0:
        data = np.vstack([np.zeros((n, data.shape[1]), dtype="float32"), data])
    elif n < 0:
        data = data[-n:]
    sf.write(str(path), data, sr, subtype="PCM_16")


def run(source: str, out_dir: Path | None = None, max_seconds: float | None = None,
        open_logic: bool = False, with_vocal_midi: bool = False) -> Path:
    is_url = source.startswith(("http://", "https://"))
    title = dl.fetch_title(source).get("title", "track") if is_url else Path(source).stem
    slug = slugify(title)
    # 既定の出力先はリポジトリ外 (YT2LOGIC_OUTPUT_DIR で変更可)。-o 指定が最優先
    base = Path(os.environ.get("YT2LOGIC_OUTPUT_DIR", Path.home() / "yt2logic-outputs"))
    out_dir = out_dir or (base / slug)
    audio_dir, stems_dir = out_dir / "audio", out_dir / "audio" / "stems"
    models_dir = out_dir.parent / ".yt2logic-models"
    audio_dir.mkdir(parents=True, exist_ok=True)
    mix_wav = audio_dir / "mix.wav"

    print("[1/4] 音源取得 ...", flush=True)
    if is_url:
        dl.download(source, mix_wav, max_seconds=max_seconds)
    else:
        _to_wav(Path(source).expanduser(), mix_wav)

    print("[2/4] 音源分離 ...", flush=True)
    stems = separate_mix(mix_wav, stems_dir, models_dir)

    print("[3/4] MIDI生成 (MuScriptor) ...", flush=True)
    mid_path = transcribe(mix_wav, out_dir / f"{slug}.mid")
    # フルミックスでは潰れる楽器 (例: アコギ) を other ステム単体変換から追加抽出
    other_wav = stems.get("Other")
    if other_wav:
        stem_mid = transcribe(other_wav, audio_dir / "other_transcription.mid")
        merge_missing_instruments(mid_path, stem_mid)
    # ボーカルMIDIは既定では生成しない (音声ステムで使う)。--with-vocal-midi 指定時のみ残す
    # (テンポマップはMuScriptorのものをそのまま使う: 小節線がダウンビートに乗り秒数も正確)
    if not with_vocal_midi:
        remove_track(mid_path, "voice")

    # MuScriptorは小節線をダウンビートに合わせるためノートをoffset_s秒遅らせるが
    # DAWはそのマーカーを無視する。音声側に同量のパディングをして同期を一致させる
    offset_s = read_offset_s(mid_path)
    if offset_s:
        print(f"[同期] 音声ステム先頭に {offset_s:.4f}s の補正を適用 ...", flush=True)
        _shift_head(mix_wav, offset_s)
        for stem_path in stems.values():
            _shift_head(stem_path, offset_s)

    print("[4/4] Logic用AAF作成 ...", flush=True)
    aaf_path = build_aaf(stems, slug, out_dir / f"{slug}.aaf")

    print(f"\n完了: {out_dir}\n  MIDI : {mid_path}\n  AAF  : {aaf_path}\n  ステム: {stems_dir}")
    print("DAW取り込み: audio/stems/*.wav と .mid をドラッグ (AAFはLogic Pro専用、GarageBandではwav+midのみ)。")
    if open_logic and shutil.which("open"):
        subprocess.run(["open", "-a", "Logic Pro", str(mid_path)], check=False)
    return out_dir

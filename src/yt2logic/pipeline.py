"""Linear pipeline: source -> mix.wav -> stems -> MIDI + AAF."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from . import download as dl
from .aaf_export import build_aaf
from .separate import separate_mix
from .transcribe import merge_missing_instruments, remove_track, replace_track, transcribe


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


def run(source: str, out_dir: Path | None = None, max_seconds: float | None = None,
        open_logic: bool = False, no_vocal_midi: bool = False) -> Path:
    is_url = source.startswith(("http://", "https://"))
    title = dl.fetch_title(source).get("title", "track") if is_url else Path(source).stem
    slug = slugify(title)
    out_dir = out_dir or Path(slug)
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

    print("[3/4] Logic用AAF作成 ...", flush=True)
    aaf_path = build_aaf(stems, slug, out_dir / f"{slug}.aaf")

    print("[4/4] MIDI生成 (MuScriptor) ...", flush=True)
    mid_path = transcribe(mix_wav, out_dir / f"{slug}.mid")
    # フルミックスでは潰れる楽器 (例: アコギ) を other ステム単体変換から追加抽出
    other_wav = stems.get("Other")
    if other_wav:
        stem_mid = transcribe(other_wav, audio_dir / "other_transcription.mid")
        merge_missing_instruments(mid_path, stem_mid)
    # ボーカルはフルミックス変換だと静かなフレーズを取りこぼすため、ステム単体変換で置き換える
    vocals_wav = stems.get("Vocals")
    if vocals_wav:
        vocals_mid = transcribe(vocals_wav, audio_dir / "vocals_transcription.mid")
        replace_track(mid_path, vocals_mid, "voice")
    if no_vocal_midi:
        remove_track(mid_path, "voice")

    print(f"\n完了: {out_dir}\n  MIDI : {mid_path}\n  AAF  : {aaf_path}\n  ステム: {stems_dir}")
    print("DAW取り込み: audio/stems/*.wav と .mid をドラッグ (AAFはLogic Pro専用、GarageBandではwav+midのみ)。")
    if open_logic and shutil.which("open"):
        subprocess.run(["open", "-a", "Logic Pro", str(mid_path)], check=False)
    return out_dir

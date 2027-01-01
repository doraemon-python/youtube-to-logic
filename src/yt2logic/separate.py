"""Source separation with audio-separator (UVR model registry).

Fixed cascade (best publicly available quality on Apple Silicon):
  1. BS-RoFormer Viperx-1297 -> Vocals / Instrumental
     (vocals SDR ~12.9, the strongest public 2-stem model)
  2. HTDemucs_ft on the Instrumental stem -> Drums / Bass / Other
     (strongest public 4-stem model; RoFormer weights are 2-stem)
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

BS_ROFORMER = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
HTDEMUCS_FT = "htdemucs_ft.yaml"
STEMS = ("Vocals", "Drums", "Bass", "Other")


def _separate(input_wav: Path, model: str, out_dir: Path, model_dir: Path) -> dict[str, Path]:
    from audio_separator.separator import Separator

    sep = Separator(output_dir=str(out_dir), output_format="WAV",
                    model_file_dir=str(model_dir), log_level=logging.INFO)
    sep.load_model(model_filename=model)
    try:
        files = sep.separate(str(input_wav))
    finally:
        del sep  # free MPS memory before the next model
    found = {}
    for f in files:
        # audio-separator may return bare filenames; resolve against out_dir.
        p = Path(f)
        if not p.exists():
            for cand in (out_dir / p.name, out_dir / f):
                if cand.exists():
                    p = cand
                    break
        for tok in ("Vocals", "Instrumental", "Drums", "Bass", "Other"):
            if f"({tok})" in p.name:
                found[tok] = p.resolve()
    if not found:
        raise RuntimeError(f"分離出力が見つかりません: {files}")
    return found


def separate_mix(mix_wav: Path, stems_dir: Path, model_dir: Path) -> dict[str, Path]:
    """Return {Vocals|Drums|Bass|Other: stems_dir/<stem>.wav} (44.1 kHz)."""
    stems_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    print("[分離1/2] BS-RoFormer: Vocals / Instrumental ...", flush=True)
    r = _separate(mix_wav, BS_ROFORMER, stems_dir, model_dir)
    print("[分離2/2] HTDemucs_ft (Instrumental -> Drums/Bass/Other) ...", flush=True)
    d = _separate(r["Instrumental"], HTDEMUCS_FT, stems_dir, model_dir)
    merged = {"Vocals": r["Vocals"], **{k: d[k] for k in ("Drums", "Bass", "Other") if k in d}}
    out = {}
    for name, path in merged.items():
        dst = stems_dir / f"{name.lower()}.wav"
        if path.resolve() != dst.resolve():
            shutil.copy2(path, dst)
            path.unlink(missing_ok=True)  # 転写元の長名ファイルは残さない
        out[name] = dst
    # 中間の Instrumental / Demucs側Vocals はプロジェクトに含めない
    for p in (r.get("Instrumental"), d.get("Vocals")):
        if p and p.exists():
            p.unlink()
    return {k: out[k] for k in STEMS if k in out}

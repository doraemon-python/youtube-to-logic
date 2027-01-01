"""Full-mix audio -> MIDI with MuScriptor (Kyutai x Mirelo, ISMIR 2026).

One model, no per-stem chain: MuScriptor transcribes the original mix
into per-instrument MIDI tracks (including drums) with a detected tempo
map, and runs on Apple Silicon MPS. Weights are CC BY-NC 4.0 and
Hugging Face gated (one-time `uvx hf auth login` + license acceptance).
"""

from __future__ import annotations

from pathlib import Path


def transcribe(mix_wav: Path, out_mid: Path, model_size: str = "medium") -> Path:
    try:
        from muscriptor import TranscriptionModel
    except ImportError as e:
        raise RuntimeError("muscriptor が未インストールです。./setup.sh を実行してください。") from e
    try:
        model = TranscriptionModel.load_model(model_size)
        midi_bytes, _grid = model.transcribe_and_postprocess(str(mix_wav))
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(
            "MuScriptor の実行に失敗しました。HFログイン (`uvx hf auth login`) と "
            f"https://huggingface.co/MuScriptor/muscriptor-{model_size} のライセンス承諾が済んでいるか確認してください: {e}"
        ) from e
    out_mid.parent.mkdir(parents=True, exist_ok=True)
    out_mid.write_bytes(_normalize_channels(midi_bytes))
    return out_mid


def _normalize_channels(midi_bytes: bytes) -> bytes:
    """Remap all melodic tracks to MIDI channel 1 (drums stay on channel 10).

    MuScriptor assigns a distinct channel per instrument; some DAWs
    (incl. Logic on import) only trigger the loaded instrument for
    channel-1 notes on melodic tracks, leaving others silent.
    """
    import io

    import mido

    mid = mido.MidiFile(file=io.BytesIO(midi_bytes))
    for track in mid.tracks:
        is_drum = any(getattr(m, "channel", None) == 9 for m in track)
        if is_drum:
            continue
        for msg in track:
            if hasattr(msg, "channel"):
                msg.channel = 0
    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()

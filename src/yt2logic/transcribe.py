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


_MERGE_EXCLUDE = {"drums", "electric bass"}  # leakage-prone / always well detected in full mix
_MIN_NEW_TRACK_NOTES = 20


def merge_missing_instruments(full_mid: Path, stem_mid: Path) -> list[str]:
    """Add instrument tracks found in the stem transcription but missing
    from the full-mix transcription (e.g. acoustic guitar that the full
    mix merged into 'distorted electric guitar').

    In-place on full_mid; returns names of added tracks. Drums/bass are
    never added (stem leakage), and tiny tracks (<20 notes) are ignored.
    """
    import mido

    full = mido.MidiFile(str(full_mid))
    stem = mido.MidiFile(str(stem_mid))
    full_names = {m.name for tr in full.tracks for m in tr if m.type == "track_name"}
    added = []
    for tr in stem.tracks:
        names = [m.name for m in tr if m.type == "track_name"]
        if not names:
            continue
        name = names[0]
        n_notes = sum(1 for m in tr if m.type == "note_on" and m.velocity > 0)
        if name in full_names or name in _MERGE_EXCLUDE or n_notes < _MIN_NEW_TRACK_NOTES:
            continue
        full.tracks.append(tr)
        full_names.add(name)
        added.append(f"{name} ({n_notes} notes)")
    if added:
        full.save(str(full_mid))
        print(f"[midi] ステム変換から追加抽出: {', '.join(added)}")
    return added


def replace_track(full_mid: Path, stem_mid: Path, track_name: str = "voice") -> bool:
    """Replace the named track in full_mid with the same-named track from
    stem_mid (used for vocals: the isolated vocal stem transcribes far
    more completely than the full mix, which misses quiet verses)."""
    import mido

    full = mido.MidiFile(str(full_mid))
    stem = mido.MidiFile(str(stem_mid))
    stem_track = next((tr for tr in stem.tracks
                       if any(m.type == "track_name" and m.name == track_name for m in tr)), None)
    if stem_track is None:
        return False
    full.tracks = [tr for tr in full.tracks
                   if not any(m.type == "track_name" and m.name == track_name for m in tr)]
    full.tracks.append(stem_track)
    full.save(str(full_mid))
    n = sum(1 for m in stem_track if m.type == "note_on" and m.velocity > 0)
    print(f"[midi] '{track_name}' トラックをステム変換結果で置き換えました ({n} notes)")
    return True


def remove_track(mid_path: Path, track_name: str = "voice") -> bool:
    """Remove the named instrument track from a MIDI file (in-place).
    Used to keep vocals as audio only (no vocal MIDI track)."""
    import mido

    mid = mido.MidiFile(str(mid_path))
    before = len(mid.tracks)
    mid.tracks = [tr for tr in mid.tracks
                  if not any(m.type == "track_name" and m.name == track_name for m in tr)]
    if len(mid.tracks) == before:
        return False
    mid.save(str(mid_path))
    print(f"[midi] '{track_name}' トラックをMIDIから除外しました (音声ステムのみ使用)")
    return True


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

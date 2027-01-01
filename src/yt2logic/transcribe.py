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


def read_offset_s(mid_path: Path) -> float:
    """Bar-alignment delay (seconds) recorded by MuScriptor in the
    `muscriptor:bar_offset=` marker: the playback-time position of the
    original audio's 0 s. DAWs ignore this custom marker, so MIDI notes
    play this many seconds late against the audio stems unless the
    stems are head-padded by the same amount (see pipeline)."""
    import mido

    mid = mido.MidiFile(str(mid_path))
    for tr in mid.tracks:
        for m in tr:
            if m.type == "marker" and (m.text or "").startswith("muscriptor:bar_offset="):
                try:
                    return float(m.text.split("=", 1)[1])
                except ValueError:
                    return 0.0
    return 0.0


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
    full_map = _tempo_map(full)
    stem_map = _tempo_map(stem)
    full_offset = read_offset_s(full_mid)
    stem_offset = read_offset_s(stem_mid)
    added = []
    for tr in stem.tracks:
        names = [m.name for m in tr if m.type == "track_name"]
        if not names:
            continue
        name = names[0]
        n_notes = sum(1 for m in tr if m.type == "note_on" and m.velocity > 0)
        if name in full_names or name in _MERGE_EXCLUDE or n_notes < _MIN_NEW_TRACK_NOTES:
            continue
        # ステム側tick→(ステムの再生秒数)→音声秒数→(フル再生秒数)→フル側tick へ変換する
        # (各ファイルのbar_offset分だけ再生位置と音声位置がずれるため、両方の補正を入れる)
        new_tr = mido.MidiTrack()
        abs_tick = last_new = 0
        for m in tr:
            abs_tick += m.time
            if m.type in ("set_tempo", "end_of_track"):
                continue
            audio_sec = _tick_to_sec(abs_tick, stem_map, stem.ticks_per_beat) - stem_offset
            new_tick = _sec_to_tick(audio_sec + full_offset, full_map, full.ticks_per_beat)
            new_tr.append(m.copy(time=max(0, new_tick - last_new)))
            last_new = new_tick
        new_tr.append(mido.MetaMessage("end_of_track", time=0))
        full.tracks.append(new_tr)
        full_names.add(name)
        added.append(f"{name} ({n_notes} notes)")
    if added:
        full.save(str(full_mid))
        print(f"[midi] ステム変換から追加抽出: {', '.join(added)}")
    return added


def _tempo_map(mid) -> list[tuple[int, int]]:
    """[(abs_tick, tempo_us_per_beat), ...] from the conductor track."""
    import mido

    conductor = mid.tracks[0] if mid.type == 1 and mid.tracks else None
    events: dict[int, int] = {}
    t = 0
    for m in (conductor or []):
        t += m.time
        if m.type == "set_tempo":
            events[t] = m.tempo
    if not events:  # fall back to any track's tempo events
        for tr in mid.tracks:
            t = 0
            for m in tr:
                t += m.time
                if m.type == "set_tempo":
                    events.setdefault(t, m.tempo)
    return sorted(events.items()) or [(0, 500000)]


def _tick_to_sec(tick: int, tempos: list[tuple[int, int]], tpb: int) -> float:
    import mido

    sec, prev_tick, tempo = 0.0, 0, tempos[0][1]
    for tt, us in tempos:
        if tick <= tt:
            break
        sec += mido.tick2second(tt - prev_tick, tpb, tempo)
        prev_tick, tempo = tt, us
    return sec + mido.tick2second(tick - prev_tick, tpb, tempo)


def _sec_to_tick(sec: float, tempos: list[tuple[int, int]], tpb: int) -> int:
    import mido

    acc_sec, prev_tick, tempo = 0.0, 0, tempos[0][1]
    for tt, us in tempos[1:] + [(None, tempos[-1][1])]:
        seg_end_tick = tt if tt is not None else float("inf")
        seg_sec = mido.tick2second(seg_end_tick - prev_tick, tpb, tempo) if tt is not None else float("inf")
        if acc_sec + seg_sec >= sec:
            return int(round(prev_tick + (sec - acc_sec) / mido.tick2second(1, tpb, tempo)))
        acc_sec += seg_sec
        prev_tick, tempo = seg_end_tick, us
    return int(round(prev_tick + (sec - acc_sec) / mido.tick2second(1, tpb, tempo)))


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

"""Export an AAF (Advanced Authoring Format) Logic Pro can import.

Logic Pro has no public API to write its native .logicx bundle, but it
imports AAF (File > Import > AAF) and multi-track MIDI natively. We emit:
  * <Title>.aaf  - CompositionMob timeline, one named sound slot per stem,
                   essence embedded (16-bit PCM), edit rate = sample rate
                   so clip lengths are sample-accurate.
  * <Title>.mid  - type-1 MIDI with one track per stem/instrument.

AAF structure (pyaaf2):
  SourceMob "<Stem>.PHYS" (PCMDescriptor + embedded EssenceData)
  CompositionMob "<Title>" with TimelineMobSlots (SlotName = stem),
  each slot's segment is a SourceClip referencing the SourceMob.
"""

from __future__ import annotations

from pathlib import Path

import soundfile as sf


def to_pcm16_wav(src: Path, dst: Path) -> Path:
    """pyaaf2's WaveReader only supports 16/24-bit PCM WAV; convert safely."""
    data, sr = sf.read(str(src), always_2d=True, dtype="float32")
    if data.shape[1] == 1:
        data = data.repeat(2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    dst.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(dst), data, sr, subtype="PCM_16")
    return dst


def build_aaf(stems: dict[str, Path], title: str, out_aaf: Path,
              edit_rate: int = 44100) -> Path:
    import aaf2

    out_aaf.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_aaf.parent / ".aaf_tmp"
    tmp_dir.mkdir(exist_ok=True)
    try:
        with aaf2.open(str(out_aaf), "w") as f:
            comp = f.create.CompositionMob(title)
            f.content.mobs.append(comp)
            for i, (stem_name, wav_path) in enumerate(stems.items(), start=1):
                if not Path(wav_path).exists():
                    continue
                pcm16 = to_pcm16_wav(Path(wav_path), tmp_dir / f"{stem_name.lower()}_16.wav")
                source_mob = f.create.SourceMob(f"{stem_name}.PHYS")
                f.content.mobs.append(source_mob)
                source_slot = source_mob.import_audio_essence(str(pcm16), edit_rate=edit_rate)
                slot = comp.create_timeline_slot(edit_rate=edit_rate, slot_id=i)
                slot.name = stem_name
                clip = source_mob.create_source_clip(source_slot.slot_id, media_kind="sound")
                clip.length = source_slot.segment.length
                clip.start = 0
                slot.segment = clip
    finally:
        for p in tmp_dir.glob("*"):
            p.unlink(missing_ok=True)
        tmp_dir.rmdir()
    return out_aaf

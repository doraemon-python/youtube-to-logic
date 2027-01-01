# yt2logic

YouTube URL を渡すと、音源分離・MIDI生成・Logic Pro用プロジェクトファイル（MIDI+AAF）を一発で作ります。

## 使い方

```bash
./setup.sh    # 初回のみ（単一venv / Python 3.12）
./run.sh "https://www.youtube.com/watch?v=XXXXXXXXXXX"
```

出力（既定では `~/yt2logic-outputs/<曲名>/`。`YT2LOGIC_OUTPUT_DIR` 環境変数または `-o` で変更可）:

```
<Title>.mid    楽器別マルチトラックMIDI（MuScriptor、テンポマップ付き）
<Title>.aaf    ステム音声を埋め込んだAAF
audio/mix.wav
audio/stems/{vocals,drums,bass,other}.wav
```

DAWへの取り込み:
- **Logic Pro**: 新規プロジェクト → `File > Import > AAF...` で `.aaf` → `.mid` をドラッグ
- **GarageBand**: AAFには対応していないため、新規プロジェクトに `audio/stems/*.wav` と `.mid` をドラッグ。wavは**全ステムを同時に選択して**ドラッグし、開始位置を1小節目先頭（1.1.1）に合わせること（1つずつ落とすとドロップ位置にスナップしてずれる。ファイル自体は原曲とサンプル単位で同期している）。ずれた場合はリージョン下部のエディタで開始位置を `1 1 1` に設定する。**音声リージョンの「Follow Tempo（テンポに従う）」はOFFにすること**（ONだとプロジェクトのテンポマップに引き伸ばされて同期が崩れる）
（`.logicx` / `.band` ネイティブ形式は非公開のため生成できません。）

オプション: `-o 出力先` / `--max-seconds N`（テスト用）/ `--open-logic` / `--with-vocal-midi`（ボーカルもMIDIトラックとして出力。既定ではボーカルは音声ステムのみ）

## 処理内容（固定パイプライン・モデルの選択肢なし）

1. **取得** — yt-dlp でベストオーディオ → 44.1kHz WAV
2. **分離** — `audio-separator`（MPS）: BS-RoFormer で Vocals/Instrumental、続いて HTDemucs_ft で Instrumental から Drums/Bass/Other
3. **MIDI** — MuScriptor (medium, MPS) が原曲から楽器別MIDI＋ドラムを生成（テンポマップは演奏に追従し小節線がダウンビートに乗る）。さらに `other` ステム単体も変換し、フルミックスで潰れた楽器（例: アコースティックギター）を秒数基準でリタイムして追加抽出する。ボーカルトラックは既定で除外する（`--with-vocal-midi` で出力）。MuScriptorが小節合わせでノートに加える遅延（`bar_offset`）はDAWが無視するため、ステム音声の先頭に同量のパディングをして同期させる
4. **AAF** — pyaaf2 で（パディング済み）ステムを埋め込んだ CompositionMob タイムラインを出力

### モデル選定の根拠
- 分離: BS-RoFormer Viperx-1297 は公開2ステムで最高クラス（ボーカル SDR 12.98）。公開ウェイトの RoFormer は2ステム止まりのため、Drums/Bass/Other は公開4ステム最強クラスの HTDemucs_ft で分離。
- MIDI: MuScriptor（Kyutai×Mirelo, ISMIR 2026, arXiv:2607.08168）は実データMulti-F1 48.2（YourMT3+ 21.9）で、楽器分類・ドラム変換・テンポ検出まで内蔵。MPS対応。

## 前提

- `brew install ffmpeg yt-dlp uv`、DAW（Logic Pro または GarageBand）
- MuScriptor ウェイトは CC BY-NC 4.0（非商用）かつ HF ゲート制: https://huggingface.co/MuScriptor/muscriptor-medium で承諾後 `uvx hf auth login`
- YouTube音源は権利のある範囲・個人的利用でどうぞ

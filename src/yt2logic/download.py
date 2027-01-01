"""Download a YouTube URL to a 44.1 kHz WAV via yt-dlp (+ffmpeg)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def _yt_dlp() -> str:
    # Prefer the venv-pinned (newer) yt-dlp over the system one.
    cand = Path(sys.executable).with_name("yt-dlp")
    if cand.exists():
        return str(cand)
    exe = shutil.which("yt-dlp")
    if exe:
        return exe
    raise RuntimeError("yt-dlp not found. Run ./setup.sh (or: brew install yt-dlp ffmpeg)")


def fetch_title(url: str) -> dict:
    """Return yt-dlp info dict (title/uploader/duration) without downloading."""
    cmd = [_yt_dlp(), "--remote-components", "ejs:github", "--no-playlist", "-j", url]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"yt-dlp metadata failed:\n{out.stderr.strip()[-2000:]}")
    return json.loads(out.stdout)


def download(url: str, out_wav: Path, max_seconds: float | None = None) -> Path:
    """Download best audio locally with yt-dlp, then ffmpeg-convert to
    44.1 kHz stereo WAV (trimming to max_seconds if given).
    (Avoids --download-sections, which makes ffmpeg fetch the remote
    URL directly and hit 403s.)"""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    raw_template = str(out_wav.with_suffix("")) + ".raw.%(ext)s"
    cmd = [
        _yt_dlp(), "--remote-components", "ejs:github", "--no-playlist",
        "-f", "bestaudio[ext=m4a]/bestaudio/best",
        "-o", raw_template, url,
    ]
    print("Downloading audio with yt-dlp ...", flush=True)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp download failed:\n{proc.stderr.strip()[-3000:]}")
    raws = sorted(out_wav.parent.glob(out_wav.stem + ".raw.*"))
    if not raws:
        raise RuntimeError("yt-dlp finished but no audio file was produced")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg が必要です: brew install ffmpeg")
    conv = [ffmpeg, "-y", "-i", str(raws[0])]
    if max_seconds:
        conv += ["-t", str(int(max_seconds))]
    conv += ["-ar", "44100", "-ac", "2", str(out_wav)]
    proc = subprocess.run(conv, capture_output=True, text=True)
    raws[0].unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg conversion failed:\n{proc.stderr.strip()[-2000:]}")
    return out_wav

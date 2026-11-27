"""Gentle high-shelf compensation so the dub matches the source's brightness.

The gain is derived from the 4-9 kHz energy share of the dub versus the original
line. If the dub is already as bright as the source, nothing is applied, which
prevents the "electric"/harsh sound that a centroid-based rule caused.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import numpy as np

BAND_LOW = 4000.0
BAND_HIGH = 9000.0


def _read_window(path: Path, start: float | None = None, duration: float | None = None) -> tuple[np.ndarray, int]:
    import soundfile as sf

    with sf.SoundFile(str(path)) as handle:
        rate = handle.samplerate
        if start:
            handle.seek(max(0, int(start * rate)))
        frames = int(duration * rate) if duration else -1
        block = handle.read(frames, dtype="float32", always_2d=True)
    return block.mean(axis=1) if block.size else np.zeros(0, dtype=np.float32), rate


def high_band_share(signal: np.ndarray, rate: int) -> float:
    if signal.size < 1024:
        return 0.0
    spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal)))) ** 2 + 1e-12
    freqs = np.fft.rfftfreq(len(signal), 1.0 / rate)
    band = (freqs > BAND_LOW) & (freqs < BAND_HIGH)
    return float(spectrum[band].sum() / spectrum.sum())


def spectral_centroid(signal: np.ndarray, rate: int) -> float:
    if signal.size < 1024:
        return 0.0
    spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal)))) + 1e-9
    freqs = np.fft.rfftfreq(len(signal), 1.0 / rate)
    return float((freqs * spectrum).sum() / spectrum.sum())


def match_tilt(
    wav_path: Path,
    source_path: Path | None,
    seg_start: float,
    seg_end: float,
    *,
    max_gain_db: float = 2.0,
    min_gain_db: float = 0.8,
    bright_enough_ratio: float = 0.95,
) -> dict:
    report: dict = {"applied": False}
    if source_path is None or not source_path.is_file() or not wav_path.is_file():
        return report
    try:
        dub, dub_rate = _read_window(wav_path)
        src, src_rate = _read_window(source_path, seg_start, max(0.2, seg_end - seg_start))
    except (OSError, ValueError, RuntimeError):
        return report
    dub_share = high_band_share(dub, dub_rate)
    src_share = high_band_share(src, src_rate)
    report.update({
        "dub_share": round(dub_share * 100, 2),
        "src_share": round(src_share * 100, 2),
        "dub_centroid": round(spectral_centroid(dub, dub_rate)),
        "src_centroid": round(spectral_centroid(src, src_rate)),
    })
    if dub_share <= 1e-6 or src_share <= 1e-6:
        return report
    if dub_share >= src_share * bright_enough_ratio:
        # 已经够亮，绝不继续补
        return report

    ratio = src_share / dub_share
    gain_db = float(min(max_gain_db, max(min_gain_db, 10.0 * np.log10(ratio) * 0.5)))
    shelf = 3500.0

    with tempfile.TemporaryDirectory(dir=wav_path.parent) as tmp:
        draft = Path(tmp) / wav_path.name
        cmd = [
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(wav_path),
            "-af", f"highshelf=f={shelf:.0f}:g={gain_db:.2f}",
            "-c:a", "pcm_s16le", str(draft),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not draft.is_file():
            report["error"] = (proc.stderr or "ffmpeg failed")[-160:]
            return report
        draft.replace(wav_path)

    report.update({"applied": True, "gain_db": round(gain_db, 2), "shelf_hz": shelf})
    return report

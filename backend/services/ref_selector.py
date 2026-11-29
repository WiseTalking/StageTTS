"""Pick the most suitable reference clip for a segment (emotion + rate + timbre)."""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

import numpy as np

MIN_SECONDS = 3.0

_LAST_USED: dict[str, str] = {}
MAX_SECONDS = 10.0


@functools.lru_cache(maxsize=256)
def _clip_features(path_str: str, mtime: float) -> tuple[float, float, float]:
    """Return (duration, chars_per_sec, spectral_centroid)."""
    import soundfile as sf

    try:
        info = sf.info(path_str)
        duration = float(info.duration)
        audio, rate = sf.read(path_str, dtype="float32", always_2d=True)
    except (OSError, RuntimeError, ValueError):
        return (0.0, 0.0, 0.0)
    if audio.size == 0 or duration <= 0:
        return (0.0, 0.0, 0.0)
    mono = audio.mean(axis=1)
    spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) + 1e-9
    freqs = np.fft.rfftfreq(len(mono), 1.0 / rate)
    centroid = float((freqs * spectrum).sum() / spectrum.sum())
    return (duration, 0.0, centroid)


def _speech_chars(text: str) -> int:
    return sum(1 for ch in (text or "") if ch.isalnum())


def _segment_desired_cps(segment: Any) -> float:
    slot = max(0.2, float(getattr(segment, "end", 0)) - float(getattr(segment, "start", 0)))
    text = getattr(segment, "target_text", "") or ""
    chars = _speech_chars(text)
    return chars / slot if chars else 0.0


def _source_centroid(segment: Any, vocals_path: Path | None) -> float | None:
    if vocals_path is None or not vocals_path.is_file():
        return None
    try:
        import soundfile as sf

        start = float(getattr(segment, "start", 0.0))
        end = float(getattr(segment, "end", start)) 
        with sf.SoundFile(str(vocals_path)) as handle:
            rate = handle.samplerate
            handle.seek(max(0, int(start * rate)))
            block = handle.read(int(max(0.2, end - start) * rate), dtype="float32", always_2d=True)
        if block.size == 0:
            return None
        mono = block.mean(axis=1)
        spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) + 1e-9
        freqs = np.fft.rfftfreq(len(mono), 1.0 / rate)
        return float((freqs * spectrum).sum() / spectrum.sum())
    except (OSError, RuntimeError, ValueError):
        return None


def select_reference(
    *,
    script: Any,
    character: Any,
    segment: Any,
    vocals_path: Path | None,
    resolve_path,
) -> tuple[Any, Path] | None:
    """Score every configured reference and return the best (ref, path)."""
    if character is None:
        return None
    refs = getattr(character, "emotion_refs", {}) or {}
    if len(refs) < 2:
        return None

    desired_cps = _segment_desired_cps(segment)
    source_centroid = _source_centroid(segment, vocals_path)
    emotion = (getattr(segment, "emotion", "") or "").lower()

    best: tuple[float, Any, Path] | None = None
    for key, ref in refs.items():
        if not ref or not (ref.text or "").strip() or not (ref.lang or "").strip():
            continue
        try:
            path = resolve_path(ref.wav)
        except (ValueError, OSError):
            continue
        if not path.is_file():
            continue
        duration, _, centroid = _clip_features(str(path), path.stat().st_mtime)
        if duration < MIN_SECONDS or duration > MAX_SECONDS:
            continue
        chars = _speech_chars(ref.text)
        cps = chars / duration if duration > 0 else 0.0

        score = 0.0
        if desired_cps > 0 and cps > 0:
            score += abs(cps - desired_cps) / max(1.0, desired_cps)
        base_key = key.split("@")[0].lower()
        if base_key == emotion:
            score -= 0.45
        elif base_key == "neutral":
            score += 0.1
        else:
            score += 0.3
        if source_centroid and centroid > 0:
            score += abs(centroid - source_centroid) / max(1.0, source_centroid) * 0.5
        if duration < 4.0:
            score += 0.15
        if _LAST_USED.get(getattr(segment, "speaker", "")) == str(path):
            score += 0.35

        if best is None or score < best[0]:
            best = (score, ref, path)

    if best is None:
        return None
    _LAST_USED[getattr(segment, "speaker", "")] = str(best[2])
    return best[1], best[2]

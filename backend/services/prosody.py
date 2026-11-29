"""Prosody variation: per-line speaking-rate derived from the source performance."""

from __future__ import annotations

import statistics
from typing import Any

MIN_FACTOR = 0.94
MAX_FACTOR = 1.06


def _speech_chars(text: str) -> int:
    return sum(1 for ch in (text or "") if ch.isalnum())


def _source_cps(segment: Any) -> float:
    span = max(0.2, float(segment.end) - float(segment.start))
    chars = _speech_chars(getattr(segment, "orig_text", "") or "")
    return chars / span if chars else 0.0


def derive_speed_factors(script: Any) -> int:
    """Set per-segment speed_factor from the source line's natural pace.

    Lines spoken faster than the speaker's own median get a small speed-up and
    slower lines a small slow-down, so the dub keeps the original rhythm instead
    of reading every line at exactly 1.0x.
    """
    by_speaker: dict[str, list[float]] = {}
    for segment in script.segments:
        cps = _source_cps(segment)
        if cps > 0:
            by_speaker.setdefault(segment.speaker, []).append(cps)

    medians = {speaker: statistics.median(values) for speaker, values in by_speaker.items() if values}
    changed = 0
    for segment in script.segments:
        median = medians.get(segment.speaker)
        current = float(getattr(segment, "speed_factor", 1.0) or 1.0)
        # 用户显式调整过语速的段落不覆盖
        if median is None or abs(current - 1.0) > 1e-6:
            continue
        cps = _source_cps(segment)
        if cps <= 0:
            continue
        ratio = cps / median
        factor = min(MAX_FACTOR, max(MIN_FACTOR, round(ratio, 3)))
        if abs(factor - 1.0) >= 0.02:
            segment.speed_factor = factor
            changed += 1
    return changed


def pause_seconds_for_tail(text: str) -> float:
    """Pause after a clause, by trailing punctuation."""
    stripped = (text or "").rstrip()
    if not stripped:
        return 0.12
    if stripped.endswith(("……", "...")):
        return 0.55
    if stripped.endswith(("！", "!", "？", "?")):
        return 0.34
    if stripped.endswith(("。", "．", ".")):
        return 0.30
    if stripped.endswith(("，", "、", ",", "；", ";", "：", ":")):
        return 0.18
    if stripped.endswith(("—", "－")):
        return 0.40
    return 0.12
